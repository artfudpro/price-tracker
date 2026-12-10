"""Price tracker — core logic.

Fetches product pages, extracts prices with a CSS selector or a regex,
records timestamped price history in JSON, and alerts when the price
drops below the configured target.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger("price_tracker")

# Matches 1,299.99 / 1299.99 / $1,299.99 / 1.299,99 (comma decimal) etc.
_PRICE_RE = re.compile(r"[\d.,]+")

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 price-tracker/1.0"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


class PriceTrackerError(Exception):
    """Base error for tracker failures."""


class PriceNotFoundError(PriceTrackerError):
    """No price could be extracted from the page."""


def parse_price(text: str) -> float:
    """Parse a price out of free text such as ``"$1,299.99"`` or ``"Price: 49.95"``.

    Handles both ``1,299.99`` (comma = thousands) and ``1.299,99``
    (comma = decimal, common in Europe). Raises ValueError if no number
    is found or the number cannot be parsed.
    """
    if not text:
        raise ValueError("empty price text")
    match = _PRICE_RE.search(text)
    if not match:
        raise ValueError(f"no number found in {text!r}")
    raw = match.group(0)
    # 1.299,99 -> 1299.99 ; 1,299.99 -> 1299.99 ; 1299,99 -> 1299.99
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        parts = raw.split(",")
        # "1,299" (thousands) vs "49,95" (decimal): 3 digits after the
        # comma usually means thousands, anything else means decimal.
        if len(parts) == 2 and len(parts[1]) == 3:
            raw = raw.replace(",", "")
        else:
            raw = raw.replace(",", ".")
    return float(raw)


def extract_price(html: str, selector: str | None = None,
                  regex: str | None = None) -> float:
    """Extract a price from HTML.

    Priority: ``regex`` (applied to the raw HTML, first capture group or
    the whole match) wins over ``selector`` (CSS selector, text of the
    first matching element). Raises PriceNotFoundError on failure.
    """
    if regex:
        match = re.search(regex, html, re.DOTALL)
        if not match:
            raise PriceNotFoundError(f"regex {regex!r} matched nothing")
        text = match.group(1) if match.lastindex else match.group(0)
        try:
            return parse_price(text)
        except ValueError as exc:
            raise PriceNotFoundError(
                f"regex matched {text!r} but it is not a price: {exc}"
            ) from exc
    if selector:
        soup = BeautifulSoup(html, "html.parser")
        element = soup.select_one(selector)
        if element is None:
            raise PriceNotFoundError(f"selector {selector!r} matched nothing")
        text = element.get_text(" ", strip=True)
        try:
            return parse_price(text)
        except ValueError as exc:
            raise PriceNotFoundError(
                f"selector {selector!r} found {text!r} but it is not a price: {exc}"
            ) from exc
    raise PriceNotFoundError("product has neither 'selector' nor 'regex'")


def fetch_html(url: str, timeout: int = 15) -> str:
    """Fetch a page. Raises requests.RequestException on network failure."""
    response = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    response.raise_for_status()
    return response.text


@dataclass
class Product:
    name: str
    url: str
    target_price: float
    selector: str | None = None
    regex: str | None = None
    currency: str = "USD"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Product":
        return cls(
            name=data["name"],
            url=data["url"],
            target_price=float(data["target_price"]),
            selector=data.get("selector"),
            regex=data.get("regex"),
            currency=data.get("currency", "USD"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "url": self.url,
            "target_price": self.target_price,
            "currency": self.currency,
        }
        if self.selector:
            out["selector"] = self.selector
        if self.regex:
            out["regex"] = self.regex
        return out


@dataclass
class CheckResult:
    product: Product
    price: float | None = None
    error: str | None = None
    timestamp: str = field(default_factory=lambda: _now_iso())

    @property
    def ok(self) -> bool:
        return self.error is None and self.price is not None

    @property
    def below_target(self) -> bool:
        return self.ok and self.price <= self.product.target_price  # type: ignore[operator]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_products(path: str | Path) -> list[Product]:
    path = Path(path)
    if not path.exists():
        raise PriceTrackerError(f"products file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise PriceTrackerError("products file must contain a JSON list")
    products = []
    for i, item in enumerate(data):
        try:
            products.append(Product.from_dict(item))
        except (KeyError, TypeError, ValueError) as exc:
            raise PriceTrackerError(f"product #{i} is invalid: {exc}") from exc
    return products


def save_products(products: list[Product], path: str | Path) -> None:
    path = Path(path)
    path.write_text(
        json.dumps([p.to_dict() for p in products], indent=2) + "\n",
        encoding="utf-8",
    )


def load_history(path: str | Path) -> dict[str, list[dict[str, Any]]]:
    path = Path(path)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        logger.warning("history file %s is corrupt, starting fresh", path)
        return {}
    return data if isinstance(data, dict) else {}


def save_history(history: dict[str, list[dict[str, Any]]], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")


def check_product(product: Product, timeout: int = 15) -> CheckResult:
    """Check one product. Never raises for a bad page — returns an error result."""
    try:
        html = fetch_html(product.url, timeout=timeout)
        price = extract_price(html, selector=product.selector, regex=product.regex)
        return CheckResult(product=product, price=price)
    except requests.RequestException as exc:
        return CheckResult(product=product, error=f"network error: {exc}")
    except PriceNotFoundError as exc:
        return CheckResult(product=product, error=f"price not found: {exc}")
    except Exception as exc:  # never let one product kill the whole run
        return CheckResult(product=product, error=f"unexpected error: {exc!r}")


def check_all(products: list[Product], history_path: str | Path,
              timeout: int = 15) -> list[CheckResult]:
    """Check every product, append results to the history file, return results.

    A failure for one product is recorded in the history and logged, and
    the run continues with the next product.
    """
    history = load_history(history_path)
    results: list[CheckResult] = []
    for product in products:
        result = check_product(product, timeout=timeout)
        entry: dict[str, Any] = {"timestamp": result.timestamp, "url": product.url}
        if result.ok:
            entry["price"] = result.price
            logger.info("%s: %s %.2f (target %.2f)",
                        product.name, product.currency, result.price,
                        product.target_price)
        else:
            entry["error"] = result.error
            logger.warning("%s: FAILED — %s", product.name, result.error)
        history.setdefault(product.name, []).append(entry)
        results.append(result)
    save_history(history, history_path)
    return results


def latest_prices(history: dict[str, list[dict[str, Any]]]
                  ) -> dict[str, dict[str, Any] | None]:
    """Latest entry (price or error) per product, from a loaded history."""
    return {name: (entries[-1] if entries else None)
            for name, entries in history.items()}


def format_alert(result: CheckResult) -> str:
    p = result.product
    return (
        f"🔔 PRICE ALERT: {p.name} is now {p.currency} {result.price:.2f} "
        f"(target {p.currency} {p.target_price:.2f}) — {p.url}"
    )


def send_telegram_alert(message: str) -> bool:
    """Send a Telegram message if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set.

    Returns True if a message was sent, False if Telegram is not configured.
    Raises requests.RequestException if the API call itself fails.
    """
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return False
    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": message},
        timeout=15,
    )
    response.raise_for_status()
    return True
