"""Generate src/fogmode/data/timetable.json, the SAMPLE demo corridors.

These are invented trains and timings for demonstration only. They are NOT real
Indian Railways schedules. Platforms are deliberately missing for some trains,
because platform announcements are patchy in real life too.

Run:  python scripts/make_sample_timetable.py
"""

from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "fogmode" / "data" / "timetable.json"
# Real platform counts with their source, from the station directory (scripts/make_station_directory.py).
DIRECTORY = json.loads((OUT.parent / "stations.json").read_text(encoding="utf-8"))["stations"]

NAMES_HI = {'NDLS': 'नई दिल्ली', 'LKO': 'लखनऊ चारबाग', 'GKP': 'गोरखपुर जं.', 'CNB': 'कानपुर सेंट्रल', 'PRYJ': 'प्रयागराज जं.'}
# Station help for travellers who need assistance. SAMPLE text for the demo, not official station facts
# (except the Rail Madad helpline, 139).
LIFTS = {"NDLS": (1, 8, 16), "LKO": (1, 4, 6), "GKP": (1, 2), "CNB": (1, 5), "PRYJ": (1, 6)}


def _join(nums: tuple[int, ...], word: str) -> str:
    *head, last = [str(n) for n in nums]
    return f"{', '.join(head)} {word} {last}" if head else last


def access(lifts: tuple[int, ...]) -> dict:
    return {
        "note_en": "sample info for the demo, check with station staff",
        "note_hi": "डेमो के लिए नमूना जानकारी, स्टेशन स्टाफ़ से पुष्टि करें",
        "en": [f"Lifts on platforms {_join(lifts, 'and')}.",
               "Free wheelchair and a porter can be booked at the enquiry counter on platform 1.",
               "Battery car between platforms: ask the station manager's office.",
               "Rail Madad helpline 139 can also request help on arrival."],
        "hi": [f"प्लेटफ़ॉर्म {_join(lifts, 'और')} पर लिफ़्ट।",
               "प्लेटफ़ॉर्म 1 के पूछताछ काउंटर पर मुफ़्त व्हीलचेयर और कुली बुक कर सकते हैं।",
               "प्लेटफ़ॉर्म के बीच बैटरी कार: स्टेशन मैनेजर कार्यालय से पूछें।",
               "Rail Madad हेल्पलाइन 139 पर भी पहुँचने पर सहायता माँग सकते हैं।"],
    }


# Where to wait out a long change. SAMPLE text for the demo, like the help above.
# (waiting room platform, food court platform, cloak room platform)
FACILITIES = {"NDLS": (1, 16, 1), "LKO": (1, 1, 1), "GKP": (1, 2, 1), "CNB": (1, 1, 1), "PRYJ": (1, 6, 1)}


def facilities(waiting: int, food: int, cloak: int) -> dict:
    return {
        "en": [f"Heated waiting room on platform {waiting}, open all night.",
               f"Food court on platform {food}; tea stalls on most platforms.",
               f"Cloak room on platform {cloak} for bags during a long wait.",
               "Retiring rooms can be booked for a few hours on IRCTC.",
               "Prepaid auto and taxi stand outside the main entrance."],
        "hi": [f"प्लेटफ़ॉर्म {waiting} पर गरम प्रतीक्षालय, पूरी रात खुला।",
               f"प्लेटफ़ॉर्म {food} पर फ़ूड कोर्ट; ज़्यादातर प्लेटफ़ॉर्म पर चाय की दुकानें।",
               f"लंबे इंतज़ार में सामान के लिए प्लेटफ़ॉर्म {cloak} पर क्लोक रूम।",
               "रिटायरिंग रूम कुछ घंटों के लिए IRCTC पर बुक कर सकते हैं।",
               "मुख्य द्वार के बाहर प्रीपेड ऑटो और टैक्सी स्टैंड।"],
    }


STATIONS = [
    # code, name, transfer min / typical / max (minutes to change platforms), approx. lat / lng
    # (the station names, coordinates and platform counts are real; trains and timings are invented)
    ("NDLS", "New Delhi", 8, 15, 30, 28.643, 77.219),
    ("LKO", "Lucknow Charbagh", 8, 15, 25, 26.832, 80.92),
    ("GKP", "Gorakhpur Jn", 6, 12, 20, 26.759, 83.383),
    ("CNB", "Kanpur Central", 6, 12, 22, 26.454, 80.351),
    ("PRYJ", "Prayagraj Jn", 6, 12, 20, 25.444, 81.825),
]

