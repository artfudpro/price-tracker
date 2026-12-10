"""Command-line interface for price-tracker.

Usage:
    python -m price_tracker check [--products products.json] [--history data/history.json]
    python -m price_tracker list  [--products products.json] [--history data/history.json]
    python -m price_tracker add   --name NAME --url URL --target 99.99 [--selector ".price"] [--regex ...]
    python -m price_tracker remove --name NAME
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .core import (
    PriceTrackerError,
    Product,
    check_all,
    format_alert,
    latest_prices,
    load_history,
    load_products,
    save_products,
    send_telegram_alert,
)

DEFAULT_PRODUCTS = Path("products.json")
DEFAULT_HISTORY = Path("data") / "history.json"


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--products", type=Path, default=DEFAULT_PRODUCTS,
        help="path to the products JSON file (default: products.json)",
    )
    parser.add_argument(
        "--history", type=Path, default=DEFAULT_HISTORY,
        help="path to the price-history JSON file (default: data/history.json)",
    )
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="show debug output")


def cmd_check(args: argparse.Namespace) -> int:
    try:
        products = load_products(args.products)
    except PriceTrackerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not products:
        print(f"no products to track in {args.products}")
        return 0

    results = check_all(products, args.history)
    alerts = [r for r in results if r.below_target]
    failed = [r for r in results if not r.ok]

    print()
    for result in results:
        if result.ok:
            status = "BELOW TARGET 🎉" if result.below_target else "ok"
            print(f"  {result.product.name}: "
                  f"{result.product.currency} {result.price:.2f} "
                  f"(target {result.product.currency} "
                  f"{result.product.target_price:.2f}) — {status}")
        else:
            print(f"  {result.product.name}: FAILED — {result.error}")

    for result in alerts:
        message = format_alert(result)
        print(f"\n{message}")
        try:
            if send_telegram_alert(message):
                print("  (Telegram alert sent)")
        except Exception as exc:  # Telegram must never break the run
            print(f"  (Telegram alert failed: {exc})", file=sys.stderr)

    print(f"\nChecked {len(results)} product(s): "
          f"{len(results) - len(failed)} ok, {len(failed)} failed, "
          f"{len(alerts)} below target. History saved to {args.history}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    try:
        products = load_products(args.products)
    except PriceTrackerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    history = load_history(args.history)
    latest = latest_prices(history)

    if not products:
        print(f"no products in {args.products}")
        return 0
    for product in products:
        entry = latest.get(product.name)
        if entry and "price" in entry:
            print(f"  {product.name}: {product.currency} {entry['price']:.2f} "
                  f"as of {entry['timestamp']} (target "
                  f"{product.currency} {product.target_price:.2f})")
        elif entry and "error" in entry:
            print(f"  {product.name}: last check failed — {entry['error']} "
                  f"(target {product.currency} {product.target_price:.2f})")
        else:
            print(f"  {product.name}: never checked yet "
                  f"(target {product.currency} {product.target_price:.2f})")
        print(f"      {product.url}")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    if not args.selector and not args.regex:
        print("error: provide --selector or --regex so the price can be found",
              file=sys.stderr)
        return 2
    try:
        products = load_products(args.products)
    except PriceTrackerError:
        products = []  # missing/invalid file: start fresh
    if any(p.name == args.name for p in products):
        print(f"error: a product named {args.name!r} already exists",
              file=sys.stderr)
        return 2
    products.append(Product(
        name=args.name, url=args.url, target_price=args.target,
        selector=args.selector, regex=args.regex,
        currency=args.currency,
    ))
    save_products(products, args.products)
    print(f"added {args.name!r} to {args.products}")
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    try:
        products = load_products(args.products)
    except PriceTrackerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    kept = [p for p in products if p.name != args.name]
    if len(kept) == len(products):
        print(f"error: no product named {args.name!r} in {args.products}",
              file=sys.stderr)
        return 2
    save_products(kept, args.products)
    print(f"removed {args.name!r} from {args.products}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="price-tracker",
        description="Track product prices and alert when they drop below a target.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="check all products once")
    _add_common(p_check)
    p_check.set_defaults(func=cmd_check)

    p_list = sub.add_parser("list", help="show tracked products and latest prices")
    _add_common(p_list)
    p_list.set_defaults(func=cmd_list)

    p_add = sub.add_parser("add", help="add a product to track")
    p_add.add_argument("--products", type=Path, default=DEFAULT_PRODUCTS)
    p_add.add_argument("--name", required=True)
    p_add.add_argument("--url", required=True)
    p_add.add_argument("--target", required=True, type=float,
                       help="target price — alert when the price is at or below this")
    p_add.add_argument("--selector", help="CSS selector for the price element")
    p_add.add_argument("--regex", help="regex with a capture group for the price")
    p_add.add_argument("--currency", default="USD")
    p_add.set_defaults(func=cmd_add)

    p_remove = sub.add_parser("remove", help="stop tracking a product")
    p_remove.add_argument("--products", type=Path, default=DEFAULT_PRODUCTS)
    p_remove.add_argument("--name", required=True)
    p_remove.set_defaults(func=cmd_remove)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _setup_logging(getattr(args, "verbose", False))
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
