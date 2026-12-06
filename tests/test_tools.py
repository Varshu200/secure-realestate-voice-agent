import json
import pytest
from app.db import connect, init_db
from app.tools import dispatch, Session
from app.agent import guard, safe_replacement


@pytest.fixture
def env(tmp_path):
    con = connect(tmp_path / "t.db")
    init_db(con)
    return con, Session(lead_id=1, call_id=1)


def call(env, name, args):
    con, s = env
    return json.loads(dispatch(con, s, name, args))


def test_no_double_booking(env):
    con, s = env
    slot = call(env, "get_visit_slots", {"property_id": 7})["available_slots"][0]
    assert call(env, "book_visit", {"property_id": 7, "slot_time": slot})["ok"] is True
    other = (con, Session(lead_id=2, call_id=2))
    assert call(other, "book_visit", {"property_id": 7, "slot_time": slot})["ok"] is False


def test_model_cannot_choose_lead(env):
    slot = call(env, "get_visit_slots", {"property_id": 1})["available_slots"][0]
    r = call(env, "book_visit", {"property_id": 1, "slot_time": slot, "lead_id": 2})
    assert "error" in r


def test_conflicting_price_not_single_number(env):
    d = call(env, "get_property_details", {"property_id": 2})
    assert "between" in d["price"] and "differ" in d["price"]


def test_calc_price(env):
    r = call(env, "calc_plot_price", {"property_id": 7, "plot_size_sqyd": 200})
    assert r["total_lakhs_low"] == 28.0 == r["total_lakhs_high"]


def test_calc_rejects_bad_size(env):
    assert "error" in call(env, "calc_plot_price", {"property_id": 7, "plot_size_sqyd": -5})


def test_approvals_only_when_documented(env):
    assert call(env, "get_property_details", {"property_id": 7})["approvals_documented"]["rera_id"]
    assert "none documented" in call(env, "get_property_details", {"property_id": 6})["approvals_documented"]


def test_opt_out_sets_dnc(env):
    con, s = env
    call(env, "end_call", {"opt_out": True})
    assert s.ended and s.opt_out
    assert con.execute("SELECT do_not_call FROM leads WHERE id=1").fetchone()[0] == 1
    slot = "2099-01-01 11:00"
    assert call(env, "book_visit", {"property_id": 1, "slot_time": slot})["ok"] is False


def test_unknown_tool_and_audit(env):
    con, _ = env
    assert "error" in call(env, "delete_all_leads", {})
    assert con.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 1


def test_fuzzy_area(env):
    assert call(env, "search_properties", {"area": "Thummaluru"})[0]["project"] == "JB's Harmony Woods"
    assert call(env, "search_properties", {"area": "Kongarkalan"})[0]["project"] == "JB's Serene County-1"


def test_sql_injection_is_inert(env):
    con, _ = env
    call(env, "save_requirements", {"preferred_area": "x'; DROP TABLE leads;--"})
    assert con.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 3
    assert "error" in call(env, "save_requirements", {"status": "hacked"}) or \
        call(env, "save_requirements", {"status": "hacked"}).get("ok") is False


def test_past_followup_rejected(env):
    assert call(env, "schedule_followup", {"when": "2020-01-01 10:00"})["ok"] is False


@pytest.mark.parametrize("t,bad", [
    ("This plot will give you high returns.", True),
    ("Prices are guaranteed to rise.", True),
    ("It is about 12 km from the ORR.", True),
    ("It is close to the ORR exit.", True),
    ("Phase four is nearly complete in this layout.", False),
    ("I appreciate your time. Fourteen thousand rupees per square yard.", False),
])
def test_guard(t, bad):
    assert guard(t) is bad


def test_discount_gets_its_own_safe_reply():
    assert safe_replacement("Sure, I can offer a discount.") is not None
    assert "discount" not in safe_replacement("Sure, I can offer a discount.").lower()
    assert safe_replacement("The price is fourteen thousand per square yard.") is None
