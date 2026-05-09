# Ramp Bill Payment Priority Tool

An accounts payable prioritization engine that pulls open bills from [Ramp Bill Pay](https://ramp.com), scores them by payment urgency, and writes a ranked priority queue to a Google Sheet — giving the finance team a single daily view of what to approve and pay first.

Built as a portfolio demo showing practical finance automation with the Ramp API, Python, and Google Sheets.

---

## What It Does

- **Pulls open bills** from the Ramp API (or uses realistic mock data for demo)
- **Scores each bill** on an urgency curve based on due date, payment method lead time, and approval status
- **Rolls up to vendor level** using a weighted model: 50% exposure + 35% urgency + 15% concentration
- **Assigns priority bands**: 🔴 CRITICAL / 🟠 HIGH / 🟡 MEDIUM / 🟢 LOW
- **Writes to Google Sheets** with color-coded priority columns, frozen headers, and a timestamp

---

## Scoring Model

### Bill-Level Urgency (0–100)
| Days Until Due | Urgency Score |
|---|---|
| Overdue | 100 |
| Due today | 95 |
| 1–2 days | 85 |
| 3–5 days | 70 |
| 6–10 days | 50 |
| 11–20 days | 30 |
| 20+ days | 10 |

Payment method lead times shift urgency earlier: ACH = 3 days, Wire = 1 day, Check = 5 days.

### Vendor-Level Score
```
vendor_score = 0.50 × exposure + 0.35 × urgency + 0.15 × concentration
```
- **Exposure**: normalized total unpaid across all open bills
- **Urgency**: amount-weighted average bill urgency
- **Concentration**: largest overdue bill as % of total vendor exposure

---

## Setup

### 1. Clone and install dependencies

```bash
git clone <your-repo>
cd ramp-bill-priority
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Get Ramp API credentials

1. Log in to Ramp → **Settings → Developer → OAuth Apps**
2. Create a new app, request scopes: `bills:read`, `vendors:read`
3. Copy the `client_id` and `client_secret`

### 3. Set up Google Sheets API

1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Create or select a project
3. Enable **Google Sheets API** and **Google Drive API**
4. Go to **IAM & Admin → Service Accounts → Create Service Account**
5. Download the JSON key → save as `credentials.json` in the project root
6. Create a new Google Sheet — copy the ID from the URL:
   `https://docs.google.com/spreadsheets/d/**[THIS PART]**/edit`
7. Share the sheet with the service account email (found in `credentials.json` as `client_email`) with **Editor** access

### 4. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:
```
RAMP_CLIENT_ID=your_client_id
RAMP_CLIENT_SECRET=your_client_secret
RAMP_ENVIRONMENT=sandbox   # or production

GOOGLE_CREDENTIALS_FILE=credentials.json
GOOGLE_SPREADSHEET_ID=your_spreadsheet_id
```

---

## Running

```bash
# Live Ramp data → Google Sheet
python main.py

# Demo mode (mock data, no Ramp API needed)
python main.py --mock

# Skip Sheets output (console only)
python main.py --mock --no-sheets
```

---

## Output

**Console summary:**
```
============================================================
  RAMP BILL PAYMENT PRIORITY — RUN COMPLETE
============================================================
  Vendors ranked  : 12
  Total bills     : 15
  Total exposure  : $165,550.00
  Overdue bills   : 3
  Approval blocked: 4

  Vendor priority breakdown:
    🔴 CRITICAL : 2
    🟠 HIGH     : 4
    🟡 MEDIUM   : 4
    🟢 LOW      : 2

  Top 3 vendors to pay first:
    1. ABC General Contracting — CRITICAL (score: 84.5) $70,000.00
    2. AZ Property Insurance Group — CRITICAL (score: 81.2) $28,500.00
    ...

  📊 Google Sheet: https://docs.google.com/spreadsheets/d/...
============================================================
```

**Google Sheet tabs:**
- **Vendor Priority** — ranked vendor queue with scores and exposure
- **Bill Queue** — every open bill ranked by urgency with blocker flags

---

## Project Structure

```
ramp-bill-priority/
├── main.py           # Orchestrator
├── ramp_client.py    # Ramp API client (OAuth2)
├── scoring_engine.py # Bill + vendor scoring logic
├── sheets_output.py  # Google Sheets writer
├── mock_data.py      # Realistic demo data
├── config.py         # Env config and constants
├── requirements.txt
├── .env.example
└── .gitignore
```

---

## Future Enhancements

- Webhook listener for real-time bill lifecycle events
- Claude-generated natural language summaries ("Why is this vendor critical?")
- Cash-constrained payment optimizer
- Slack/email daily digest
- Historical score tracking and trend charts

---

*Built as a portfolio demo for finance automation roles. All credentials are excluded from version control via `.gitignore`.*
