"""
Google Sheets output layer — writes ranked vendor and bill data to a spreadsheet.
Uses a service account for authentication (no user OAuth flow needed).
"""

import logging
from datetime import datetime
from typing import Any

import gspread
from google.oauth2.service_account import Credentials

import config

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# Priority band → RGB hex background color
PRIORITY_COLORS: dict[str, dict] = {
    "CRITICAL": {"red": 1.0,  "green": 0.267, "blue": 0.267},  # #FF4444
    "HIGH":     {"red": 1.0,  "green": 0.549, "blue": 0.0},    # #FF8C00
    "MEDIUM":   {"red": 1.0,  "green": 0.843, "blue": 0.0},    # #FFD700
    "LOW":      {"red": 0.565,"green": 0.933, "blue": 0.565},   # #90EE90
}

VENDOR_HEADERS = [
    "Rank", "Vendor Name", "Priority Band", "Total Score",
    "Exposure Score", "Urgency Score", "Concentration Score",
    "Total Unpaid ($)", "Open Bills", "Oldest Due Date",
    "Approval Blocked", "Bill IDs",
]

BILL_HEADERS = [
    "Rank", "Bill ID", "Vendor Name", "Priority Band", "Bill Score",
    "Due Date", "Days Until Due", "Unpaid Amount ($)", "Payment Method",
    "Approval Status", "Approval Blocked", "Overdue", "Notes",
]


def _priority_color(band: str) -> dict:
    return PRIORITY_COLORS.get(band, {"red": 1.0, "green": 1.0, "blue": 1.0})


class SheetsOutput:
    """Writes priority data to a Google Spreadsheet."""

    def __init__(
        self,
        credentials_file: str = config.GOOGLE_CREDENTIALS_FILE,
        spreadsheet_id: str = config.GOOGLE_SPREADSHEET_ID,
    ) -> None:
        creds = Credentials.from_service_account_file(credentials_file, scopes=SCOPES)
        self._gc = gspread.authorize(creds)
        self._spreadsheet = self._gc.open_by_key(spreadsheet_id)
        self.spreadsheet_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}"

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_or_create_sheet(self, title: str) -> gspread.Worksheet:
        """Return an existing worksheet by title, or create it."""
        try:
            ws = self._spreadsheet.worksheet(title)
        except gspread.WorksheetNotFound:
            ws = self._spreadsheet.add_worksheet(title=title, rows=500, cols=20)
        return ws

    def _apply_header_format(self, ws: gspread.Worksheet, num_cols: int) -> None:
        """Bold and freeze the header row."""
        ws.freeze(rows=1)
        header_range = f"A1:{chr(64 + num_cols)}1"
        ws.format(
            header_range,
            {
                "textFormat": {"bold": True, "fontSize": 11},
                "backgroundColor": {"red": 0.22, "green": 0.22, "blue": 0.22},
                "textFormat": {"bold": True, "foregroundColor": {"red": 1.0, "green": 1.0, "blue": 1.0}},
                "horizontalAlignment": "CENTER",
            },
        )

    def _color_priority_column(
        self, ws: gspread.Worksheet, col_index: int, rows: list[list[Any]]
    ) -> None:
        """Apply background color to each cell in the priority band column."""
        requests = []
        for row_num, row in enumerate(rows, start=2):  # data starts at row 2
            band = row[col_index - 1]  # col_index is 1-based
            color = _priority_color(band)
            requests.append(
                {
                    "repeatCell": {
                        "range": {
                            "sheetId": ws.id,
                            "startRowIndex": row_num - 1,
                            "endRowIndex": row_num,
                            "startColumnIndex": col_index - 1,
                            "endColumnIndex": col_index,
                        },
                        "cell": {
                            "userEnteredFormat": {
                                "backgroundColor": color,
                                "textFormat": {"bold": True},
                            }
                        },
                        "fields": "userEnteredFormat(backgroundColor,textFormat)",
                    }
                }
            )
        if requests:
            self._spreadsheet.batch_update({"requests": requests})

    def _add_timestamp(self, ws: gspread.Worksheet, row: int, col: int) -> None:
        ts = f"Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        ws.update_cell(row, col, ts)

    # ------------------------------------------------------------------
    # Public methods
    # ------------------------------------------------------------------

    def update_vendor_sheet(self, vendors: list[dict]) -> None:
        """Write ranked vendor data to the 'Vendor Priority' tab."""
        ws = self._get_or_create_sheet("Vendor Priority")
        ws.clear()

        rows: list[list[Any]] = []
        for rank, v in enumerate(vendors, start=1):
            rows.append([
                rank,
                v.get("vendor_name", ""),
                v.get("priority_band", ""),
                v.get("vendor_score", 0),
                v.get("exposure_score", 0),
                v.get("urgency_score", 0),
                v.get("concentration_score", 0),
                round(v.get("total_unpaid", 0), 2),
                v.get("open_bill_count", 0),
                v.get("oldest_due_date", ""),
                "Yes" if v.get("approval_blocked") else "No",
                v.get("bill_ids", ""),
            ])

        ws.update([VENDOR_HEADERS] + rows, value_input_option="USER_ENTERED")
        self._apply_header_format(ws, len(VENDOR_HEADERS))
        self._color_priority_column(ws, col_index=3, rows=rows)  # "Priority Band" = col 3
        self._add_timestamp(ws, row=len(rows) + 3, col=1)
        logger.info(f"Vendor Priority sheet updated with {len(vendors)} vendors.")

    def update_bill_sheet(self, bills: list[dict]) -> None:
        """Write ranked bill data to the 'Bill Queue' tab."""
        ws = self._get_or_create_sheet("Bill Queue")
        ws.clear()

        rows: list[list[Any]] = []
        for rank, b in enumerate(bills, start=1):
            notes_parts = []
            if b.get("is_overdue"):
                notes_parts.append("OVERDUE")
            if b.get("approval_blocked"):
                notes_parts.append("Needs approval")
            if b.get("payment_method_risk"):
                notes_parts.append("Payment lead-time risk")

            approval_status = (
                b.get("approval_status") or b.get("status") or "Unknown"
            ).title()

            rows.append([
                rank,
                str(b.get("id") or b.get("bill_id", "")),
                b.get("vendor_name") or b.get("vendor", {}).get("name", ""),
                b.get("priority_band", ""),
                b.get("bill_score", 0),
                b.get("due_date", ""),
                b.get("days_until_due", ""),
                round(b.get("unpaid_amount", 0), 2),
                b.get("payment_method_normalized", ""),
                approval_status,
                "Yes" if b.get("approval_blocked") else "No",
                "Yes" if b.get("is_overdue") else "No",
                " | ".join(notes_parts),
            ])

        ws.update([BILL_HEADERS] + rows, value_input_option="USER_ENTERED")
        self._apply_header_format(ws, len(BILL_HEADERS))
        self._color_priority_column(ws, col_index=4, rows=rows)  # "Priority Band" = col 4
        self._add_timestamp(ws, row=len(rows) + 3, col=1)
        logger.info(f"Bill Queue sheet updated with {len(bills)} bills.")
