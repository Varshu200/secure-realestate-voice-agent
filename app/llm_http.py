"""Tiny OpenAI-compatible chat client using only the Python standard library.
No pydantic / openai package needed, so it works where compiled packages are blocked."""
import json
import os
import urllib.error
import urllib.request

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


class LLMError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body}")
        self.status, self.body = status, body


class HttpLLM:
    def __init__(self, api_key, base_url, model, timeout=60):
        self.api_key, self.base_url, self.model, self.timeout = api_key, base_url.rstrip("/"), model, timeout

    def chat(self, messages, tools=None):
        payload = {"model": self.model, "messages": messages}
        if tools:
            payload["tools"] = tools
        req = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.api_key},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise LLMError(e.code, e.read().decode("utf-8", "replace")[:600])
        except urllib.error.URLError as e:
            raise LLMError(0, f"network error: {e.reason}")
        return data["choices"][0]["message"]


def make_client():
    key = os.environ.get("LLM_API_KEY")
    model = os.environ.get("LLM_MODEL")
    if not key:
        raise SystemExit("Set LLM_API_KEY first (see README).")
    if not model:
        raise SystemExit("Set LLM_MODEL first (see README).")
    return HttpLLM(key, os.environ.get("LLM_BASE_URL", DEFAULT_BASE_URL), model)
