"""
Ramp API client — handles OAuth2 authentication and bill data retrieval.
"""

import logging
from typing import Optional

import base64

import requests

import config

logger = logging.getLogger(__name__)


class RampAuthError(Exception):
    """Raised when Ramp API authentication fails."""


class RampAPIError(Exception):
    """Raised when a Ramp API call returns an error response."""


class RampClient:
    """Client for the Ramp Bill Pay API."""

    def __init__(self) -> None:
        self._access_token: Optional[str] = None
        self._session = requests.Session()
        self._session.headers.update({"Content-Type": "application/json"})

    # ------------------------------------------------------------------
    # Auth
    # ------------------------------------------------------------------

    def get_access_token(self) -> str:
        """Fetch a new OAuth2 access token using client credentials."""
        if not config.RAMP_CLIENT_ID or not config.RAMP_CLIENT_SECRET:
            raise RampAuthError(
                "RAMP_CLIENT_ID and RAMP_CLIENT_SECRET must be set in .env"
            )

        # Ramp requires Basic auth + form-encoded body (RFC 6749)
        credentials = base64.b64encode(
            f"{config.RAMP_CLIENT_ID}:{config.RAMP_CLIENT_SECRET}".encode()
        ).decode()

        headers = {
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        payload = {"grant_type": "client_credentials", "scope": "bills:read vendors:read"}

        resp = requests.post(
            config.RAMP_TOKEN_URL, data=payload, headers=headers, timeout=30
        )

        if resp.status_code != 200:
            raise RampAuthError(
                f"Token request failed [{resp.status_code}]: {resp.text}"
            )

        data = resp.json()
        token = data.get("access_token")
        if not token:
            raise RampAuthError(f"No access_token in response: {data}")

        self._access_token = token
        self._session.headers.update({"Authorization": f"Bearer {token}"})
        logger.info("Ramp access token obtained.")
        return token

    def _ensure_auth(self) -> None:
        if not self._access_token:
            self.get_access_token()

    # ------------------------------------------------------------------
    # Bills
    # ------------------------------------------------------------------

    def get_open_bills(self, max_pages: int = 10) -> list[dict]:
        """
        Retrieve open (unpaid) bills from Ramp.

        Fetches up to max_pages pages and filters client-side to exclude
        PAID and CANCELLED bills. Returns a flat list of bill objects.
        """
        self._ensure_auth()

        CLOSED_STATUSES = {"PAID", "CANCELLED", "ARCHIVED", "VOIDED"}

        all_bills: list[dict] = []
        url = f"{config.RAMP_BASE_URL}/bills"
        params: dict = {"page_size": 100}
        page_count = 0

        while url and page_count < max_pages:
            resp = self._session.get(url, params=params, timeout=30)

            if resp.status_code == 401:
                logger.warning("Token expired — refreshing.")
                self.get_access_token()
                resp = self._session.get(url, params=params, timeout=30)

            if resp.status_code != 200:
                raise RampAPIError(
                    f"GET /bills failed [{resp.status_code}]: {resp.text}"
                )

            body = resp.json()
            page_bills = body.get("data", [])
            page_count += 1

            # Client-side filter: keep only unpaid bills
            open_bills = [
                b for b in page_bills
                if (b.get("status") or "").upper() not in CLOSED_STATUSES
                and not b.get("paid_at")
            ]
            all_bills.extend(open_bills)
            logger.info(
                f"Page {page_count}: {len(page_bills)} fetched, "
                f"{len(open_bills)} open (running total: {len(all_bills)})"
            )

            # Stop early if entire page is closed bills (history boundary)
            if open_bills and len(open_bills) == 0 and len(page_bills) > 0:
                logger.info("Full page of closed bills — stopping early.")
                break

            next_page = body.get("page", {}).get("next")
            if next_page:
                # Use fresh params to avoid URL growing too long
                url = f"{config.RAMP_BASE_URL}/bills"
                params = {"page_size": 100, "next": next_page}
            else:
                url = None
                params = {}

        logger.info(f"Total open bills found: {len(all_bills)} (scanned {page_count} pages)")
        return all_bills

    def get_bill_payments(self, bill_id: str) -> list[dict]:
        """Retrieve payment details for a specific bill."""
        self._ensure_auth()

        url = f"{config.RAMP_BASE_URL}/bills/{bill_id}/payments"
        resp = self._session.get(url, timeout=30)

        if resp.status_code == 404:
            return []
        if resp.status_code != 200:
            logger.warning(
                f"GET /bills/{bill_id}/payments failed [{resp.status_code}]"
            )
            return []

        return resp.json().get("data", [])
