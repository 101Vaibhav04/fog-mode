"""Hindi alerts and the assisted-travel profile."""

import re

from fogmode import service
from fogmode.i18n import M
from fogmode.replay import DEFAULT_TRIP
from fogmode.timeutil import minutes_between, parse_dt

DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def run(svc, scenario, **extra):
    t = service.create_trip(svc, {**DEFAULT_TRIP, "scenario": scenario, **extra})
    service.sim_run(svc, t.trip_id)
    return service.trip_view(svc, t.trip_id)


def first_alert_lead(view, kind="AT_RISK"):
    dep2 = parse_dt(view["trip"]["legs"][1]["sched_dep"])
    return minutes_between(parse_dt(next(a["at"] for a in view["alerts"] if a["kind"] == kind)), dep2)


def test_catalog_is_complete_and_placeholders_match():
    for key, (en, hi) in M.items():
        assert en and hi, key
        assert set(re.findall(r"{(\w+)", en)) == set(re.findall(r"{(\w+)", hi)), key


def test_hindi_trip_gets_hindi_alerts_and_short_sms(svc):
    view = run(svc, "creeping_delay", lang="hi")
    at_risk = next(a for a in view["alerts"] if a["kind"] == "AT_RISK")
    assert at_risk["subject"].startswith("Fog Mode: कनेक्शन ख़तरे में")
    assert "लखनऊ चारबाग" in at_risk["message"] and "आपके विकल्प" in at_risk["message"]
    for a in view["alerts"]:
        assert DEVANAGARI.search(a["sms"]) and len(a["sms"]) <= 134, a["sms"]
    assert DEVANAGARI.search(view["latest"]["headline"])
    # The decision timeline stays in English for whoever audits the decisions.
    assert any(h["decision"].startswith("Alert sent") for h in view["history"])


def test_switching_language_re_explains_the_latest_check(svc):
    t = service.create_trip(svc, {**DEFAULT_TRIP, "scenario": "creeping_delay"})
    service.sim_step(svc, t.trip_id, 6)
    before = service.trip_view(svc, t.trip_id)["latest"]
    service.update_settings(svc, t.trip_id, {"lang": "hi"})
    after = service.trip_view(svc, t.trip_id)["latest"]
    assert after["at"] == before["at"] and after["p_miss"] == before["p_miss"]
    assert not DEVANAGARI.search(" ".join(before["explanation"]))
    assert DEVANAGARI.search(" ".join(after["explanation"]))
    try:
        service.update_settings(svc, t.trip_id, {"lang": "fr"})
    except service.ServiceError:
        pass
    else:
        raise AssertionError("accepted an unknown language")


def test_assisted_travellers_are_warned_earlier_with_station_help(svc):
    normal = run(svc, "creeping_delay")
    assisted = run(svc, "creeping_delay", mobility="assisted")
    assert first_alert_lead(assisted) > first_alert_lead(normal)
    at_risk = next(a for a in assisted["alerts"] if a["kind"] == "AT_RISK")
    assert "Help at Lucknow Charbagh" in at_risk["message"] and "139" in at_risk["message"]
    assert "sample info" in at_risk["message"]
    assert "Help at" not in next(a for a in normal["alerts"] if a["kind"] == "AT_RISK")["message"]
    assert "Because you need assistance" in at_risk["message"]


def test_assisted_blackout_alert_comes_earlier(svc):
    normal = run(svc, "blackout")
    assisted = run(svc, "blackout", mobility="assisted")
    assert first_alert_lead(normal) <= 60  # light bag: held until the 60-min decision window
    assert first_alert_lead(assisted) > 60
