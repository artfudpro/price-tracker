# price-tracker

A small Python CLI that watches product prices for you. Give it a list of
products, each with a target price, and it checks each product page, records
the price over time, and alerts you when a price drops to (or below) your
target.

## The problem it solves

Checking a product page every day to see if the price dropped is boring and
easy to forget. `price-tracker` does it for you: run it on a schedule (cron,
GitHub Actions, a Raspberry Pi — anything that can run Python), and it keeps
a timestamped history of every price it sees and tells you when a deal
appears.

## Install

Requires Python 3.10+.

```bash
git clone https://github.com/artfudpro/price-tracker.git
cd price-tracker
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Quick start

```bash
# 1. Copy the example products file and edit it with real products
cp products.example.json products.json

# 2. Check all products once
python -m price_tracker check

# 3. See tracked products and their latest prices
python -m price_tracker list
```

## Products file

`products.json` is a JSON list. Each product needs a `name`, a `url`, a
`target_price`, and either a `selector` (CSS) or a `regex` to find the price
on the page. `currency` is optional (default `USD`).

```json
[
  {
    "name": "Wireless Headphones",
    "url": "https://example.com/products/wireless-headphones",
    "selector": ".product-price",
    "target_price": 49.99,
    "currency": "USD"
  },
  {
    "name": "Mechanical Keyboard",
    "url": "https://example.com/products/mechanical-keyboard",
    "regex": "data-price=\"([0-9]+\\.[0-9]{2})\"",
    "target_price": 79.00
  }
]
```

### Writing selectors and regexes

1. Open the product page in your browser, right-click the price, and choose
   **Inspect**. Note the element's class or id.
2. Prefer a specific selector, e.g. `.price-current`, `#priceblock_ourprice`,
   or `span[data-testid="price"]`. Test it in the browser console with
   `document.querySelector(".price-current").innerText`.
3. Use a regex when the price only appears in the page source (e.g. inside a
   JSON blob or a `data-price` attribute). The **first capture group** is
   used as the price; without a capture group the whole match is used.
   Example: `"price":\s*"?([0-9]+\.[0-9]{2})"?`.
4. Prices are parsed leniently: `$1,299.99`, `1.299,99`, and `49.95` all work.
   The first number found in the matched text is used, so pick a selector
   that contains only the price, not e.g. "was $99, now $49".

## Usage

```
python -m price_tracker check [--products products.json] [--history data/history.json]
python -m price_tracker list  [--products products.json] [--history data/history.json]
python -m price_tracker add --name "Headphones" --url https://example.com/... \
    --target 49.99 --selector ".product-price"
python -m price_tracker remove --name "Headphones"
```

- `check` — fetches every product, appends a timestamped entry to the
  history file (`data/history.json` by default), prints a clear
  `🔔 PRICE ALERT` for anything at or below its target, and exits 0 even
  if some products failed (failures are logged and recorded, not fatal).
- `list` — shows each product with its latest recorded price (or last error).
- `add` / `remove` — manage `products.json`. `add` requires `--selector` or
  `--regex`.

### Price history

History is stored in `data/history.json` (gitignored — it's your data, not
source code):

```json
{
  "Wireless Headphones": [
    {"timestamp": "2026-12-10T02:00:00+00:00", "url": "https://example.com/...", "price": 59.99},
    {"timestamp": "2026-12-11T02:00:00+00:00", "url": "https://example.com/...", "price": 49.99}
  ]
}
```

Failed checks are recorded too, as `{"timestamp": ..., "error": "..."}`.

### Running on a schedule

```cron
# every day at 09:00
0 9 * * * cd /path/to/price-tracker && .venv/bin/python -m price_tracker check >> tracker.log 2>&1
```

## Telegram alerts (optional)

If you want alerts on your phone as well as in the terminal:

1. Message [@BotFather](https://t.me/BotFather) on Telegram, send `/newbot`,
   and copy the bot token it gives you.
2. Start a chat with your new bot (send it any message), then find your chat
   id — e.g. open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a
   browser and look for `"chat":{"id": ...}`.
3. Set the environment variables (never put tokens in the code or in
   `products.json`):

   ```bash
   export TELEGRAM_BOT_TOKEN="123456:ABC-DEF..."
   export TELEGRAM_CHAT_ID="123456789"
   python -m price_tracker check
   ```

When both variables are set, every below-target alert is also sent via the
Telegram Bot API. When they are not set, alerts are terminal-only and
nothing is sent anywhere. If the Telegram call fails, the failure is printed
and the run still completes.

## How failures are handled

A single bad product never stops a run:

- **Network error / timeout / non-200 response** — logged, recorded in the
  history as an error, next product is checked.
- **Selector matches nothing / regex matches nothing** — logged as "price not
  found", run continues.
- **Matched text is not a number** — same as above.

## Honest notes / limitations

- **Live-site scraping is untested and fragile.** This tool was verified
  against a local test page served on localhost (see `tests/`). It has not
  been tested against any real store. Real sites change their HTML, use
  JavaScript to render prices, or block bots — when that happens your
  selector will stop matching and the check will be logged as a failure.
  Re-inspect the page and update the selector/regex when that happens.
- **Respect the site's terms.** Some stores prohibit scraping in their terms
  of service, and many have official APIs or price-alert features — prefer
  those when they exist. Keep check frequency modest (e.g. once a day).
- Prices are extracted from the HTML the server returns; pages that render
  prices only in JavaScript will not work with this tool.

## Tests

```bash
python -m unittest discover -s tests -v
```

The tests cover price parsing, selector/regex extraction, graceful failure
on broken selectors, and history append behaviour, using a local HTML
fixture — no network access to real sites.

## License

MIT — see [LICENSE](LICENSE).
