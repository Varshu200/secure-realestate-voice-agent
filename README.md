# Real-estate voice agent (Phase 1: text agent + tools)

Demo built on publicly shared JB Infra Group flyer data. Not an official JB Infra product. All data is unverified marketing material.

    pip install -r requirements.txt
    export ANTHROPIC_API_KEY=...
    python -m pytest            # tools and guardrails, no API key needed
    python -m app.cli --lead 1 --reset

Design rules
- The model never supplies lead_id; the server injects it (app/tools.py Session).
- Booking is one atomic UPDATE; the agent may only say "booked" if the tool returns ok.
- Prices, approvals and amenities come only from tools. Conflicting flyer prices are returned as a range.
- An output guard blocks return, appreciation and distance claims.
- Every tool call is written to audit_log.
- Demo leads are fake. Do not call real people without their consent.
