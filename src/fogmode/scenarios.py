"""Demo scenarios for the train feed simulator.

Times are minutes relative to leg 1's SCHEDULED arrival at the interchange (negative = before).
Delays are fractions of the trip's buffer B (scheduled gap minus typical change time), so every
scenario tells the same story whichever connection the user picks.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    t: int  # minutes relative to leg 1 scheduled arrival
    factor: float  # reported delay = factor * buffer
    source: str = "station board"


@dataclass(frozen=True)
class Scenario:
    key: str
    title: str
    description: str
    expectation: str
    points: tuple[Point, ...]
    final_factor: float  # leg 1 actually arrives final_factor * B late

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "title": self.title,
            "description": self.description,
            "expectation": self.expectation,
        }


def _pts(*rows: tuple) -> tuple[Point, ...]:
    return tuple(Point(*r) for r in rows)


SCENARIOS: dict[str, Scenario] = {
    s.key: s
    for s in [
        Scenario(
            "on_time",
            "Clear night",
            "Regular updates, small delays.",
            "No alerts.",
            _pts((-180, 0.0), (-160, 0.05), (-140, 0.1), (-120, 0.05), (-100, 0.1), (-80, 0.15),
                 (-60, 0.1), (-40, 0.15), (-20, 0.15)),
            0.15,
        ),
        Scenario(
            "creeping_delay",
            "Creeping fog delay",
            "The delay grows steadily with every update.",
            "Early heads-up once the trend eats the buffer, then escalation.",
            _pts((-180, 0.1), (-160, 0.25), (-140, 0.4), (-120, 0.55), (-100, 0.7), (-80, 0.85),
                 (-60, 1.0), (-40, 1.15), (-20, 1.3)),
            1.4,
        ),
        Scenario(
            "blackout",
            "Status blackout",
            "Three updates, then silence while the train crawls through fog.",
            "Watch, held back because the data is stale, then an alert once the decision window opens.",
            _pts((-180, 0.2), (-160, 0.3), (-140, 0.45)),
            1.5,
        ),
        Scenario(
            "sudden_jump",
            "Sudden stop",
            "On time, then the train is held outside a station.",
            "First jump is treated as unconfirmed; the next report confirms it and the alert fires.",
            _pts((-180, 0.05), (-150, 0.1), (-120, 0.1), (-90, 0.1), (-60, 0.1),
                 (-50, 1.8, "crowd report"), (-30, 1.8), (-10, 1.8)),
            1.8,
        ),
        Scenario(
            "conflicting",
            "Conflicting reports",
            "Station board and crowd reports disagree for an hour, then settle on a big delay.",
            "No alert while sources disagree; alert as soon as two reports agree.",
            _pts((-180, 0.1), (-150, 0.2), (-120, 0.3), (-110, 1.1, "crowd report"), (-100, 0.3),
                 (-90, 1.1, "crowd report"), (-80, 0.35), (-70, 1.1, "crowd report"), (-50, 1.2),
                 (-40, 1.2), (-20, 1.25)),
            1.3,
        ),
        Scenario(
            "recovery",
            "Fog lifts",
            "The delay builds, then the train makes up time.",
            "Alert, then one 'all clear'.",
            _pts((-180, 0.2), (-160, 0.5), (-140, 0.8), (-120, 1.0), (-100, 1.0), (-80, 0.8),
                 (-60, 0.5), (-40, 0.3), (-20, 0.2)),
            0.2,
        ),
    ]
}
