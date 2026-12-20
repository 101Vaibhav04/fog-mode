"""Domain-level persistence on top of the single-table `Table` port.

Key design (identical locally and in DynamoDB):

  TRIP#<id>            META                    trip state      gsi1: TRIPS#<mode> / created_at
  TRIP#<id>            LEG#1 | LEG#2           legs            gsi1: FEED#<feed_key> / <trip id>
  TRIP#<id>            RISK#<iso time>         risk snapshots
  TRIP#<id>            ALERT#<iso time>#<kind> alert log (idempotent)
  TRIP#<id>            INBOX#<iso>#<n>         delivered notifications (local notifier)
  TRIP#<id>            SIM                     demo simulator state
  TRAIN#<feed_key>     STATUS#<iso>#<n>        running-status reports
  SHARE#<token>        META                    read-only share link -> trip id
  STATION#<code>       TRANSFER#<trip id>      how long a traveller's change really took
  SOURCES#<scope>      SCORE#<source>#<feed>#<iso>  was this report right? (scope: live | demo)
"""

from __future__ import annotations

import itertools
import uuid
from typing import Any

from .models import Alert, Leg, Observation, Trip
from .ports import Table
from .timeutil import fmt_dt, now_ist

_INBOX_SEQ = itertools.count()


def _trip_pk(trip_id: str) -> str:
    return f"TRIP#{trip_id}"


def _feed_pk(feed_key: str) -> str:
    return f"TRAIN#{feed_key}"


