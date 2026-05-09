"""
Configuration and constants for the Ramp Bill Payment Priority Tool.
Loads environment variables and defines scoring weights and thresholds.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# --- Ramp API ---
RAMP_CLIENT_ID: str = os.getenv("RAMP_CLIENT_ID", "")
RAMP_CLIENT_SECRET: str = os.getenv("RAMP_CLIENT_SECRET", "")
RAMP_ENVIRONMENT: str = os.getenv("RAMP_ENVIRONMENT", "sandbox")

RAMP_TOKEN_URL = "https://api.ramp.com/v1/public/customer/token"

RAMP_BASE_URLS = {
    "sandbox": "https://demo-api.ramp.com/developer/v1",
    "production": "https://api.ramp.com/developer/v1",
}
RAMP_BASE_URL: str = RAMP_BASE_URLS.get(RAMP_ENVIRONMENT, RAMP_BASE_URLS["sandbox"])

# --- Google Sheets ---
GOOGLE_CREDENTIALS_FILE: str = os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
GOOGLE_SPREADSHEET_ID: str = os.getenv("GOOGLE_SPREADSHEET_ID", "")

# --- Scoring Weights ---
WEIGHT_EXPOSURE: float = 0.50
WEIGHT_URGENCY: float = 0.35
WEIGHT_CONCENTRATION: float = 0.15

# --- Priority Bands ---
PRIORITY_CRITICAL_THRESHOLD: float = 80.0
PRIORITY_HIGH_THRESHOLD: float = 60.0
PRIORITY_MEDIUM_THRESHOLD: float = 40.0

# --- Payment Method Lead Times (business days) ---
PAYMENT_LEAD_TIMES: dict[str, int] = {
    "ACH": 3,
    "WIRE": 1,
    "CHECK": 5,
    "CARD": 0,
    "UNKNOWN": 2,
}
