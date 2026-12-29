# Vinyl Radar

An iPhone-friendly PWA and self-hostable price tracker for vinyl records.

## What works
- Wishlist with separate editions and retailer offers.
- Multiple retailer listings per edition.
- GBP target prices and UK-shipping requirement.
- Price history stored in SQLite.
- Scheduled checks of product URLs.
- Price-drop email alerts when a newly checked price is at or below your target.
- JSON-LD / Open Graph price extraction, with conservative stock detection.
- Export and import of the wishlist.

## Important limitations
This is a deployable MVP, not a universal retailer integration. Retailers change page markup, block automated requests, and may prohibit scraping. The checker only reads publicly accessible product pages and structured metadata. A retailer API or affiliate feed is more reliable where available. A page that cannot be parsed is marked as needing attention; the app does not invent a price or stock status.

The backend must be hosted and running for scheduled checks and email alerts. The PWA can be installed on iPhone, but iOS web push requires HTTPS and additional push configuration. This MVP uses email alerts.

## Run locally
Requires Python 3.11+.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app:app --host 0.0.0.0 --port 8000
```
Open http://localhost:8000

## Configure
Set `CHECK_INTERVAL_MINUTES` in `.env` (default 360 = every 6 hours).
For login, set `APP_USERNAME` and `APP_PASSWORD`. For email alerts, configure SMTP values in `.env`. If SMTP is not configured, price history still updates but no email is sent.

Example SMTP settings are provider-specific. Use an app password where required. Do not commit `.env` or share credentials.

## Deploy
Deploy this folder to a Python host that supports a persistent disk and a continuously running web process. Set environment variables from `.env.example`, use HTTPS, and keep the SQLite database on persistent storage. The app requires HTTP Basic authentication using `APP_USERNAME` and `APP_PASSWORD`; configure both in the hosting provider before using the app. The `/health` endpoint is intentionally unauthenticated for the host health check. Use a long, unique password and do not commit real credentials to GitHub.

## Retailer coverage
The default retailer list is a starter list, not a guarantee that every site can be parsed or ships to every UK postcode. Add a direct product URL for each offer and confirm the retailer's UK delivery terms. Shipping eligibility and shipping cost can vary by product and destination. The app records your UK-shipping confirmation per offer; it cannot infer a guaranteed delivery promise from every retailer page.
