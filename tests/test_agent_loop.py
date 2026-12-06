import json
import pytest
from app.db import connect, init_db
from app.tools import Session
from app.agent import Agent, SAFE_REPLY, OPENAI_TOOLS


class FakeClient:
    def __init__(self, msgs):
        self.msgs = list(msgs)
        self.seen = []

    def chat(self, messages, tools=None):
        self.seen.append(len(messages))
        return self.msgs.pop(0)


def call(name, args, i="c1"):
    return {"id": i, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


@pytest.fixture
def env(tmp_path):
    con = connect(tmp_path / "t.db")
    init_db(con)
    return con, Session(lead_id=1, call_id=1)


def test_tool_loop_runs_and_logs(env):
    con, s = env
    client = FakeClient([
        {"role": "assistant", "content": None, "tool_calls": [call("search_properties", {"area": "Vikarabad"})]},
        {"role": "assistant", "content": "Pristine City is available in Vikarabad."}])
    a = Agent(con, s, "Demo", client=client)
    assert "Pristine City" in a.say("Show me Vikarabad plots")
    assert any(m.get("role") == "tool" for m in a.messages)
    assert con.execute("SELECT COUNT(*) FROM audit_log WHERE tool='search_properties'").fetchone()[0] == 1


def test_guard_replaces_return_claims(env):
    con, s = env
    a = Agent(con, s, "Demo", client=FakeClient([{"role": "assistant", "content": "You will get high returns here."}]))
    assert a.say("Is it a good investment?") == SAFE_REPLY
    assert "returns" not in json.dumps(a.messages[-1])


def test_bad_tool_arguments_do_not_crash(env):
    con, s = env
    bad = {"id": "c9", "type": "function", "function": {"name": "book_visit", "arguments": "not json"}}
    a = Agent(con, s, "Demo", client=FakeClient([
        {"role": "assistant", "tool_calls": [bad]}, {"role": "assistant", "content": "Sorry, let me retry."}]))
    assert a.say("book it")


def test_tool_schemas_convert():
    names = {t["function"]["name"] for t in OPENAI_TOOLS}
    assert {"book_visit", "transfer_to_human", "end_call"} <= names
    th = next(t for t in OPENAI_TOOLS if t["function"]["name"] == "transfer_to_human")
    assert "parameters" not in th["function"]


class NoModel:
    def chat(self, messages, tools=None):
        raise AssertionError("model must not be called for an explicit opt-out")


@pytest.mark.parametrize("line", ["stop calling me", "Please don't call me again", "remove my number",
                                  "never call me", "Don\u2019t call me again"])
def test_explicit_opt_out_is_enforced_by_code(env, line):
    con, s = env
    a = Agent(con, s, "Demo", client=NoModel())
    assert "won't be contacted" in a.say(line)
    assert s.ended and s.opt_out
    assert con.execute("SELECT do_not_call FROM leads WHERE id=1").fetchone()[0] == 1


def test_callback_request_is_not_opt_out(env):
    con, s = env
    a = Agent(con, s, "Demo", client=FakeClient([{"role": "assistant", "content": "Sure, next week works."}]))
    a.say("Don't call me tomorrow, call next week")
    assert not s.ended
