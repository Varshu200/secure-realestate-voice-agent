import io
import json
import urllib.error

import pytest

from app.knowlarity import KnowlarityClient, KnowlarityError


def client():
    return KnowlarityClient(
        api_key="test-access-key",
        sr_api_key="test-sr-key",
        knowlarity_number="+911234567890",
        agent_number="+919876543210",
    )


def test_call_requires_customer_consent():
    with pytest.raises(KnowlarityError, match="customer consent"):
        client().make_call("+919999999999", confirm=True)


def test_call_requires_explicit_confirmation():
    with pytest.raises(KnowlarityError, match="confirm=True"):
        client().make_call("+919999999999", customer_consented=True)


def test_make_call_sends_documented_payload(monkeypatch):
    seen = {}

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"success":{"status":"success","message":"Call successfully placed"}}'

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["headers"] = request.headers
        seen["payload"] = json.loads(request.data.decode("utf-8"))
        seen["timeout"] = timeout
        return Response()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = client().make_call(
        "+919999999999", customer_consented=True, confirm=True
    )

    assert result["success"]["status"] == "success"
    assert seen["url"] == (
        "https://kpi.knowlarity.com/Basic/v1/account/call/makecall"
    )
    assert seen["payload"] == {
        "k_number": "+911234567890",
        "agent_number": "+919876543210",
        "customer_number": "+919999999999",
    }
    assert seen["headers"]["X-api-key"] == "test-access-key"
    assert seen["headers"]["Authorization"] == "test-sr-key"


def test_invalid_phone_is_rejected_before_network():
    with pytest.raises(KnowlarityError, match="E.164"):
        client().make_call(
            "9999999999", customer_consented=True, confirm=True
        )


def test_api_http_error_is_reported(monkeypatch):
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url, 403, "Forbidden", {}, io.BytesIO(b'{"message":"Forbidden"}')
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    with pytest.raises(KnowlarityError, match="HTTP 403"):
        client().make_call(
            "+919999999999", customer_consented=True, confirm=True
        )
