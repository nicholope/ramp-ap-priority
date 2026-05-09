# Ramp AP Priority

A Python-based accounts payable prioritization engine that connects to the [Ramp Bill Pay API](https://docs.ramp.com/developer-guide/v1/apis/bills), scores open bills by payment urgency, and publishes a ranked priority queue to Google Sheets — giving finance teams a single daily view of what to approve and pay first.

Built as a portfolio project demonstrating practical finance automation with live API integrations, explainable scoring models, and automated reporting.

---

## The Problem

AP teams managing dozens of open bills across multiple vendors have no consistent way to rank payment urgency. Sorting by due date alone misses large-dollar exposure. Averages understate risk when one vendor has a large overdue invoice buried under many small current ones.

This tool solves that with a weighted, explainable priority model.

---

## How It Works

1. **Pulls open bills** from the Ramp API using OAuth2 client credentials
2. **Scores each bill** on an urgency curve based on due date proximity, payment method lead time, and approval status
3. **Rolls up to vendor level** using a weighted composite score
4. **Assigns priority bands** — 🔴 CRITICAL / 🟠 HIGH / 🟡 MEDIUM / 🟢 LOW
5. **Writes to Google Sheets** with color-coded formatting, frozen headers, and a run timestamp
6. **Falls back to realistic mock data** when no open bills exist (useful for demos)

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

Payment method lead times are applied before scoring — ACH = 3 days, Wire = 1 day, Check = 5 days — so a check due in 4 days scores as urgently as an ACH due tomorrow.

### Vendor-Level Score

```
vendor_score = 0.50 × exposure + 0.35 × urgency + 0.15 × concentration
```

| Component | Definition |
|---|---|
| **Exposure** | Normalized total unpaid across all open bills |
| **Urgency** | Amount-weighted average bill urgency (avoids underweighting large late invoices) |
| **Concentration** | Largest overdue bill as % of total vendor exposure |

This weighting keeps large-dollar exposure dominant while still surfacing vendors with urgent near-due bills and concentrated overdue risk.

---

## Output

**Console summary on each run:**
```
============================================================
  RAMP BILL PAYMENT PRIORITY — RUN COMPLETE
============================================================
  Vendors ranked  : 12
  Total bills     : 15
  Total exposure  : $165,550.00
  Overdue bills   : 4
  Approval blocked: 4

  Vendor priority breakdown:
    🔴 CRITICAL : 1
    🟠 HIGH     : 3
    🟡 MEDIUM   : 5
    🟢 LOW      : 3

  Top 3 vendors to pay first:
    1. ABC General Contracting — CRITICAL (score: 89.32) $70,000.00
    2. AZ Property Insurance Group — HIGH (score: 74.10) $28,500.00
    3. Southwest Electric Co. — HIGH (score: 68.50) $12,300.00

  📊 Google Sheet: https://docs.google.com/spreadsheets/d/...
============================================================
```

**Google Sheet (auto-updated on each run):**

| Tab | Contents |
|---|---|
| **Vendor Priority** | Ranked vendors with composite score, exposure, urgency, concentration, approval flag |
| **Bill Queue** | Every open bill ranked by urgency with due date, days until due, payment method, blocker flags |

Priority band cells are color-coded (red → orange → yellow → green) for at-a-glance review.

---

## Setup

### Requirements
- Python 3.11+
- Ramp account with API access
- Google Cloud project with Sheets + Drive APIs enabled

### 1. Clone and install

```bash
git clone https://github.com/nicholope/ramp-ap-priority.git
cd ramp-ap-priority
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Ramp API credentials

1. Log in to Ramp → **Settings → Developer → OAuth Apps**
2. Create a new app, request scopes: `bills:read`, `vendors:read`
3. Copy your `client_id` and `client_secret`

### 3. Google Sheets setup

1. Go to [Google Cloud Console](https://console.cloud.google.com) → create a project
2. Enable **Google Sheets API** and **Google Drive API**
3. Create a **Service Account** under IAM → download the JSON key
4. Create a blank Google Sheet and copy its ID from the URL
5. Share the sheet with the service account email (`client_email` in the JSON) as **Editor**

### 4. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:
```env
RAMP_CLIENT_ID=your_client_id
RAMP_CLIENT_SECRET=your_client_secret
RAMP_ENVIRONMENT=production        # or sandbox

GOOGLE_CREDENTIALS_FILE=credentials.json
GOOGLE_SPREADSHEET_ID=your_sheet_id
```

---

## Usage

```bash
# Live Ramp data → Google Sheet
python main.py

# Demo mode with mock data (no Ramp API required)
python main.py --mock

# Console output only, skip Sheets
python main.py --mock --no-sheets
```

---

## Project Structure

```
ramp-ap-priority/
├── main.py            # Orchestrator — fetch, score, output
├── ramp_client.py     # Ramp API client (OAuth2 + pagination)
├── scoring_engine.py  # Bill-level and vendor-level scoring logic
├── sheets_output.py   # Google Sheets writer with formatting
├── mock_data.py       # Realistic demo data (property management AP)
├── config.py          # Environment config and scoring constants
├── requirements.txt
├── .env.example
└── .gitignore
```

---

## Configurable Parameters

All scoring weights and thresholds are set in `config.py` and can be adjusted without touching the scoring logic:

| Parameter | Default | Description |
|---|---|---|
| `WEIGHT_EXPOSURE` | 0.50 | Vendor exposure weight |
| `WEIGHT_URGENCY` | 0.35 | Urgency weight |
| `WEIGHT_CONCENTRATION` | 0.15 | Concentration weight |
| `PRIORITY_CRITICAL_THRESHOLD` | 80 | Minimum score for CRITICAL band |
| `PRIORITY_HIGH_THRESHOLD` | 60 | Minimum score for HIGH band |
| `PRIORITY_MEDIUM_THRESHOLD` | 40 | Minimum score for MEDIUM band |

---

## Roadmap

- [ ] Webhook listener for real-time Ramp bill lifecycle events
- [ ] Claude-generated natural language summaries ("Why is this vendor critical?")
- [ ] Slack / email daily digest
- [ ] Historical score tracking and trend visualization
- [ ] Cash-constrained payment optimizer
- [ ] Entity- or property-level ranking views

---

## Security Notes

- API credentials and service account keys are excluded from version control via `.gitignore`
- The tool is read-only — it never initiates payments or modifies Ramp data
- All payment decisions remain human-controlled

---

*Built by [Nick Lopez](https://github.com/nicholope) as a finance automation portfolio project.*
