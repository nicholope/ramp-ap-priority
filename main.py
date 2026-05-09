"""
Ramp Bill Payment Priority Tool — main entry point.

Pulls open bills from Ramp, scores and ranks them, then writes
the ranked output to a Google Sheet.
"""

import logging
import sys

import config
from ramp_client import RampClient, RampAPIError, RampAuthError
from scoring_engine import ScoringEngine
from sheets_output import SheetsOutput
from mock_data import get_mock_bills

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def fetch_bills(use_mock: bool = False) -> list[dict]:
    """Fetch bills from Ramp API, falling back to mock data if needed."""
    if use_mock:
        logger.info("Using mock bill data for demo.")
        return get_mock_bills()

    try:
        client = RampClient()
        bills = client.get_open_bills()
        if not bills:
            logger.warning("No open bills found in Ramp — falling back to mock data for demo.")
            return get_mock_bills()
        logger.info(f"Loaded {len(bills)} live bills from Ramp.")
        return bills
    except RampAuthError as e:
        logger.error(f"Ramp auth error: {e}")
        logger.info("Falling back to mock data for demo.")
        return get_mock_bills()
    except RampAPIError as e:
        logger.error(f"Ramp API error: {e}")
        logger.info("Falling back to mock data for demo.")
        return get_mock_bills()


def print_summary(vendors: list[dict], bills: list[dict], sheet_url: str) -> None:
    """Print a concise console summary of the priority run."""
    band_counts: dict[str, int] = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for v in vendors:
        band_counts[v.get("priority_band", "LOW")] = (
            band_counts.get(v.get("priority_band", "LOW"), 0) + 1
        )

    total_exposure = sum(v.get("total_unpaid", 0) for v in vendors)
    blocked_count = sum(1 for b in bills if b.get("approval_blocked"))
    overdue_count = sum(1 for b in bills if b.get("is_overdue"))

    print("\n" + "=" * 60)
    print("  RAMP BILL PAYMENT PRIORITY — RUN COMPLETE")
    print("=" * 60)
    print(f"  Vendors ranked  : {len(vendors)}")
    print(f"  Total bills     : {len(bills)}")
    print(f"  Total exposure  : ${total_exposure:,.2f}")
    print(f"  Overdue bills   : {overdue_count}")
    print(f"  Approval blocked: {blocked_count}")
    print()
    print("  Vendor priority breakdown:")
    print(f"    🔴 CRITICAL : {band_counts['CRITICAL']}")
    print(f"    🟠 HIGH     : {band_counts['HIGH']}")
    print(f"    🟡 MEDIUM   : {band_counts['MEDIUM']}")
    print(f"    🟢 LOW      : {band_counts['LOW']}")
    print()
    print(f"  Top 3 vendors to pay first:")
    for i, v in enumerate(vendors[:3], 1):
        print(
            f"    {i}. {v['vendor_name']} — "
            f"{v['priority_band']} (score: {v['vendor_score']}) "
            f"${v['total_unpaid']:,.2f}"
        )
    print()
    if sheet_url:
        print(f"  📊 Google Sheet: {sheet_url}")
    print("=" * 60 + "\n")


def main() -> None:
    use_mock = "--mock" in sys.argv
    skip_sheets = "--no-sheets" in sys.argv

    logger.info(f"Starting priority run | env={config.RAMP_ENVIRONMENT} | mock={use_mock}")

    # 1. Fetch bills
    bills = fetch_bills(use_mock=use_mock)
    logger.info(f"Working with {len(bills)} bills.")

    # 2. Score
    engine = ScoringEngine()
    scored_bills = engine.score_bills(bills)
    vendors = engine.score_vendors(scored_bills)

    # Sort bills by score descending
    scored_bills.sort(key=lambda b: b["bill_score"], reverse=True)

    # 3. Push to Google Sheets
    sheet_url = ""
    if not skip_sheets:
        if not config.GOOGLE_SPREADSHEET_ID:
            logger.warning(
                "GOOGLE_SPREADSHEET_ID not set — skipping Sheets output. "
                "Use --no-sheets to suppress this warning."
            )
        elif not config.GOOGLE_CREDENTIALS_FILE:
            logger.warning("GOOGLE_CREDENTIALS_FILE not set — skipping Sheets output.")
        else:
            try:
                sheets = SheetsOutput()
                sheets.update_vendor_sheet(vendors)
                sheets.update_bill_sheet(scored_bills)
                sheet_url = sheets.spreadsheet_url
                logger.info("Google Sheet updated successfully.")
            except Exception as e:
                logger.error(f"Sheets update failed: {e}")

    # 4. Console summary
    print_summary(vendors, scored_bills, sheet_url)


if __name__ == "__main__":
    main()
