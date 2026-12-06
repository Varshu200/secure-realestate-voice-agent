"""Connectivity check: python -m app.ping"""
from .llm_http import make_client, LLMError

client = make_client()
try:
    msg = client.chat([{"role": "user", "content": "Reply with the single word OK."}])
    print("Model replied:", msg.get("content"))
except LLMError as e:
    print("Request failed:", e)
