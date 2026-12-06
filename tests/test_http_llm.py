import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
from app.llm_http import HttpLLM, LLMError

SEEN = {}


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.update(path=self.path, auth=self.headers.get("Authorization"), body=body)
        code = 429 if body["model"] == "limited" else 200
        out = {"error": "slow down"} if code == 429 else {"choices": [{"message": {"role": "assistant", "content": "OK"}}]}
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(out).encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/v1/"
    srv.shutdown()


def test_request_shape_and_parse(server):
    msg = HttpLLM("k123", server, "m1").chat([{"role": "user", "content": "hi"}], [{"type": "function"}])
    assert msg["content"] == "OK"
    assert SEEN["path"] == "/v1/chat/completions"
    assert SEEN["auth"] == "Bearer k123"
    assert SEEN["body"]["model"] == "m1" and SEEN["body"]["tools"]


def test_http_error_becomes_llmerror(server):
    with pytest.raises(LLMError) as e:
        HttpLLM("k", server, "limited").chat([{"role": "user", "content": "hi"}])
    assert e.value.status == 429
