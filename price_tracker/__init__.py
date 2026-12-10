"""price_tracker package."""

from .core import (  # noqa: F401
    CheckResult,
    PriceNotFoundError,
    PriceTrackerError,
    Product,
    check_all,
    check_product,
    extract_price,
    fetch_html,
    format_alert,
    latest_prices,
    load_history,
    load_products,
    parse_price,
    save_history,
    save_products,
    send_telegram_alert,
)

__version__ = "1.0.0"
__all__ = [
    "CheckResult",
    "PriceNotFoundError",
    "PriceTrackerError",
    "Product",
    "check_all",
    "check_product",
    "extract_price",
    "fetch_html",
    "format_alert",
    "latest_prices",
    "load_history",
    "load_products",
    "parse_price",
    "save_history",
    "save_products",
    "send_telegram_alert",
]
