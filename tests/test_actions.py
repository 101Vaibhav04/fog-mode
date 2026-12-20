"""Sleep mode, switching to a later train, and 'I made it'."""

from fogmode import service
from fogmode.replay import DEFAULT_TRIP
from fogmode.timeutil import minutes_between, parse_dt


def demo(svc, scenario, **extra):
    return service.create_trip(svc, {**DEFAULT_TRIP, "scenario": scenario, **extra})


def delivered(view):
    return [m["kind"] for m in view["inbox"]]


def test_sleep_mode_holds_alerts_then_sends_one_wake_up(svc):
    t = demo(svc, "creeping_delay", sleep=True)
    service.sim_run(svc, t.trip_id)
    view = service.trip_view(svc, t.trip_id)
    wake = parse_dt(view["wake_at"])
    dep2 = parse_dt(view["trip"]["legs"][1]["sched_dep"])
    assert minutes_between(wake, dep2) == 90

    # Decided overnight, but nothing reached the traveller before the wake-up time.
    held = [a for a in view["alerts"] if not a.get("delivered", True)]
    assert held and all(parse_dt(a["at"]) < wake for a in held)
    sent = [a for a in view["alerts"] if a.get("delivered", True)]
    assert all(parse_dt(a["at"]) >= wake for a in sent)
    assert sent[0]["subject"].startswith("Wake-up:")
    assert "Held while you slept" in sent[0]["message"]
    assert delivered(view)[0] in ("AT_RISK", "LIKELY_MISSED")
    assert any("sleep mode" in h["decision"] for h in view["history"])


def test_sleep_mode_drops_an_alert_that_went_away(svc):
    t = demo(svc, "recovery", sleep=True)
    service.sim_run(svc, t.trip_id)
    view = service.trip_view(svc, t.trip_id)
    assert view["trip"]["state"] == "CONNECTED"
    assert view["inbox"] == []  # the scare happened and ended while they slept
    assert any("dropped" in h["decision"] for h in view["history"])


def test_without_sleep_mode_the_scare_is_sent(svc):
    t = demo(svc, "recovery")
    service.sim_run(svc, t.trip_id)
    assert "AT_RISK" in delivered(service.trip_view(svc, t.trip_id))


def test_switch_to_a_later_train_after_missing(svc):
    t = demo(svc, "creeping_delay")
    service.sim_run(svc, t.trip_id)
    view = service.trip_view(svc, t.trip_id)
    assert view["trip"]["state"] == "MISSED"
    alt = view["latest"]["alternatives"][0]
    assert alt["later_by_min"] > 0

    service.switch_connection(svc, t.trip_id, {"train_no": alt["train_no"], "date": alt["date"]})
    view = service.trip_view(svc, t.trip_id)
    assert view["trip"]["legs"][1]["train_no"] == alt["train_no"]
    assert view["trip"]["switches"][0]["from_train"] == DEFAULT_TRIP["leg2_train"]
    assert "SWITCHED" in delivered(view)
    # The first train has already arrived, so the later connection is safe straight away.
    assert view["trip"]["state"] == "CONNECTED"
    assert view["latest"]["state"] == "CONNECTED"


def test_switch_before_arrival_keeps_watching(svc):
    t = demo(svc, "creeping_delay")
    service.sim_step(svc, t.trip_id, 10)
    alt = service.trip_view(svc, t.trip_id)["latest"]["alternatives"][0]
    service.switch_connection(svc, t.trip_id, {"train_no": alt["train_no"], "date": alt["date"]})
    assert service.trip_view(svc, t.trip_id)["trip"]["state"] in ("ON_TRACK", "WATCH")
    service.sim_run(svc, t.trip_id)
    assert service.trip_view(svc, t.trip_id)["trip"]["state"] == "CONNECTED"


def test_switch_rejects_an_earlier_or_unknown_train(svc):
    t = demo(svc, "creeping_delay")
    for body in ({"train_no": "99999"}, {"train_no": "93503"}):
        try:
            service.switch_connection(svc, t.trip_id, body)
        except service.ServiceError:
            continue
        raise AssertionError(f"accepted {body}")


def test_made_it_ends_the_trip_and_records_the_change_time(svc):
    t = demo(svc, "creeping_delay")
    service.sim_step(svc, t.trip_id, 5)
    service.made_it(svc, t.trip_id, {"transfer_min": 11})
    view = service.trip_view(svc, t.trip_id)
    assert view["trip"]["state"] == "CONNECTED"
    assert view["trip"]["made_it"]["transfer_min"] == 11
    assert view["sim"]["done"]


def test_alert_has_destination_eta_and_action_hint(svc):
    t = demo(svc, "creeping_delay")
    service.sim_run(svc, t.trip_id)
    view = service.trip_view(svc, t.trip_id)
    at_risk = next(a for a in view["alerts"] if a["kind"] == "AT_RISK")
    assert "you reach GKP at" in at_risk["message"]
    assert "Switch to this train" in at_risk["message"]
    assert view["history"] and view["latest"]["destination_eta"]


def test_every_alert_has_a_plain_sms_under_160_chars(svc):
    gsm = set("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§"
              "¿abcdefghijklmnopqrstuvwxyzäöñüà~")
    seen = 0
    for scenario in ("creeping_delay", "blackout", "sudden_jump", "conflicting", "recovery"):
        for sleep in (False, True):
            t = demo(svc, scenario, sleep=sleep)
            service.sim_run(svc, t.trip_id)
            view = service.trip_view(svc, t.trip_id)
            for a in view["alerts"]:
                assert a["sms"] and len(a["sms"]) <= 160 and set(a["sms"]) <= gsm, a["sms"]
                seen += 1
            for m in view["inbox"]:
                if m["kind"] != "SWITCHED":
                    assert m["sms"]
    assert seen > 10


def test_outcome_answers_are_scored_against_the_forecast_an_hour_before(svc):
    from fogmode.handlers import api

    made = demo(svc, "creeping_delay")
    service.sim_step(svc, made.trip_id, 8)
    service.report_outcome(svc, made.trip_id, {"made_it": True})
    missed = demo(svc, "creeping_delay")
    service.sim_step(svc, missed.trip_id, 8)
    trip = service.report_outcome(svc, missed.trip_id, {"made_it": False})
    assert trip.state == "MISSED" and trip.outcome["made_it"] is False and trip.made_it is None

    stats = service.outcome_stats(svc, "demo")
    assert stats["answers"] == 2 and stats["missed"] == 1 and stats["scored"] == 2
    assert stats["brier"] is not None and sum(b["count"] for b in stats["bins"]) == 2
    assert service.outcome_stats(svc, "live")["answers"] == 0  # demo answers never count as real ones

    # answering again replaces the earlier answer
    service.report_outcome(svc, missed.trip_id, {"made_it": True})
    assert service.outcome_stats(svc, "demo")["missed"] == 0

    path = f"/api/trips/{made.trip_id}/outcome"
    res = api.handler({"httpMethod": "POST", "path": path, "body": '{"made_it": "yes"}',
                       "headers": {"X-Trip-Key": made.owner_key}})
    assert res["statusCode"] == 400
    res = api.handler({"httpMethod": "GET", "path": "/api/outcomes", "queryStringParameters": {"mode": "live"}})
    assert res["statusCode"] == 200
