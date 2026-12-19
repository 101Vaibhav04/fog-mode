"""Traveller-facing text in English and Hindi.

Everything a traveller reads (the "why" lines, alert subjects and bodies, SMS) goes through `t(lang, key, ...)`.
The decision timeline and logs stay in English: they are for the people checking how Fog Mode decides.
"""

from __future__ import annotations

from typing import Any

LANGS = ("en", "hi")

M: dict[str, tuple[str, str]] = {
    # ---- headlines
    "head.ON_TRACK": ("Connection looks safe", "कनेक्शन सुरक्षित लग रहा है"),
    "head.WATCH": ("Watching: the delay is eating into your buffer", "नज़र रख रहे हैं: देरी आपका बचा समय खा रही है"),
    "head.AT_RISK": ("Connection at risk", "कनेक्शन ख़तरे में"),
    "head.LIKELY_MISSED": ("You will probably miss your connection", "आपकी अगली ट्रेन शायद छूट जाएगी"),
    "head.MISSED": ("Connection missed", "कनेक्शन छूट गया"),
    "head.CONNECTED": ("Connection made", "कनेक्शन मिल गया"),
    # ---- why: the first train
    "late.on_time": ("on time", "समय पर"),
    "late.min": ("{m} min late", "{m} मिनट देरी से"),
    "arrived": ("Train {train} reached {station} {late}.", "ट्रेन {train} {station} {late} पहुँची।"),
    "not_departed": (
        "Train {train} has not left yet; no delay reported so far.",
        "ट्रेन {train} अभी रवाना नहीं हुई है; अब तक कोई देरी नहीं बताई गई।",
    ),
    "no_data": (
        "No running status for train {train} yet. In fog we assume it is losing time (about {d} min so far).",
        "ट्रेन {train} की रनिंग स्टेटस अभी नहीं मिली। कोहरे में हम मानते हैं कि यह समय खो रही है "
        "(अब तक लगभग {d} मिनट)।",
    ),
    "conflict.even": (
        "Reports disagree ({x} vs {y} min late). Using {used} min until one is confirmed.",
        "रिपोर्टें मेल नहीं खातीं ({x} बनाम {y} मिनट देरी)। पुष्टि होने तक हम {used} मिनट मान रहे हैं।",
    ),
    "conflict.trust": (
        "Reports disagree ({s1}: {x} min, {s2}: {y} min late). The {s1} has been right {t1}% of the time lately "
        "and the {s2} {t2}%, so we use {used} min until one is confirmed.",
        "रिपोर्टें मेल नहीं खातीं ({s1}: {x} मिनट, {s2}: {y} मिनट देरी)। हाल में {s1} {t1}% बार सही रहा और "
        "{s2} {t2}% बार, इसलिए पुष्टि होने तक हम {used} मिनट मान रहे हैं।",
    ),
    "late_now": (
        "Train {train} is {d} min late (last update {age} min ago).",
        "ट्रेन {train} {d} मिनट देरी से चल रही है (आख़िरी अपडेट {age} मिनट पहले)।",
    ),
    "overdue": (
        "It was due at {due} and has not been reported as arrived, so it is at least {d} min late.",
        "इसे {due} बजे पहुँचना था और पहुँचने की कोई सूचना नहीं है, इसलिए यह कम से कम {d} मिनट देरी से है।",
    ),
    "blackout": (
        "No update for {age} min, so we assume the fog has added about {d} min more.",
        "{age} मिनट से कोई अपडेट नहीं, इसलिए हम मानते हैं कि कोहरे ने लगभग {d} मिनट और जोड़ दिए हैं।",
    ),
    "trend": (
        "The delay is growing (about {rate} min per hour), so we project {d} min more.",
        "देरी बढ़ रही है (लगभग {rate} मिनट प्रति घंटा), इसलिए हम {d} मिनट और जोड़ रहे हैं।",
    ),
    "fog": ("Fog forecast {where}: {label} ({vis}, {source}), {effect}.",
            "{where} कोहरे का पूर्वानुमान: {label} ({vis}, {source}), {effect}।"),
    "fog.where_time": ("near {station} around {time}", "{station} के पास लगभग {time} बजे"),
    "fog.where": ("near {station}", "{station} के पास"),
    "fog.vis": ("visibility about {m} m", "दृश्यता लगभग {m} मीटर"),
    "fog.novis": ("no visibility data", "दृश्यता का डेटा नहीं"),
    "fog.effect.dense": ("so we expect the delay to keep growing faster than usual",
                         "इसलिए हमें उम्मीद है कि देरी सामान्य से तेज़ बढ़ेगी"),
    "fog.effect.mist": ("so we expect delays to build about as usual", "इसलिए देरी लगभग सामान्य रूप से बढ़ने की उम्मीद है"),
    "fog.effect.clear": ("so we expect delays to build less than on a usual winter night",
                         "इसलिए सर्दियों की आम रात से कम देरी बढ़ने की उम्मीद है"),
    "fog.label.dense fog": ("dense fog", "घना कोहरा"),
    "fog.label.fog": ("fog", "कोहरा"),
    "fog.label.mist": ("mist", "धुंध"),
    "fog.label.clear": ("clear", "साफ़ मौसम"),
    "fog.source.Open-Meteo forecast": ("Open-Meteo forecast", "Open-Meteo पूर्वानुमान"),
    "fog.source.simulated (demo)": ("simulated (demo)", "सिम्युलेटेड (डेमो)"),
    "growth": (
        "On winter nights delays usually keep building, so we allow about {d} min more before arrival.",
        "सर्दियों की रातों में देरी अक्सर बढ़ती रहती है, इसलिए पहुँचने से पहले हम लगभग {d} मिनट और जोड़ रहे हैं।",
    ),
    "est_arrival": ("Estimated arrival at {station}: {time} (± {s} min).",
                    "{station} पर अनुमानित आगमन: {time} (± {s} मिनट)।"),
    # ---- why: the change
    "range": ("{lo}–{hi} min", "{lo}–{hi} मिनट"),
    "learned.one": (", based on 1 traveller report here", ", यहाँ 1 यात्री की रिपोर्ट पर आधारित"),
    "learned.many": (", based on {n} traveller reports here", ", यहाँ {n} यात्रियों की रिपोर्ट पर आधारित"),
    "pf.same": ("Both trains use platform {pf}, so changing takes about {m} min.",
                "दोनों ट्रेनें प्लेटफ़ॉर्म {pf} पर हैं, इसलिए बदलने में लगभग {m} मिनट लगेंगे।"),
    "pf.known": ("Platform {a} → {b} at {station}: about {m} min to change (range {rng}).",
                 "{station} पर प्लेटफ़ॉर्म {a} → {b}: बदलने में लगभग {m} मिनट (दायरा {rng})।"),
    "pf.unknown": (
        "Platforms not announced yet, so we allow about {m} min to change at {station} (range {rng}).",
        "प्लेटफ़ॉर्म अभी घोषित नहीं हुए, इसलिए {station} पर बदलने के लिए लगभग {m} मिनट मान रहे हैं (दायरा {rng})।",
    ),
    "mobility": ("Includes extra time for your '{profile}' profile (×{f}).",
                 "आपकी '{profile}' प्रोफ़ाइल के लिए अतिरिक्त समय शामिल है (×{f})।"),
    "mobility.normal": ("light bag", "हल्का सामान"),
    "mobility.luggage": ("heavy luggage", "भारी सामान"),
    "mobility.assisted": ("needs assistance", "सहायता चाहिए"),
    "assisted.early": (
        "Because you need assistance, we warn earlier (from {p}% risk, and up to {m} min before your connection), "
        "so there is time to arrange a wheelchair or battery car.",
        "आपको सहायता चाहिए, इसलिए हम पहले चेतावनी देते हैं ({p}% जोखिम से, और आपकी ट्रेन से {m} मिनट पहले तक), "
        "ताकि व्हीलचेयर या बैटरी कार का इंतज़ाम हो सके।",
    ),
    # ---- why: the connection
    "conn": ("Your connection {train} leaves at {time}", "आपकी अगली ट्रेन {train} {time} बजे छूटती है"),
    "conn.late": (" (it is reported late; we count only {d} min of that)",
                  " (इसके देरी से चलने की सूचना है; हम उसमें से सिर्फ़ {d} मिनट गिन रहे हैं)"),
    "buffer": ("{conn}. Buffer: about {m} min.", "{conn}। बचा हुआ समय: लगभग {m} मिनट।"),
    "chance": ("Chance of missing it: {p}%.", "छूटने की संभावना: {p}%।"),
    "held": (
        "Not alerting yet because the data is patchy. We will alert once a fresh update confirms it, "
        "or {m} min before your connection, whichever comes first.",
        "डेटा अधूरा है, इसलिए अभी अलर्ट नहीं भेज रहे। नया अपडेट पुष्टि करते ही, या आपकी ट्रेन से {m} मिनट "
        "पहले (जो पहले हो), अलर्ट भेजेंगे।",
    ),
    "patchy_warn": (
        "The data is patchy, but your connection leaves in {m} min, so we are warning you now.",
        "डेटा अधूरा है, पर आपकी ट्रेन {m} मिनट में छूटती है, इसलिए हम अभी चेतावनी दे रहे हैं।",
    ),
    "next": (
        "Next option: {train} {name} at {dep}, reaching {to} at {arr}, {later} ({p}% risk).",
        "अगला विकल्प: {train} {name} {dep} बजे, {to} {arr} बजे पहुँचेगी, {later} ({p}% जोखिम)।",
    ),
    "later.none": ("no later than planned", "योजना से देर नहीं"),
    "later.hm": ("{h} h {m} min later than planned", "योजना से {h} घंटे {m} मिनट देर"),
    "later.m": ("{m} min later than planned", "योजना से {m} मिनट देर"),
    "no_alt": ("No later train to {to} within {h} h.", "{h} घंटे के भीतर {to} के लिए कोई और ट्रेन नहीं।"),
    # ---- sources
    "source.station board": ("station board", "स्टेशन बोर्ड"),
    "source.crowd report": ("crowd report", "यात्रियों की रिपोर्ट"),
    "source.manual report": ("manual report", "हाथ से दी गई रिपोर्ट"),
    # ---- alert messages
    "subj.AT_RISK": ("Fog Mode: connection at risk ({pct}): {route}", "Fog Mode: कनेक्शन ख़तरे में ({pct}): {route}"),
    "subj.LIKELY_MISSED": ("Fog Mode: likely to miss your connection ({pct}): {route}",
                           "Fog Mode: अगली ट्रेन शायद छूटेगी ({pct}): {route}"),
    "subj.ALL_CLEAR": ("Fog Mode: all clear, your connection is back on track: {route}",
                       "Fog Mode: सब ठीक, आपका कनेक्शन फिर से सुरक्षित: {route}"),
    "subj.MISSED": ("Fog Mode: connection missed: {route}", "Fog Mode: कनेक्शन छूट गया: {route}"),
    "subj.CONNECTED": ("Fog Mode: you made it: {route}", "Fog Mode: आपको ट्रेन मिल गई: {route}"),
    "subj.SWITCHED": ("Fog Mode: now watching {route}", "Fog Mode: अब {route} पर नज़र"),
    "body.switched": (
        "Switched your connection from {old} ({old_dep}) to {new} {name} ({dep}, reaches {to} {arr}). "
        "We'll keep watching.",
        "आपकी अगली ट्रेन {old} ({old_dep}) से बदलकर {new} {name} ({dep}, {to} {arr} बजे) कर दी गई। "
        "हम नज़र रखते रहेंगे।",
    ),
    "body.dest_eta": ("If you make it, you reach {to} at {time}.", "ट्रेन मिल गई तो आप {to} {time} बजे पहुँचेंगे।"),
    "body.options": ("Your options:", "आपके विकल्प:"),
    "body.option": ("  • {train} {name}: departs {dep}{pf}, reaches {to} {arr} (+{later} min), risk {p}%",
                    "  • {train} {name}: {dep} बजे छूटेगी{pf}, {to} {arr} बजे (+{later} मिनट), जोखिम {p}%"),
    "body.pf": (" (pf {pf})", " (प्लेटफ़ॉर्म {pf})"),
    "body.actions": (
        "In the app: tap 'Switch to this train' to move your connection, or 'I made it' once you're on board.",
        "ऐप में: दूसरी ट्रेन चुनने के लिए 'इस ट्रेन पर जाएँ' दबाएँ, या ट्रेन में बैठने के बाद 'मुझे ट्रेन मिल गई' दबाएँ।",
    ),
    "body.demo": ("(Demo trip: simulated train updates.)", "(डेमो यात्रा: सिम्युलेटेड ट्रेन अपडेट।)"),
    "body.wake_subject": ("Wake-up: {subject}", "जागिए: {subject}"),
    "body.wake_note": ("(Held while you slept; first raised at {time}.)",
                       "(आपके सोते समय रोका गया; पहली बार {time} बजे उठा।)"),
    "body.access": ("Help at {station} ({note}):", "{station} पर सहायता ({note}):"),
    # ---- SMS (Hindi needs Unicode: two SMS segments, at most 134 characters)
    "sms.conn": ("{train} {time} at {st}", "{train} {time} {st}"),
    "sms.late": ("{train} ~{d} min late", "{train} ~{d} मिनट लेट"),
    "sms.next": (" Next: {train} {dep}, reaches {to} {arr}.", " अगली: {train} {dep}, {to} {arr}।"),
    "sms.AT_RISK": ("Fog Mode: connection at risk. {late}, {pct} chance to miss {conn}.{next} Open app to switch.",
                    "Fog Mode: कनेक्शन ख़तरे में। {late}, {conn} छूटने की संभावना {pct}।{next}"),
    "sms.LIKELY_MISSED": ("Fog Mode: you will probably miss {conn} ({pct}). {late}.{next} Open app to switch.",
                          "Fog Mode: {conn} शायद छूटेगी ({pct})। {late}।{next}"),
    "sms.ALL_CLEAR": ("Fog Mode: all clear. {late}, {conn} looks safe again ({pct} risk).",
                      "Fog Mode: सब ठीक। {late}, {conn} अब सुरक्षित ({pct} जोखिम)।"),
    "sms.MISSED": ("Fog Mode: connection {conn} missed.{next}", "Fog Mode: {conn} छूट गई।{next}"),
    "sms.CONNECTED": ("Fog Mode: you made {train} at {st}.{eta}", "Fog Mode: आपको {st} पर {train} मिल गई।{eta}"),
    "sms.eta": (" Reaching {to} {time}.", " {to} {time} बजे पहुँचेंगे।"),
    "sms.wake": ("Wake-up! ", "जागिए! "),
}

SMS_LIMIT = {"en": 160, "hi": 134}


def lang_or_default(lang: str | None) -> str:
    return lang if lang in LANGS else "en"


def t(lang: str | None, key: str, **kw: Any) -> str:
    en, hi = M[key]
    text = hi if lang_or_default(lang) == "hi" else en
    return text.format(**kw) if kw else text


def maybe(lang: str | None, key: str, fallback: str) -> str:
    """Translate a known value (a source name, a fog label), or keep it as it is."""
    return t(lang, key) if key in M else fallback


def station_name(station: Any, lang: str | None) -> str:
    return (getattr(station, "name_hi", None) or station.name) if lang_or_default(lang) == "hi" else station.name
