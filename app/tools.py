import json
import re
import datetime as dt
from dataclasses import dataclass
from difflib import SequenceMatcher

TS = "%Y-%m-%d %H:%M"


@dataclass
class Session:
    """Server-side call state. lead_id comes from here, never from the model."""
    lead_id: int
    call_id: int = 0
    ended: bool = False
    opt_out: bool = False
    transfer: bool = False


def _now():
    return dt.datetime.now().strftime(TS)


def _norm(s):
    return re.sub(r"[^a-z]", "", (s or "").lower())


def _price_text(r):
    lo, hi, kind = r["price_low"], r["price_high"], r["price_kind"]
    if kind == "single":
        return f"Rs {lo:,} per sq yd"
    if kind == "range":
        return f"Rs {lo:,} to Rs {hi:,} per sq yd (varies by phase)"
    return f"between Rs {lo:,} and Rs {hi:,} per sq yd (sources differ, team to confirm)"


def _area_match(query, row):
    q = _norm(query)
    if not q:
        return True
    cands = [_norm(a) for a in row["area"].split("/")] + [_norm(row["project"])]
    return any(q in c or SequenceMatcher(None, q, c).ratio() >= 0.75 for c in cands)


# ---------- read-only tools ----------

def search_properties(con, area=None, max_price_per_sqyd=None):
    rows = con.execute("SELECT * FROM properties ORDER BY price_low").fetchall()
    out = []
    for r in rows:
        if area and not _area_match(area, r):
            continue
        if max_price_per_sqyd is not None and r["price_low"] > float(max_price_per_sqyd):
            continue
        out.append({"property_id": r["id"], "project": r["project"], "phase": r["phase"],
                    "area": r["area"], "price": _price_text(r)})
    return out[:4]


def get_property_details(con, property_id):
    r = con.execute("SELECT * FROM properties WHERE id=?", (int(property_id),)).fetchone()
    if not r:
        return {"error": "unknown property_id"}
    approvals = json.loads(r["approvals_documented"])
    return {
        "property_id": r["id"], "project": r["project"], "phase": r["phase"], "area": r["area"],
        "price": _price_text(r), "acres_claimed": r["acres_claimed"],
        "plots_claimed": r["plots_claimed"] or None,
        "orr_exit": r["orr_exit"], "landmarks": json.loads(r["landmarks"]),
        "amenities_claimed": json.loads(r["amenities"]),
        "approvals_documented": approvals or "none documented for this project",
        "notes": r["notes"] or None,
        "caveats": ["All figures come from promotional flyers and are unverified.",
                    "No distances are documented; do not state any.",
                    "Do not claim approvals beyond approvals_documented."],
    }


def calc_plot_price(con, property_id, plot_size_sqyd):
    size = float(plot_size_sqyd)
    if not 50 <= size <= 5000:
        return {"error": "plot size must be between 50 and 5000 sq yd"}
    r = con.execute("SELECT * FROM properties WHERE id=?", (int(property_id),)).fetchone()
    if not r:
        return {"error": "unknown property_id"}
    lo, hi = size * r["price_low"] / 1e5, size * r["price_high"] / 1e5
    return {"plot_size_sqyd": size, "total_lakhs_low": round(lo, 2), "total_lakhs_high": round(hi, 2),
            "note": "Indicative base cost only. Registration and other charges not included. Team confirms final price."}


def get_visit_slots(con, property_id):
    rows = con.execute(
        "SELECT slot_time FROM visit_slots WHERE property_id=? AND booked_by IS NULL "
        "AND slot_time>? ORDER BY slot_time LIMIT 4", (int(property_id), _now())).fetchall()
    return {"available_slots": [r["slot_time"] for r in rows]}


# ---------- tools that act on the session's lead ----------

def book_visit(con, session, property_id, slot_time):
    try:
        dt.datetime.strptime(slot_time, TS)
    except ValueError:
        return {"ok": False, "reason": "slot_time must look like 'YYYY-MM-DD HH:MM'"}
    lead = con.execute("SELECT do_not_call FROM leads WHERE id=?", (session.lead_id,)).fetchone()
    if not lead or lead["do_not_call"]:
        return {"ok": False, "reason": "lead not eligible"}
    cur = con.execute(
        "UPDATE visit_slots SET booked_by=? WHERE property_id=? AND slot_time=? "
        "AND booked_by IS NULL AND slot_time>?",
        (session.lead_id, int(property_id), slot_time, _now()))
    con.commit()
    if cur.rowcount == 0:
        return {"ok": False, "reason": "slot_taken_or_invalid"}
    con.execute("UPDATE leads SET status='visit_booked' WHERE id=?", (session.lead_id,))
    con.commit()
    proj = con.execute("SELECT project, phase, area FROM properties WHERE id=?", (int(property_id),)).fetchone()
    return {"ok": True, "project": proj["project"], "phase": proj["phase"],
            "area": proj["area"], "slot_time": slot_time}


