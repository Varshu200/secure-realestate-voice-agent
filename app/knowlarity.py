"""Knowlarity PSTN click-to-call adapter.

This module only initiates the documented agent-to-customer bridge call.
It does NOT provide a live AI audio stream. Do not use it as the voice-bot
transport until Knowlarity confirms and enables its Voice Streaming product.
"""
import json
import os
import re
import urllib.error
import urllib.request


class KnowlarityError(Exception):
    """Raised when Knowlarity configuration or an API request fails."""


class KnowlarityClient:
    def __init__(
        self,
        api_key,
        sr_api_key,
        knowlarity_number,
        agent_number,
        channel="Basic",
        timeout=20,
    ):
        self.api_key = api_key
        self.sr_api_key = sr_api_key
        self.knowlarity_number = knowlarity_number
        self.agent_number = agent_number
        self.channel = channel
        self.timeout = timeout

    @classmethod
    def from_env(cls):
        required = {
            "KNOWLARITY_API_KEY": os.environ.get("KNOWLARITY_API_KEY"),
            "KNOWLARITY_SR_API_KEY": os.environ.get("KNOWLARITY_SR_API_KEY"),
            "KNOWLARITY_NUMBER": os.environ.get("KNOWLARITY_NUMBER"),
            "KNOWLARITY_AGENT_NUMBER": os.environ.get("KNOWLARITY_AGENT_NUMBER"),
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise KnowlarityError(
                "Missing environment variables: " + ", ".join(missing)
            )
        return cls(
            api_key=required["KNOWLARITY_API_KEY"],
            sr_api_key=required["KNOWLARITY_SR_API_KEY"],
            knowlarity_number=required["KNOWLARITY_NUMBER"],
            agent_number=required["KNOWLARITY_AGENT_NUMBER"],
            channel=os.environ.get("KNOWLARITY_CHANNEL", "Basic"),
        )

    @staticmethod
    def _validate_phone(number, field_name):
        if not isinstance(number, str) or not re.fullmatch(r"\+[1-9]\d{7,14}", number):
            raise KnowlarityError(
                f"{field_name} must be an E.164 phone number, e.g. +919876543210"
            )

    def make_call(self, customer_number, *, customer_consented=False, confirm=False):
        """Place a real call only after explicit consent and caller confirmation."""
        if not customer_consented:
            raise KnowlarityError(
                "Call blocked: customer consent must be confirmed before dialing."
            )
        if not confirm:
            raise KnowlarityError(
                "Call blocked: pass confirm=True only when you intend to place a real call."
            )

        self._validate_phone(self.knowlarity_number, "KNOWLARITY_NUMBER")
        self._validate_phone(self.agent_number, "KNOWLARITY_AGENT_NUMBER")
        self._validate_phone(customer_number, "customer_number")

        if self.channel not in {"Basic", "Advance", "Premium", "Enterprise"}:
            raise KnowlarityError("Unsupported Knowlarity channel.")

        url = (
            "https://kpi.knowlarity.com/"
            + self.channel
            + "/v1/account/call/makecall"
        )
        payload = {
            "k_number": self.knowlarity_number,
            "agent_number": self.agent_number,
            "customer_number": customer_number,
        }
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "x-api-key": self.api_key,
                "Authorization": self.sr_api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8", "replace")
                status = response.status
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            raise KnowlarityError(
                f"Knowlarity returned HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise KnowlarityError(f"Could not reach Knowlarity: {exc.reason}") from exc

        try:
            result = json.loads(raw) if raw else {}
        except json.JSONDecodeError as exc:
            raise KnowlarityError("Knowlarity returned an invalid JSON response.") from exc

        if status < 200 or status >= 300 or result.get("error"):
            raise KnowlarityError("Knowlarity call request failed: " + str(result)[:500])

        return result
