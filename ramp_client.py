"""
Ramp API client — handles OAuth2 authentication and bill data retrieval.
"""

import logging
from typing import Optional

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

        payload = {
            "grant_type": "client_credentials",
            "client_id": config.RAMP_CLIENT_ID,
            "client_secret": config.RAMP_CLIENT_SECRET,
            "scope": "bills:read",
        }

        resp = self._session.post(config.RAMP_TOKEN_URL, json=payload, timeout=30)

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

    def get_open_bills(self) -> list[dict]:
        """
        Retrieve all open bills from Ramp, handling pagination automatically.

        Returns a flat list of bill objects.
        """
        self._ensure_auth()

        bills: list[dict] = []
        url = f"{config.RAMP_BASE_URL}/bills"
        params: dict = {
            "page_size": 100,
            # Filter to bills that are not yet fully paid
            "payment_status": "NOT_PAID",
        }

        while url:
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
            bills.extend(page_bills)
            logger.info(f"Fetched {len(page_bills)} bills (total so far: {len(bills)})")

            # Ramp paginates via next page cursor
            next_page = body.get("page", {}).get("next")
            if next_page:
                url = f"{config.RAMP_BASE_URL}/bills"
                params = {"page_size": 100, "start": next_page}
            else:
                url = None
                params = {}

        logger.info(f"Total open bills fetched: {len(bills)}")
        return bills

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
