# Vinyl Radar

A personal UK vinyl watchlist and price tracker built with FastAPI, SQLite and a responsive web interface.

## Current functionality

- Private app access using HTTP Basic Authentication (`APP_USERNAME` and `APP_PASSWORD`).
- Add, edit and remove vinyl editions and retailer listing links.
- Set a target price and record price history.
- Vinted UK search shortcut and manual retailer listing entry. These open searches on the marketplaces themselves; they do not scrape marketplace search results.
- Gmail-compatible SMTP alerts using a Google App Password.
- UK-shipping confirmation on each offer before it can trigger a target-price alert.
- Persistent SQLite storage when deployed with the included Render disk configuration.

## Marketplace scope for the first version

- eBay and Amazon are excluded from this MVP. No developer or affiliate registrations are needed.
- Vinted search opens Vinted UK in a browser. Add individual listing URLs manually to the watchlist.
- Automated Vinted price checks are disabled because unauthorised scraping is not supported.
- Other retailer product URLs can be added manually. Price checks depend on the retailer page exposing a compatible price and availability structure; results must be tested and may fail for some shops.

## Local run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app:app --host 0.0.0.0 --port 8000
```

Set `APP_USERNAME` and `APP_PASSWORD` before starting. The health endpoint `/health` is intentionally unauthenticated for hosting health checks; the app and API require Basic Auth.

## Gmail SMTP

Use these Render environment variables:

- `SMTP_HOST=smtp.gmail.com`
- `SMTP_PORT=587`
- `SMTP_USERNAME=your-full-gmail-address`
- `SMTP_PASSWORD=your-16-character-google-app-password`
- `SMTP_FROM=your-full-gmail-address`
- `USER_EMAIL=where-alerts-should-be-sent`

Create a Google App Password with 2-Step Verification enabled. Never commit `.env`, app passwords, API keys or credentials to GitHub.

## Render

Use the included `render.yaml` as a Blueprint. Configure all `sync: false` environment variables in the Render dashboard. The persistent disk is mounted at `/var/data`.
