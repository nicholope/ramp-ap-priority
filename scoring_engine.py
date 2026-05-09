"""
Scoring engine — computes bill-level urgency and vendor-level priority scores.

Scoring model:
  Bill urgency (0–100): urgency curve based on days until due + lead-time adjustment
  Vendor score        : 50% exposure + 35% urgency + 15% concentration
"""

import logging
from datetime import date, datetime
from typing import Optional

import config

logger = logging.getLogger(__name__)


def _parse_date(value: Optional[str]) -> Optional[date]:
    """Parse an ISO date string (YYYY-MM-DD or datetime) into a date object."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except (ValueError, AttributeError):
        try:
            return date.fromisoformat(str(value)[:10])
        except ValueError:
            return None


def _urgency_from_days(days_until_due: int) -> float:
    """Convert days-until-due into a 0–100 urgency score."""
    if days_until_due < 0:
        return 100.0  # Overdue
    if days_until_due == 0:
        return 95.0
    if days_until_due <= 2:
        return 85.0
    if days_until_due <= 5:
        return 70.0
    if days_until_due <= 10:
        return 50.0
    if days_until_due <= 20:
        return 30.0
    return 10.0


def _lead_time_for_method(payment_method: Optional[str]) -> int:
    """Return payment lead-time days for a given payment method."""
    if not payment_method:
        return config.PAYMENT_LEAD_TIMES["UNKNOWN"]
    return config.PAYMENT_LEAD_TIMES.get(payment_method.upper(), config.PAYMENT_LEAD_TIMES["UNKNOWN"])


def _normalize(values: list[float]) -> list[float]:
    """Min-max normalize a list of floats to [0, 100]."""
    if not values:
        return values
    lo, hi = min(values), max(values)
    if hi == lo:
        return [50.0 for _ in values]
    return [(v - lo) / (hi - lo) * 100 for v in values]


class ScoringEngine:
    """Computes payment priority scores for bills and vendors."""

    def classify_priority(self, score: float) -> str:
        """Return a priority band string for a given score."""
        if score >= config.PRIORITY_CRITICAL_THRESHOLD:
            return "CRITICAL"
        if score >= config.PRIORITY_HIGH_THRESHOLD:
            return "HIGH"
        if score >= config.PRIORITY_MEDIUM_THRESHOLD:
            return "MEDIUM"
        return "LOW"

    def score_bills(self, bills: list[dict]) -> list[dict]:
        """
        Add derived fields and a bill_score to each bill dict.

        Mutates and returns the same list with added keys:
          days_until_due, days_past_due, is_overdue, payment_method_risk,
          approval_blocked, urgency_score, exposure_score_raw, bill_score,
          priority_band
        """
        today = date.today()

        # --- First pass: compute raw urgency and exposure values ---
        raw_exposure: list[float] = []

        for bill in bills:
            # --- Normalize real Ramp bill structure ---
            # Vendor (may be nested or flat)
            vendor = bill.get("vendor") or {}
            if isinstance(vendor, dict):
                bill["vendor_name"] = vendor.get("name") or bill.get("vendor_name", "Unknown Vendor")
                bill["vendor_id"] = vendor.get("id") or bill.get("vendor_id", "UNKNOWN")
            # Amount: Ramp returns minor units (cents) with a conversion rate
            payment_obj = bill.get("payment") or {}
            amount_obj = payment_obj.get("amount") or {}
            raw_amount = float(
                bill.get("amount_due")
                or bill.get("total_amount")
                or amount_obj.get("amount")
                or 0
            )
            conversion = float(amount_obj.get("minor_unit_conversion_rate") or 1)
            # If amount looks like cents (> 10000 and conversion is 100), convert
            if conversion == 100 and raw_amount > 0 and "amount_due" not in bill and "total_amount" not in bill:
                raw_amount = raw_amount / 100
            unpaid = raw_amount

            # Due date: check multiple possible fields
            due = (
                _parse_date(bill.get("due_date"))
                or _parse_date(bill.get("payment_due_date"))
                or _parse_date(payment_obj.get("effective_date"))
                or _parse_date(bill.get("issued_at"))
            )

            # Days until due
            if due:
                delta = (due - today).days
                bill["days_until_due"] = delta
                bill["days_past_due"] = max(0, -delta)
                bill["is_overdue"] = delta < 0
            else:
                bill["days_until_due"] = 999
                bill["days_past_due"] = 0
                bill["is_overdue"] = False

            # Payment method
            payment_method = (
                bill.get("payment_method")
                or payment_obj.get("payment_method")
                or "UNKNOWN"
            )
            bill["payment_method_normalized"] = payment_method.upper()
            lead_days = _lead_time_for_method(payment_method)

            # Payment method risk: due within lead time window
            bill["payment_method_risk"] = (
                0 <= bill["days_until_due"] <= lead_days
            )

            # Approval blocked
            approval_status = (
                bill.get("approval_status")
                or (payment_obj.get("details") or {}).get("approval_status")
                or bill.get("status")
                or ""
            ).upper() if isinstance(
                bill.get("approval_status") or bill.get("status") or "", str
            ) else ""
            bill["approval_blocked"] = approval_status in ("PENDING", "PENDING_APPROVAL", "", "DRAFT")
            bill["approval_status"] = approval_status or "UNKNOWN"

            # Base urgency (adjusted for lead time)
            adjusted_days = bill["days_until_due"] - lead_days
            bill["urgency_score"] = _urgency_from_days(adjusted_days)

            # Boost urgency for approval blockers on near-due bills
            if bill["approval_blocked"] and bill["days_until_due"] <= 5:
                bill["urgency_score"] = min(100.0, bill["urgency_score"] + 10.0)

            raw_exposure.append(unpaid)
            bill["unpaid_amount"] = unpaid

        # --- Normalize exposure across all bills ---
        normalized_exposure = _normalize(raw_exposure)
        for bill, exp_score in zip(bills, normalized_exposure):
            bill["exposure_score_raw"] = exp_score

        # --- Compute combined bill score (urgency + exposure blend) ---
        for bill in bills:
            bill["bill_score"] = round(
                0.60 * bill["urgency_score"] + 0.40 * bill["exposure_score_raw"], 2
            )
            bill["priority_band"] = self.classify_priority(bill["bill_score"])

        logger.info(f"Scored {len(bills)} bills.")
        return bills

    def score_vendors(self, scored_bills: list[dict]) -> list[dict]:
        """
        Roll up scored bills into vendor-level priority records.

        Returns a list of vendor dicts sorted by vendor_score descending.
        """
        vendors: dict[str, dict] = {}

        for bill in scored_bills:
            vendor_id = bill.get("vendor_id") or bill.get("vendor", {}).get("id") or "UNKNOWN"
            vendor_name = (
                bill.get("vendor_name")
                or bill.get("vendor", {}).get("name")
                or "Unknown Vendor"
            )

            if vendor_id not in vendors:
                vendors[vendor_id] = {
                    "vendor_id": vendor_id,
                    "vendor_name": vendor_name,
                    "bills": [],
                    "total_unpaid": 0.0,
                    "approval_blocked": False,
                }

            v = vendors[vendor_id]
            v["bills"].append(bill)
            v["total_unpaid"] += bill["unpaid_amount"]
            if bill["approval_blocked"]:
                v["approval_blocked"] = True

        vendor_list = list(vendors.values())

        # --- Normalize total unpaid across vendors for exposure score ---
        unpaid_vals = [v["total_unpaid"] for v in vendor_list]
        norm_unpaid = _normalize(unpaid_vals)

        for vendor, exp_score in zip(vendor_list, norm_unpaid):
            bills = vendor["bills"]
            total_unpaid = vendor["total_unpaid"]

            # Exposure score
            vendor["exposure_score"] = round(exp_score, 2)

            # Urgency score: amount-weighted average bill urgency
            if total_unpaid > 0:
                weighted_urgency = sum(
                    b["urgency_score"] * b["unpaid_amount"] for b in bills
                ) / total_unpaid
            else:
                weighted_urgency = sum(b["urgency_score"] for b in bills) / len(bills)
            vendor["urgency_score"] = round(weighted_urgency, 2)

            # Concentration score: largest overdue bill / total unpaid
            overdue_bills = [b for b in bills if b["is_overdue"]]
            largest_overdue = max((b["unpaid_amount"] for b in overdue_bills), default=0.0)
            vendor["concentration_score"] = round(
                (largest_overdue / total_unpaid * 100) if total_unpaid > 0 else 0.0, 2
            )

            # Final weighted vendor score
            vendor["vendor_score"] = round(
                config.WEIGHT_EXPOSURE * vendor["exposure_score"]
                + config.WEIGHT_URGENCY * vendor["urgency_score"]
                + config.WEIGHT_CONCENTRATION * vendor["concentration_score"],
                2,
            )
            vendor["priority_band"] = self.classify_priority(vendor["vendor_score"])
            vendor["open_bill_count"] = len(bills)
            vendor["oldest_due_date"] = min(
                (b.get("due_date", "9999-12-31") for b in bills), default="N/A"
            )
            vendor["bill_ids"] = ", ".join(
                str(b.get("id") or b.get("bill_id", "")) for b in bills
            )

        vendor_list.sort(key=lambda v: v["vendor_score"], reverse=True)
        logger.info(f"Scored {len(vendor_list)} vendors.")
        return vendor_list
