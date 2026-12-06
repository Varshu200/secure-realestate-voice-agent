"""Text simulation of a call. Usage: python -m app.cli --lead 1 [--reset]"""
import argparse
import datetime as dt
from .db import connect, init_db, DB_PATH
from .tools import Session
from .agent import Agent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lead", type=int, default=1)
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args()
    if a.reset and DB_PATH.exists():
        DB_PATH.unlink()
    con = connect()
    init_db(con)
    lead = con.execute("SELECT * FROM leads WHERE id=?", (a.lead,)).fetchone()
    if not lead or lead["do_not_call"] or not lead["consent"]:
        print("Lead is missing, opted out, or has no consent. Not calling.")
        return
    cur = con.execute("INSERT INTO calls(lead_id, started_at) VALUES(?,?)",
                      (lead["id"], dt.datetime.now().isoformat()))
    con.commit()
    s = Session(lead_id=lead["id"], call_id=cur.lastrowid)
    agent = Agent(con, s, lead["name"])
    log = []
    reply = agent.say("(The call has connected and the person picked up.)")
    while True:
        print(f"\nAria: {reply}")
        log.append(f"Aria: {reply}")
        if s.ended or s.transfer:
            break
        user = input("You: ").strip()
        if user.lower() in {"quit", "exit"}:
            break
        log.append(f"Caller: {user}")
        reply = agent.say(user)
    outcome = "opt_out" if s.opt_out else "transfer" if s.transfer else "ended"
    con.execute("UPDATE calls SET transcript=?, outcome=? WHERE id=?",
                ("\n".join(log), outcome, s.call_id))
    con.commit()


if __name__ == "__main__":
    main()