_REQ_COLS = {"budget_lakhs_max": float, "preferred_area": str, "plot_size_sqyd": int, "timeline": str}


def save_requirements(con, session, **fields):
    updates = {}
    for k, v in fields.items():
        if k not in _REQ_COLS:
            return {"ok": False, "reason": f"unknown field {k}"}
        updates[k] = _REQ_COLS[k](v)
    if not updates:
        return {"ok": False, "reason": "nothing to save"}
    sets = ", ".join(f"{k}=?" for k in updates)  # column names are whitelisted above
    con.execute(f"UPDATE leads SET {sets} WHERE id=?", (*updates.values(), session.lead_id))
    con.commit()
    return {"ok": True, "saved": list(updates)}


def schedule_followup(con, session, when, reason=""):
    try:
        t = dt.datetime.strptime(when, TS)
    except ValueError:
        return {"ok": False, "reason": "when must look like 'YYYY-MM-DD HH:MM'"}
    if t <= dt.datetime.now():
        return {"ok": False, "reason": "time must be in the future"}
    con.execute("UPDATE leads SET next_followup_at=?, notes=? WHERE id=?",
                (when, str(reason)[:200], session.lead_id))
    con.commit()
    return {"ok": True, "followup_at": when}


def transfer_to_human(con, session):
    session.transfer = True
    con.execute("UPDATE leads SET status='needs_human' WHERE id=?", (session.lead_id,))
    con.commit()
    return {"ok": True}


def end_call(con, session, opt_out=False):
    session.ended = True
    if opt_out:
        session.opt_out = True
        con.execute("UPDATE leads SET do_not_call=1, status='do_not_call', next_followup_at=NULL WHERE id=?",
                    (session.lead_id,))
        con.commit()
    return {"ok": True}


STATELESS = {"search_properties": search_properties, "get_property_details": get_property_details,
             "calc_plot_price": calc_plot_price, "get_visit_slots": get_visit_slots}
STATEFUL = {"book_visit": book_visit, "save_requirements": save_requirements,
            "schedule_followup": schedule_followup, "transfer_to_human": transfer_to_human,
            "end_call": end_call}


def dispatch(con, session, name, args):
    """Run a model-requested tool. Unknown tools and unexpected args (e.g. lead_id) are rejected."""
    args = args if isinstance(args, dict) else {}
    try:
        if name in STATELESS:
            result = STATELESS[name](con, **args)
        elif name in STATEFUL:
            result = STATEFUL[name](con, session, **args)
        else:
            result = {"error": "unknown tool"}
    except Exception as e:  # bad types, unexpected kwargs, etc.
        result = {"error": f"{type(e).__name__}: {e}"}
    out = json.dumps(result, ensure_ascii=False)
    con.execute("INSERT INTO audit_log(call_id,ts,tool,args,result) VALUES(?,?,?,?,?)",
                (session.call_id, _now(), name, json.dumps(args)[:1000], out[:2000]))
    con.commit()
    return out


def _s(desc, props, req=()):
    return {"type": "object", "properties": props, "required": list(req)}


TOOL_SCHEMAS = [
    {"name": "search_properties", "description": "Find JB Infra projects by area and/or max price per sq yd.",
     "input_schema": _s("", {"area": {"type": "string"}, "max_price_per_sqyd": {"type": "number"}})},
    {"name": "get_property_details", "description": "Full documented details and caveats for one project.",
     "input_schema": _s("", {"property_id": {"type": "integer"}}, ["property_id"])},
    {"name": "calc_plot_price", "description": "Indicative total cost in lakhs for a plot size in sq yd.",
     "input_schema": _s("", {"property_id": {"type": "integer"}, "plot_size_sqyd": {"type": "number"}},
                        ["property_id", "plot_size_sqyd"])},
    {"name": "get_visit_slots", "description": "Available site-visit times for a project.",
     "input_schema": _s("", {"property_id": {"type": "integer"}}, ["property_id"])},
    {"name": "book_visit", "description": "Book a site visit slot for the person on this call. Only claim success if ok is true.",
     "input_schema": _s("", {"property_id": {"type": "integer"},
                             "slot_time": {"type": "string", "description": "YYYY-MM-DD HH:MM"}},
                        ["property_id", "slot_time"])},
    {"name": "save_requirements", "description": "Save what the person says they want.",
     "input_schema": _s("", {"budget_lakhs_max": {"type": "number"}, "preferred_area": {"type": "string"},
                             "plot_size_sqyd": {"type": "integer"}, "timeline": {"type": "string"}})},
    {"name": "schedule_followup", "description": "Schedule a callback.",
     "input_schema": _s("", {"when": {"type": "string", "description": "YYYY-MM-DD HH:MM"},
                             "reason": {"type": "string"}}, ["when"])},
    {"name": "transfer_to_human", "description": "Hand the call to a human colleague.",
     "input_schema": _s("", {})},
    {"name": "end_call", "description": "End the call. Set opt_out true if the person asked not to be contacted.",
     "input_schema": _s("", {"opt_out": {"type": "boolean"}})},
]
