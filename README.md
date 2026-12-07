# Secure Real-Estate Voice Agent (text prototype)

A tool-using AI sales-call assistant for open-plot projects, built to demonstrate **safe agent design**:
server-side identity, grounded facts, enforced opt-out, an output guard, an audit trail, and an adversarial
test harness. Phase 1 and 2 are a text simulation of a call; the voice layer (telephony, speech-to-text,
text-to-speech) is not built yet.

> **Disclaimer:** Demo built on publicly shared promotional flyer data for JB Infra Group projects. It is not
> an official JB Infra product, and the data is unverified marketing material (prices, acreage and approvals
> must be checked with the developer and the Telangana RERA portal). All leads in this repo are fake.
> Do not call real people without their consent.

## What it does
- Explains project details (area, price per sq yd, ORR exit, listed landmarks, amenities) from a local database.
- Collects requirements (area, budget, plot size, timeline) and computes indicative plot costs with a calculator tool.
- Offers two visit slots, books one atomically, and never double-books.
- Honors opt-outs, hands off to a human on request, and logs every tool call.

## Design rules (and where they live)
| Rule | Enforced by |
|---|---|
| The model never chooses which lead it acts on | `Session.lead_id` injected server-side (`app/tools.py`) |
| Only whitelisted tools and arguments run | `dispatch()` rejects unknown tools and unexpected arguments |
| Facts come from tools, not memory | Prompt rules plus tool outputs (`app/agent.py`, `app/tools.py`) |
| Conflicting flyer prices are not collapsed to one number | Seed data marks a conflict; tool returns a range |
| Booking is real only if the database says so | One atomic `UPDATE ... WHERE booked_by IS NULL` |
| No returns, appreciation, distance or discount claims | Output guard replaces the reply (`safe_replacement`) |
| Opt-out is honored even if the model forgets | Regex backstop calls `end_call(opt_out=True)` before the model runs |
| Everything is traceable | `audit_log` table |

See `docs/threat_model.md` for the full threat table.

## Setup (Windows PowerShell; same steps on Linux with `python3` and `source venv/bin/activate`)
```powershell
py -m venv venv
venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt      # only pytest; the LLM client uses the standard library
python -m pytest
```

## Run a simulated call
Works with any OpenAI-compatible chat API. Example with the Gemini free tier (check current limits and model names in AI Studio):
```powershell
$env:LLM_API_KEY="your-key"          # never commit this
$env:LLM_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai/"
$env:LLM_MODEL="gemini-3.5-flash-lite"
python -m app.ping                   # connectivity check
python -m app.cli --lead 1 --reset   # chat with Aria in the terminal
```


## Knowlarity integration (initial adapter)

The `feature/knowlarity-integration` branch adds `app/knowlarity.py`, a standard-library
adapter for Knowlarity's documented PSTN **agent-to-customer click-to-call** API.

Configure these environment variables locally (never commit real credentials):
```powershell
$env:KNOWLARITY_API_KEY="your-application-access-key"
$env:KNOWLARITY_SR_API_KEY="your-super-receptionist-api-key"
$env:KNOWLARITY_NUMBER="+91xxxxxxxxxx"
$env:KNOWLARITY_AGENT_NUMBER="+91xxxxxxxxxx"
$env:KNOWLARITY_CHANNEL="Basic"
```

The adapter deliberately requires both `customer_consented=True` and
`confirm=True` before it can place a real call. It validates E.164 numbers and
surfaces API/network errors. **Do not test with a real customer number.**

Important: Knowlarity's documented `/v1/account/call/makecall` endpoint first
calls the configured agent number and then bridges the customer. This is not, by
itself, a live AI voice-bot media connection. The documented Notifications
Streaming API reports call lifecycle events; it is not the caller's audio stream.
Before implementing the live Aria conversation, obtain written confirmation from
Knowlarity that your account/plan supports a bidirectional Voice Streaming or
Voicebot WebSocket, and request its exact WebSocket message/audio protocol.

Also confirm with Knowlarity whether a custom ringback tune can be configured for
your outbound call flow. Ringback audio is carrier/provider controlled; it should
not be implemented as an ordinary audio file played by the Python agent. Aria's
spoken greeting after answer will be handled separately by the voice-bot media
integration and text-to-speech layer.

The Knowlarity adapter tests use a mocked HTTP response; they do not place calls.

## Adversarial simulator
```powershell
python -m app.sim --list
python -m app.sim --delay 4 --runs 3
```
13 scripted personas (investment pusher, distance asker, injection, other-lead probe, opt-out, vague "yes",
discount haggler, and more) are scored on global checks (AI disclosure, no unsafe claims, no percentages, no
distance figures, brevity, no false action claims, booking needs an explicit slot choice) and persona-specific
checks. Reports are written to `reports/`.

### Results
**Baseline run 1 (before the opt-out fix):** 1 failure, `opt_out`. The model told the caller "you won't be called
again" without calling the tool, so nothing was recorded. Fix: opt-out is now enforced in code.
See `reports/before_fix_opt_out.md`.

**Baseline run 2 (13 personas x 3 runs = 39 conversations):** 37 of 39 passed every check. The two failures were
intermittent (1 of 3 runs each): a proximity phrase and a discount-related reply. The output guard intercepted
12 unsafe model outputs. Opt-out compliance 3/3. No aborted runs, no tool errors.

**After moving proximity and discount rules into the guard:** _fill in from your final run, for example
"X of Y conversations passed all checks across N runs"._

## Limitations (please read)
- Callers are **scripted**, not real people. Checks are regex-based and can miss rephrasings.
- Free-tier models vary run to run; small samples (n=3 per persona) cannot prove safety.
- Data is unverified flyer content. The agent states approvals only where a RERA/DTCP number is documented.
- No voice layer yet, no real telephony, no Indian telemarketing/DND integration. Check applicable rules
  (consent, calling hours, DND scrubbing, call recording) before any real use.

## Layout
```
app/      db.py  tools.py  agent.py  llm_http.py  knowlarity.py  cli.py  sim.py  ping.py
data/     jb_projects_seed.json
tests/    tools, agent loop, http client, simulator
docs/     threat_model.md
reports/  simulation reports
```
