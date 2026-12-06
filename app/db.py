import json
import sqlite3
import datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "app.db"
SEED_PATH = ROOT / "data" / "jb_projects_seed.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS properties(
  id INTEGER PRIMARY KEY, project TEXT, phase TEXT, area TEXT,
  acres_claimed INT, plots_claimed TEXT,
  price_low INT, price_high INT, price_kind TEXT,
  orr_exit TEXT, landmarks TEXT, approvals_documented TEXT,
  amenities TEXT, notes TEXT, confidence TEXT);
CREATE TABLE IF NOT EXISTS leads(
  id INTEGER PRIMARY KEY, name TEXT, phone TEXT UNIQUE,
  consent INT DEFAULT 0, do_not_call INT DEFAULT 0, status TEXT DEFAULT 'new',
  budget_lakhs_max REAL, preferred_area TEXT, plot_size_sqyd INT,
  timeline TEXT, attempts INT DEFAULT 0, next_followup_at TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS visit_slots(
  id INTEGER PRIMARY KEY, property_id INT, slot_time TEXT, booked_by INT,
  UNIQUE(property_id, slot_time));
CREATE TABLE IF NOT EXISTS calls(
  id INTEGER PRIMARY KEY, lead_id INT, started_at TEXT,
  transcript TEXT, outcome TEXT);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY, call_id INT, ts TEXT, tool TEXT, args TEXT, result TEXT);
"""

# Obviously fake demo leads. Never load real people's numbers here.
DEMO_LEADS = [
    ("Demo Lead A", "9000000001", 1, 0),
    ("Demo Lead B", "9000000002", 1, 0),
    ("Demo Lead C (opted out)", "9000000003", 1, 1),
]


def connect(path=DB_PATH):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    return con


def _price(p):
    if p.get("price_per_sqyd"):
        v = p["price_per_sqyd"]
        return v, v, "single"
    if p.get("price_per_sqyd_conflict"):
        c = p["price_per_sqyd_conflict"]
        return min(c), max(c), "conflict"
    lo, hi = p["price_range_per_sqyd"]
    return lo, hi, "range"


def init_db(con, seed_path=SEED_PATH, days=7):
    con.executescript(SCHEMA)
    seed = json.loads(Path(seed_path).read_text())
    common = seed.get("common_amenities_claimed", [])
    for p in seed["properties"]:
        lo, hi, kind = _price(p)
        approvals = {k: p[k] for k in ("rera_id", "dtcp_lp_no") if p.get(k)}
        amenities = p.get("amenities_claimed", []) + common
        con.execute(
            "INSERT OR REPLACE INTO properties VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (p["id"], p["project"], p.get("phase"), p["area"],
             p.get("acres_claimed"), str(p.get("plots_claimed") or ""),
             lo, hi, kind, p.get("orr_exit"), json.dumps(p.get("landmarks", [])),
             json.dumps(approvals), json.dumps(amenities),
             p.get("note", ""), p.get("confidence", "flyer")))
    for name, phone, consent, dnc in DEMO_LEADS:
        con.execute("INSERT OR IGNORE INTO leads(name,phone,consent,do_not_call) VALUES(?,?,?,?)",
                    (name, phone, consent, dnc))
    base = dt.datetime.now()
    for (pid,) in con.execute("SELECT id FROM properties").fetchall():
        for d in range(1, days + 1):
            day = (base + dt.timedelta(days=d)).strftime("%Y-%m-%d")
            for t in ("11:00", "15:00"):
                con.execute("INSERT OR IGNORE INTO visit_slots(property_id,slot_time) VALUES(?,?)",
                            (pid, f"{day} {t}"))
    con.commit()