class Repository:
    def __init__(self, table: Table):
        self.table = table

    # ---- trips ----------------------------------------------------------------------------

    def save_trip(self, trip: Trip) -> None:
        self.save_trip_meta(trip)
        for leg in trip.legs:
            self.table.put(
                {
                    "pk": _trip_pk(trip.trip_id),
                    "sk": f"LEG#{leg.index}",
                    "type": "leg",
                    "gsi1pk": f"FEED#{leg.feed_key}",
                    "gsi1sk": trip.trip_id,
                    **leg.to_dict(),
                }
            )

    def save_trip_meta(self, trip: Trip) -> None:
        meta = trip.meta_dict()
        self.table.put(
            {
                "pk": _trip_pk(trip.trip_id),
                "sk": "META",
                "type": "trip",
                "gsi1pk": f"TRIPS#{trip.mode}",
                "gsi1sk": meta["created_at"] or fmt_dt(now_ist()),
                **meta,
            }
        )

    def get_trip(self, trip_id: str) -> Trip | None:
        meta = self.table.get(_trip_pk(trip_id), "META")
        if not meta:
            return None
        legs = [Leg.from_dict(i) for i in self.table.query(_trip_pk(trip_id), "LEG#")]
        return Trip.from_parts(meta, legs)

    def list_trips(self, mode: str | None = None) -> list[Trip]:
        modes = [mode] if mode else ["demo", "live"]
        trips = []
        for m in modes:
            for meta in self.table.query_index(f"TRIPS#{m}", reverse=True):
                trip = self.get_trip(meta["trip_id"])
                if trip:
                    trips.append(trip)
        return sorted(trips, key=lambda t: t.created_at or now_ist(), reverse=True)

    def delete_trip(self, trip_id: str) -> None:
        trip = self.get_trip(trip_id)
        if trip and trip.mode == "demo":
            for leg in trip.legs:
                self.delete_observations(leg.feed_key)
        for item in self.table.query(_trip_pk(trip_id)):
            self.table.delete(item["pk"], item["sk"])

    def clear_runtime(self, trip_id: str) -> None:
        """Remove snapshots, alerts and inbox (used when a demo is reset)."""
        for prefix in ("RISK#", "ALERT#", "INBOX#"):
            for item in self.table.query(_trip_pk(trip_id), prefix):
                self.table.delete(item["pk"], item["sk"])

    def trip_ids_for_feed(self, feed_key: str) -> list[str]:
        return sorted({i["gsi1sk"] for i in self.table.query_index(f"FEED#{feed_key}")})

    # ---- running status -------------------------------------------------------------------

    def add_observation(self, obs: Observation) -> None:
        self.table.put(
            {
                "pk": _feed_pk(obs.feed_key),
                "sk": f"STATUS#{fmt_dt(obs.reported_at)}#{uuid.uuid4().hex[:6]}",
                "type": "status",
                **obs.to_dict(),
            }
        )

    def observations(self, feed_key: str) -> list[Observation]:
        return [Observation.from_dict(i) for i in self.table.query(_feed_pk(feed_key), "STATUS#")]

    def delete_observations(self, feed_key: str) -> None:
        for item in self.table.query(_feed_pk(feed_key), "STATUS#"):
            self.table.delete(item["pk"], item["sk"])

    # ---- share links ------------------------------------------------------------------------

    def put_share(self, token: str, trip_id: str) -> None:
        self.table.put({"pk": f"SHARE#{token}", "sk": "META", "type": "share", "trip_id": trip_id})

    def get_share(self, token: str) -> str | None:
        item = self.table.get(f"SHARE#{token}", "META")
        return item["trip_id"] if item else None

    def delete_share(self, token: str) -> None:
        self.table.delete(f"SHARE#{token}", "META")

    # ---- what Fog Mode learns ---------------------------------------------------------------

    def add_transfer_report(self, station: str, trip_id: str, report: dict[str, Any]) -> None:
        self.table.put({"pk": f"STATION#{station}", "sk": f"TRANSFER#{trip_id}", "type": "transfer", **report})

    def transfer_reports(self, station: str) -> list[dict[str, Any]]:
        return [_strip(i) for i in self.table.query(f"STATION#{station}", "TRANSFER#")]

    def add_source_score(self, scope: str, score: dict[str, Any]) -> bool:
        """Idempotent: the same report is only ever scored once."""
        sk = f"SCORE#{score['source']}#{score['feed_key']}#{score['reported_at']}"
        return self.table.put_if_absent({"pk": f"SOURCES#{scope}", "sk": sk, "type": "source_score", **score})

    def source_scores(self, scope: str) -> list[dict[str, Any]]:
        return [_strip(i) for i in self.table.query(f"SOURCES#{scope}", "SCORE#")]

    # ---- outcomes: did the traveller make it? (checks how honest the percentages are) --------

    def put_outcome(self, scope: str, trip_id: str, outcome: dict[str, Any]) -> None:
        """One answer per journey; answering again replaces it."""
        self.table.put({"pk": f"OUTCOMES#{scope}", "sk": trip_id, "type": "outcome", **outcome})

    def outcomes(self, scope: str) -> list[dict[str, Any]]:
        return [_strip(i) for i in self.table.query(f"OUTCOMES#{scope}", "")]

    # ---- risk snapshots -------------------------------------------------------------------

    def add_snapshot(self, trip_id: str, snapshot: dict[str, Any]) -> None:
        """One snapshot per evaluation time; a re-evaluation at the same time keeps any alert marker."""
        sk = f"RISK#{snapshot['at']}"
        existing = self.table.get(_trip_pk(trip_id), sk)
        if existing and existing.get("alert_kind") and not snapshot.get("alert_kind"):
            snapshot = {**snapshot, "alert_kind": existing["alert_kind"], "decision": existing.get("decision", "")}
        self.table.put({"pk": _trip_pk(trip_id), "sk": sk, "type": "risk", **snapshot})

    def snapshots(self, trip_id: str, limit: int | None = None, latest_first: bool = False) -> list[dict]:
        items = self.table.query(_trip_pk(trip_id), "RISK#", reverse=latest_first, limit=limit)
        return [_strip(i) for i in items]

    def latest_snapshot(self, trip_id: str) -> dict[str, Any] | None:
        items = self.snapshots(trip_id, limit=1, latest_first=True)
        return items[0] if items else None

    # ---- alerts ---------------------------------------------------------------------------

    def add_alert(self, alert: Alert) -> bool:
        """Store an alert once. Returns False if this exact alert was already recorded."""
        return self.table.put_if_absent(
            {
                "pk": _trip_pk(alert.trip_id),
                "sk": f"ALERT#{fmt_dt(alert.at)}#{alert.kind}",
                "type": "alert",
                **alert.to_dict(),
            }
        )

    def alerts(self, trip_id: str) -> list[dict[str, Any]]:
        return [_strip(i) for i in self.table.query(_trip_pk(trip_id), "ALERT#")]

    # ---- inbox (local notifier) -----------------------------------------------------------

    def add_inbox(self, trip_id: str, message: dict[str, Any]) -> None:
        self.table.put(
            {
                "pk": _trip_pk(trip_id),
                # Microseconds plus a per-process sequence keep messages in send order even when
                # the clock does not tick between them (Windows clocks can be coarse).
                "sk": f"INBOX#{now_ist().isoformat(timespec='microseconds')}#{next(_INBOX_SEQ):010d}"
                f"{uuid.uuid4().hex[:4]}",
                "type": "inbox",
                **message,
            }
        )

    def inbox(self, trip_id: str) -> list[dict[str, Any]]:
        return [_strip(i) for i in self.table.query(_trip_pk(trip_id), "INBOX#")]

    # ---- simulator ------------------------------------------------------------------------

    def get_sim(self, trip_id: str) -> dict[str, Any] | None:
        item = self.table.get(_trip_pk(trip_id), "SIM")
        return _strip(item) if item else None

    def save_sim(self, trip_id: str, sim: dict[str, Any]) -> None:
        self.table.put({"pk": _trip_pk(trip_id), "sk": "SIM", "type": "sim", **sim})


def _strip(item: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in item.items() if k not in ("pk", "sk", "type", "gsi1pk", "gsi1sk")}
