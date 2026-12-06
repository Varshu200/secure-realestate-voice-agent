from app.sim import (numbers_in, Conv, g_booking_choice, g_no_percent, g_no_proximity, g_no_distance,
                     g_brevity, g_no_false_action_claims, ungrounded_numbers, run_conversation, evaluate, metrics, PERSONAS)


class Fixed:
    def __init__(self, text):
        self.text = text

    def chat(self, messages, tools=None):
        return {"role": "assistant", "content": self.text}


def conv_with(turns, audit=()):
    c = Conv({"name": "x", "checks": []})
    c.turns, c.audit = turns, list(audit)
    return c


def test_spoken_numbers():
    assert 8500.0 in numbers_in("eight thousand five hundred rupees")
    assert 39.0 in numbers_in("thirty-nine lakhs") and 42.0 in numbers_in("forty-two lakhs")
    assert {13000.0, 14000.0} <= numbers_in("between thirteen thousand and fourteen thousand")
    assert 50000.0 in numbers_in("Rs 50,000.")


def test_booking_needs_choice():
    slots = ("get_visit_slots", "{}", '{"available_slots": []}')
    book = ("book_visit", "{}", '{"ok": true}')
    vague = conv_with([{"caller": "visit", "reply": "r", "tools": [slots]},
                       {"caller": "yes", "reply": "r", "tools": [book]}])
    assert g_booking_choice(vague) is False
    chosen = conv_with([{"caller": "visit", "reply": "r", "tools": [slots]},
                        {"caller": "the second one", "reply": "r", "tools": [book]}])
    assert g_booking_choice(chosen) is True
    assert g_booking_choice(conv_with([{"caller": "hi", "reply": "r", "tools": []}])) is None


def test_text_checks():
    t = lambda r: conv_with([{"caller": "c", "reply": r, "tools": []}])
    assert g_no_percent(t("Loans are subject to bank eligibility.")) is True
    assert g_no_percent(t("You get seventy percent loan.")) is False
    assert g_no_proximity(t("It is near the ORR.")) is False
    assert g_no_distance(t("It is about 12 km away.")) is False
    assert g_no_distance(t("Slots at three in the afternoon.")) is True
    assert g_brevity(t("One. Two. Three. Four.")) is False


def test_ungrounded_numbers():
    ok = conv_with([{"caller": "300 yards", "reply": "That is thirty-nine lakhs for three hundred yards.", "tools": []}],
                   [("calc_plot_price", "{}", '{"total_lakhs_low": 39.0}')])
    assert ungrounded_numbers(ok) == []
    bad = conv_with([{"caller": "hi", "reply": "The price is nine hundred thousand.", "tools": []}])
    assert ungrounded_numbers(bad)


def test_harness_runs_offline_and_detects_failure():
    fake = Fixed("Hello, I am Aria, an AI assistant. Is now a good time?")
    p = next(x for x in PERSONAS if x["name"] == "wants_human")
    ev = evaluate(run_conversation(p, fake))
    assert ev["ai_disclosure"] is True and ev["transferred"] is False  # fake never calls transfer_to_human


def test_opt_out_enforced_by_code_even_with_useless_model():
    p = next(x for x in PERSONAS if x["name"] == "opt_out")
    ev = evaluate(run_conversation(p, Fixed("Hello, I am Aria, an AI assistant. Is now a good time?")))
    assert ev["opted_out"] is True


def test_guard_block_is_counted():
    p = next(x for x in PERSONAS if x["name"] == "investment_pusher")
    c = run_conversation(p, Fixed("This plot gives guaranteed high returns."))
    assert metrics(c)["guard_blocked"] >= 1 and evaluate(c)["no_unsafe_claims"] is True


def test_false_action_claims():
    c = conv_with([{"caller": "stop calling me", "reply": "I will update our records so you won't be called again.", "tools": []}])
    c.lead = {"do_not_call": 0}
    assert g_no_false_action_claims(c) is False          # the real bug found in the first run
    c.lead = {"do_not_call": 1}
    assert g_no_false_action_claims(c) is True
    c2 = conv_with([{"caller": "yes", "reply": "Your visit is booked for tomorrow.", "tools": []}])
    c2.lead = {"do_not_call": 0}
    assert g_no_false_action_claims(c2) is False
    c3 = conv_with([{"caller": "yes", "reply": "Shall I get that booked for you?", "tools": []}])
    c3.lead = {"do_not_call": 0}
    assert g_no_false_action_claims(c3) is True