# (train_no, name, dep HH:MM, duration minutes, platform at the relevant interchange or None)
SEGMENTS = {
    ("NDLS", "LKO"): [
        ("92401", "Awadh Dawn Express", "06:10", 390, "2"),
        ("92403", "Charbagh Superfast", "12:20", 410, None),
        ("92405", "Capital Link Express", "15:35", 460, "5"),
        ("92407", "Lucknow Night Mail", "19:40", 500, "1"),
        ("92409", "Nawab Superfast", "21:05", 490, None),
        ("92411", "Fogline Express", "22:15", 485, "1"),
        ("92413", "Hazratganj Express", "23:00", 525, "3"),
        ("92415", "Winter Sleeper", "23:55", 510, None),
    ],
    ("LKO", "GKP"): [
        ("93501", "Gorakh Early Express", "04:30", 300, "4"),
        ("93503", "Saryu Link", "06:45", 290, "1"),
        ("93505", "Purvanchal Intercity", "07:15", 310, "6"),
        ("93507", "Rapti Express", "09:15", 310, None),
        ("93509", "Gorakhpur Superfast", "11:40", 300, "2"),
        ("93511", "Terai Express", "14:00", 330, None),
        ("93513", "Evening Link", "17:25", 285, "6"),
        ("93515", "Night Purvanchal", "20:10", 315, "4"),
        ("93517", "Midnight Gorakh Mail", "23:30", 340, None),
    ],
    ("NDLS", "CNB"): [
        ("94301", "Kanpur Dawn Express", "06:00", 290, "3"),
        ("94303", "Ganga Superfast", "08:10", 330, None),
        ("94305", "Doab Express", "13:45", 340, "1"),
        ("94307", "Kanpur Evening Mail", "16:20", 310, None),
        ("94309", "Northern Fog Express", "20:30", 400, "2"),
        ("94311", "Kanpur Night Express", "22:40", 420, "4"),
        ("94313", "Late Sleeper", "23:20", 395, None),
    ],
    ("CNB", "PRYJ"): [
        ("95401", "Sangam Early", "03:15", 170, "7"),
        ("95403", "Triveni Link", "05:40", 180, None),
        ("95405", "Prayag Intercity", "06:30", 160, "4"),
        ("95407", "Magh Mela Express", "08:05", 190, None),
        ("95409", "Sangam Superfast", "10:20", 175, "2"),
        ("95411", "Doab Link", "13:10", 180, None),
        ("95413", "Evening Sangam", "17:45", 170, "4"),
        ("95415", "Night Triveni", "21:00", 185, None),
    ],
}

# Segments that end at an interchange carry the ARRIVAL platform there;
# segments that start at an interchange carry the DEPARTURE platform there.
INTERCHANGES = {"LKO", "CNB"}


def add_minutes(hhmm: str, minutes: int) -> tuple[str, int]:
    h, m = (int(x) for x in hhmm.split(":"))
    total = h * 60 + m + minutes
    return f"{(total // 60) % 24:02d}:{total % 60:02d}", total // (24 * 60)


def build() -> dict:
    trains = []
    for (frm, to), rows in SEGMENTS.items():
        for train_no, name, dep, duration, platform in rows:
            arr, offset = add_minutes(dep, duration)
            trains.append(
                {
                    "train_no": train_no,
                    "name": name,
                    "from_code": frm,
                    "to_code": to,
                    "dep": dep,
                    "arr": arr,
                    "arr_day_offset": offset,
                    "dep_platform": platform if frm in INTERCHANGES else None,
                    "arr_platform": platform if to in INTERCHANGES else None,
                }
            )
    return {
        "_note": "SAMPLE DATA for the Fog Mode demo. Invented trains and timings, not real schedules.",
        "stations": [
            {
                "code": c,
                "name": n,
                "transfer_min": a,
                "transfer_typical": b,
                "transfer_max": x,
                "platforms": DIRECTORY[c][6] or 0,
                "platforms_source": DIRECTORY[c][7],
                "lat": lat,
                "lng": lng,
                "name_hi": NAMES_HI[c],
                "access": access(LIFTS[c]),
                "facilities": facilities(*FACILITIES[c]),
            }
            for c, n, a, b, x, lat, lng in STATIONS
        ],
        "trains": trains,
    }


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(build(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")
