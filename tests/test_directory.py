"""The all-India station directory (datameet + Wikidata, both CC0; platform counts with their source)."""

import json

from fogmode import directory
from fogmode.handlers import api


def call(path, qs=None):
    res = api.handler({"httpMethod": "GET", "path": path, "queryStringParameters": qs})
    return res["statusCode"], json.loads(res["body"])


def test_lookup_has_names_location_and_sourced_platforms():
    ndls = directory.lookup("ndls")
    assert ndls["name"] == "New Delhi" and ndls["name_hi"] and 28 < ndls["lat"] < 29
    assert ndls["platforms"] and ndls["platforms_source"] in ("Wikidata", "Wikipedia")
    assert directory.lookup("ZZZZZ") is None


def test_platform_counts_always_carry_a_source():
    fields, stations = directory._load()
    i, j = fields.index("platforms"), fields.index("platforms_source")
    assert len(stations) > 8000
    for row in stations.values():
        assert bool(row[i]) == bool(row[j])  # no count without a source, no source without a count
        assert row[i] is None or 1 <= row[i] <= 30


def test_search_puts_code_matches_first():
    assert directory.search("bsb")[0]["code"] == "BSB"
    assert "GKP" in [s["code"] for s in directory.search("gorakhpur")]
    assert directory.search("") == []


def test_search_endpoint_and_any_station_page(svc):
    status, v = call("/api/stations", {"q": "varanasi"})
    assert status == 200 and "BSB" in [s["code"] for s in v["stations"]] and "CC0" in v["sources"]
    status, v = call("/api/stations/BSB")  # not on the sample corridors
    assert status == 200 and v["in_sample"] is False and v["departures"] == [] and v["station"]["name_hi"]
    assert call("/api/stations", {"q": "x" * 41})[0] == 400


def test_sample_stations_use_sourced_platform_counts(svc):
    status, v = call("/api/stations/NDLS")
    assert status == 200 and v["in_sample"] is True
    assert v["station"]["platforms"] == directory.lookup("NDLS")["platforms"]
    assert v["station"]["platforms_source"]
