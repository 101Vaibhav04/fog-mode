/* Fog Mode web app: plain JS, no build step. Talks to /api (local dev server today, API Gateway later).
   Screens (hash routes): #/ journeys or landing · #/about · #/new[/demo|/live] · #/trip/<id>
   · #/check · #/fog · #/stations · #/station/<code> · #/help/missed · #/profile */
"use strict";

const API = (window.FOGMODE_API || "") + "/api";
const $ = (id) => document.getElementById(id);
const state = {
  catalog: null, stations: {}, trips: [], view: null, tripId: null, railradar: null,
  playTimer: null, liveTimer: null, tab: "chart", wiz: null, shareOpen: false,
  lang: localStorage.getItem("fogmode-lang") === "hi" ? "hi" : "en",
};

// ---- language ------------------------------------------------------------------------------------
// The server translates explanations and alerts; these are the interface labels.

const UI = {
  en: {
    nav_journeys: "Journeys", nav_how: "How it works", nav_compare: "Proof", new_journey: "Track a journey",
    sample_pill: "Sample data", lang_button: "हिन्दी", theme_to_dark: "Switch to dark theme", theme_to_light: "Switch to light theme",
    eyebrow: "For overnight trains in fog", hero_title: "Never miss your connection in the fog.",
    what_title: "What it does", ticket_kind: "two-train journey", board_head: "Lucknow Charbagh · arrivals & connections",
    board_aria: "Example arrivals board", board_caption: "Sample board · invented trains",
    board_ticker: "Your connection 93505 is at risk. Next option: 93507 Rapti Express at 09:15, platform 2.",
    hero_lead: "Two trains home and the first one is running late? Fog Mode watches its running status, works out the real chance you'll miss the change, and tells you early, with the next train you can take instead.",
    cta_demo: "Try a foggy night", cta_demo_note: "Runs on sample data", cta_live: "Track a real journey",
    f1_t: "Alerts worth waking up for", f1_d: "Patchy updates don't set off false alarms. You hear from us when the risk is real, early enough to act.",
    f2_t: "Knows how long the change takes", f2_d: "Platform changes, heavy bags and assisted travel all change the odds. Fog Mode allows for each, and learns from travellers.",
    f3_t: "Plan B, ready", f3_d: "Every alert lists the next trains to your destination. Switch to one with a single tap.",
    proof_title: "Tested on 400 simulated fog nights", proof_link: "See the full comparison",
    p1: "of missed connections warned in time", p1_vs: "vs 95.0% for a simple delay rule",
    p2: "false alarms", p2_vs: "vs 21.5% for the same rule", p3: "alert flip-flops per trip", p3_vs: "vs 0.46 for the same rule",
    how_title: "How it works", h1_t: "Add both trains", h1_d: "Your first train, and the connection you need to make.",
    h2_t: "We watch the first train", h2_d: "Fresh, stale and conflicting updates are weighed, along with the fog forecast at the change station.",
    h3_t: "You hear only what matters", h3_d: "An alert with the reason and your backup trains, or nothing at all.",
    also_title: "Built for real journeys", a1: "Sleep mode holds alerts until 90 min before your connection.", a2: "Alerts by SMS in 160 characters, in English or Hindi.",
    a3: "A family link shows your journey, never your number.", a4: "Works offline with the last known status.",
    journeys_title: "Your journeys", journeys_sub: "We'll tell you early if a connection is at risk.",
    empty_title: "No journeys yet", empty_d: "Add the two trains of your journey and Fog Mode will watch the connection for you.",
    demo: "Demo", live: "Live", chance: "chance of missing", change_at: (s) => `Change at ${s}`,
    step1: "Route", step2: "Trains", step3: "Alerts",
    w1_title: "Where are you going?", w1_sub: "Pick a route and the date of your first train.",
    kind_demo: "Try a foggy night", kind_demo_sub: "Simulated fog on sample trains. You control the clock; nothing is sent.",
    kind_live: "Track a real journey", kind_live_sub: "Runs on the real clock and checks every minute.",
    route: "Route", date: "Date of first train",
    real_t: "Use real trains", real_d: "Schedules and running status from RailRadar (crowdsourced, unofficial).",
    from_code: "From", via_code: "Change at", to_code: "To", codes_hint: "Station codes, e.g. NDLS, LKO, GKP.",
    rr_budget: (n, of) => `${n} of ${of} free requests left this month.`,
    rr_off: "Real trains are switched off on this server. Sample timetables are used instead.",
    next: "Continue", back: "Back",
    w2_title: "Pick your trains", w2_sub: "The gap at the change tells you how much room you have.",
    first_from: (s) => `First train from ${s}`,
    pick_first: "Pick your first train to see its connections.", no_conns: "No connections within 12 hours of this train.",
    no_trains: "No trains found for this route and date.", gap: (n) => `${n} min gap`,
    comfortable: "Comfortable", tight: "Tight", risky: "Risky", spare: (n) => `${n} min spare`,
    w3_title: "How should we alert you?", w3_sub: "You can change these later.",
    contact: "Send alerts to", contact_ph: "Email or phone number", contact_hint: "Optional. Leave empty to see alerts in the app only.",
    travelling: "Travelling with", mob_normal: "Light bag", mob_normal_sub: "A quick platform change",
    mob_luggage: "Heavy luggage", mob_luggage_sub: "Allows more time to change", mob_assisted: "Needs assistance",
    mob_assisted_sub: "Earlier alerts, more time, help at the station",
    sleep_t: "Sleep mode", sleep_d: "No messages until 90 min before your connection, unless it's urgent.",
    scenario: "Tonight's fog", summary: "Summary", start: "Start watching",
    s_route: "Route", s_trains: "Trains", s_alerts: "Alerts", app_only: "In the app only",
    all_journeys: "All journeys",
    sub_ON_TRACK: "Your connection looks safe. We'll stay quiet unless that changes.",
    sub_WATCH: "The first train is running late. We're keeping a close eye on it.",
    sub_AT_RISK: "You may miss the change. Your backup trains are listed below.",
    sub_LIKELY_MISSED: "You'll probably miss it. Think about a backup train now.",
    sub_MISSED: "The connection has gone. Here are the next trains to your destination.",
    sub_CONNECTED: "You made your connection. Have a good journey.",
    waiting: "Getting the first update…", chance_missing: "Chance of missing", arrives: (s) => `Arrives ${s}`,
    spare_time: "Spare time to change", reach: (c) => `Reach ${c}`, min: "min", outcome: "Outcome",
    missed: "Missed", made_it_short: "Made it", no_reports: "no reports yet", last_update: (n) => `updated ${n} min ago`,
    held_chip: "Alert on hold: patchy data", held_tip: "The risk is high but the data is too patchy to alert yet",
    low_conf: "Low confidence", alert_held: (t) => `Alert held until ${t}`, told_made_it: "You made it",
    change_took: (n) => `change took ${n} min`, made_it_btn: "I made my connection", change_ph: "Change took (min)",
    ask_title: "Did you make your connection?", ask_sub: "Your answer checks how honest our percentages are.",
    ask_yes: "Yes, I made it", ask_no: "No, I missed it", told_missed: "You told us you missed it",
    t_outcome: "Thanks! Your answer is counted on Our accuracy.",
    backups_title: (c) => `Backup trains to ${c}`, backups_sub: "If you miss the connection", switch: "Switch",
    later: (n) => `${n} min later`, why_title: "Why we think so", as_of: (t) => `as of ${t}`, sim_time: "simulated time",
    access_title: (s) => `Help at ${s}`, details: "Details", tab_chart: "Risk over time", tab_decisions: "Decisions",
    tab_updates: "Train updates", tab_learned: "What we've learned",
    messages: "Messages", messages_none: "Nothing sent yet. We stay quiet unless your connection is really at risk.",
    sent_to: (c) => `Sent to ${c}`, in_app: "Shown in the app only (no contact given)", full_msg: "Full message",
    settings: "Settings", sleep: "Sleep mode", wake: (t) => `We'll wake you at ${t}`,
    share: "Family link", share_d: "A read-only page with the journey and the risk. Never your contact details.",
    copy: "Copy", copied: "Link copied", stop: "Stop watching", stop_confirm: "Stop watching this journey and delete its history?",
    demo_title: "Demo controls", demo_badge: "Simulated night", step10: "+10 min", play: "Play", pause: "Pause",
    to_end: "To end", restart: "Restart", speed: "Speed", slow: "Slow", normal: "Normal", fast: "Fast",
    rel_now: "first train due now", rel_before: (n) => `${n} min before the first train is due`,
    rel_after: (n) => `${n} min after the first train was due`,
    live_title: "Report a delay", live_d: "Seen the delay on a station board or app? Add it and we'll recheck.",
    r_delay: "Delay (min)", r_source: "Source", r_arrived: (c) => `Arrived at ${c}`, r_submit: "Add report",
    real_note: "Running status from RailRadar (crowdsourced, unofficial).",
    t_created: "Watching your connection", t_switched: "Switched to the backup train", t_made_it: "Thanks! That helps the next traveller.",
    t_report: "Report added", t_stopped: "Stopped watching",
    fog_dense_fog: "Dense fog", fog_fog: "Fog", fog_mist: "Mist", fog_clear: "Clear",
    offline: (t) => `You're offline. Showing the last update saved on this device${t ? ` (${t})` : ""}.`,
  },
  hi: {
    nav_journeys: "यात्राएँ", nav_how: "कैसे काम करता है", nav_compare: "प्रमाण", new_journey: "यात्रा जोड़ें",
    sample_pill: "नमूना डेटा", lang_button: "English", theme_to_dark: "डार्क थीम पर जाएँ", theme_to_light: "लाइट थीम पर जाएँ",
    eyebrow: "कोहरे में रात की ट्रेनों के लिए", hero_title: "कोहरे में अगली ट्रेन अब नहीं छूटेगी।",
    what_title: "यह क्या करता है", ticket_kind: "दो ट्रेनों की यात्रा", board_head: "लखनऊ चारबाग · आगमन और कनेक्शन",
    board_aria: "आगमन बोर्ड का उदाहरण", board_caption: "नमूना बोर्ड · काल्पनिक ट्रेनें",
    board_ticker: "आपकी अगली ट्रेन 93505 ख़तरे में है। अगला विकल्प: 93507 राप्ती एक्सप्रेस, 09:15, प्लेटफ़ॉर्म 2।",
    hero_lead: "घर के लिए दो ट्रेनें, और पहली देरी से चल रही है? Fog Mode उसकी रनिंग स्टेटस देखता है, ट्रेन बदलने से चूकने की असली संभावना निकालता है, और समय रहते बताता है, साथ में अगली ट्रेन भी।",
    cta_demo: "कोहरे वाली रात आज़माएँ", cta_demo_note: "नमूना डेटा पर चलता है", cta_live: "असली यात्रा पर नज़र रखें",
    f1_t: "सिर्फ़ ज़रूरी अलर्ट", f1_d: "अधूरे अपडेट पर झूठे अलर्ट नहीं। ख़तरा असली हो तभी, और समय रहते, हम बताते हैं।",
    f2_t: "ट्रेन बदलने का असली समय", f2_d: "प्लेटफ़ॉर्म बदलना, भारी सामान, सहायता की ज़रूरत: Fog Mode सबका हिसाब रखता है, और यात्रियों से सीखता है।",
    f3_t: "दूसरा विकल्प तैयार", f3_d: "हर अलर्ट में आपकी मंज़िल की अगली ट्रेनें होती हैं। एक टैप में बदलें।",
    proof_title: "कोहरे की 400 सिम्युलेटेड रातों पर परखा गया", proof_link: "पूरी तुलना देखें",
    p1: "छूटे कनेक्शन की चेतावनी समय पर", p1_vs: "साधारण देरी नियम से 95.0%", p2: "झूठे अलर्ट", p2_vs: "उसी नियम से 21.5%",
    p3: "हर यात्रा में अलर्ट का पलटना", p3_vs: "उसी नियम से 0.46",
    how_title: "कैसे काम करता है", h1_t: "दोनों ट्रेनें जोड़ें", h1_d: "आपकी पहली ट्रेन, और वह ट्रेन जो पकड़नी है।",
    h2_t: "हम पहली ट्रेन पर नज़र रखते हैं", h2_d: "नए, पुराने और आपस में न मिलने वाले अपडेट तौले जाते हैं, साथ में बदलने वाले स्टेशन पर कोहरे का पूर्वानुमान।",
    h3_t: "सिर्फ़ काम की बात", h3_d: "वजह और दूसरी ट्रेनों के साथ एक अलर्ट, या कुछ भी नहीं।",
    also_title: "असली यात्राओं के लिए", a1: "स्लीप मोड: कनेक्शन से 90 मिनट पहले तक अलर्ट रुके रहते हैं।", a2: "160 अक्षरों में SMS अलर्ट, हिन्दी या अंग्रेज़ी में।",
    a3: "परिवार के लिए लिंक: आपकी यात्रा दिखती है, नंबर कभी नहीं।", a4: "बिना नेटवर्क के भी आख़िरी स्टेटस दिखता है।",
    journeys_title: "आपकी यात्राएँ", journeys_sub: "कनेक्शन ख़तरे में हो तो हम पहले ही बता देंगे।",
    empty_title: "अभी कोई यात्रा नहीं", empty_d: "अपनी यात्रा की दोनों ट्रेनें जोड़ें, Fog Mode कनेक्शन पर नज़र रखेगा।",
    demo: "डेमो", live: "लाइव", chance: "छूटने की संभावना", change_at: (s) => `${s} पर बदलें`,
    step1: "रूट", step2: "ट्रेनें", step3: "अलर्ट",
    w1_title: "आप कहाँ जा रहे हैं?", w1_sub: "रूट और पहली ट्रेन की तारीख़ चुनें।",
    kind_demo: "कोहरे वाली रात आज़माएँ", kind_demo_sub: "नमूना ट्रेनों पर सिम्युलेटेड कोहरा। घड़ी आपके हाथ में; कुछ भेजा नहीं जाता।",
    kind_live: "असली यात्रा पर नज़र रखें", kind_live_sub: "असली समय पर चलता है और हर मिनट जाँचता है।",
    route: "रूट", date: "पहली ट्रेन की तारीख़",
    real_t: "असली ट्रेनें", real_d: "RailRadar से समय-सारणी और रनिंग स्टेटस (यात्रियों से मिली, अनौपचारिक)।",
    from_code: "कहाँ से", via_code: "कहाँ बदलेंगे", to_code: "कहाँ तक", codes_hint: "स्टेशन कोड, जैसे NDLS, LKO, GKP।",
    rr_budget: (n, of) => `इस महीने ${of} में से ${n} मुफ़्त अनुरोध बाक़ी।`,
    rr_off: "इस सर्वर पर असली ट्रेनें बंद हैं। नमूना समय-सारणी इस्तेमाल होगी।",
    next: "आगे", back: "पीछे",
    w2_title: "अपनी ट्रेनें चुनें", w2_sub: "बदलने के समय का अंतर बताता है कि आपके पास कितनी गुंजाइश है।",
    first_from: (s) => `${s} से पहली ट्रेन`, pick_first: "कनेक्शन देखने के लिए पहली ट्रेन चुनें।",
    no_conns: "इस ट्रेन के 12 घंटे के भीतर कोई कनेक्शन नहीं।", no_trains: "इस रूट और तारीख़ पर कोई ट्रेन नहीं मिली।",
    gap: (n) => `${n} मिनट का अंतर`, comfortable: "आराम से", tight: "कम समय", risky: "जोखिम", spare: (n) => `${n} मिनट बचे`,
    w3_title: "आपको अलर्ट कैसे भेजें?", w3_sub: "आप इन्हें बाद में बदल सकते हैं।",
    contact: "अलर्ट यहाँ भेजें", contact_ph: "ईमेल या फ़ोन नंबर", contact_hint: "वैकल्पिक। ख़ाली छोड़ें तो अलर्ट सिर्फ़ ऐप में दिखेंगे।",
    travelling: "साथ में", mob_normal: "हल्का सामान", mob_normal_sub: "जल्दी प्लेटफ़ॉर्म बदल लेंगे",
    mob_luggage: "भारी सामान", mob_luggage_sub: "बदलने के लिए ज़्यादा समय", mob_assisted: "सहायता चाहिए",
    mob_assisted_sub: "पहले अलर्ट, ज़्यादा समय, स्टेशन पर मदद",
    sleep_t: "स्लीप मोड", sleep_d: "कनेक्शन से 90 मिनट पहले तक कोई संदेश नहीं, जब तक बहुत ज़रूरी न हो।",
    scenario: "आज रात का कोहरा", summary: "सारांश", start: "नज़र रखना शुरू करें",
    s_route: "रूट", s_trains: "ट्रेनें", s_alerts: "अलर्ट", app_only: "सिर्फ़ ऐप में",
    all_journeys: "सभी यात्राएँ",
    sub_ON_TRACK: "आपका कनेक्शन सुरक्षित लग रहा है। कुछ बदला तो ही हम बताएँगे।",
    sub_WATCH: "पहली ट्रेन देरी से चल रही है। हम उस पर क़रीब से नज़र रख रहे हैं।",
    sub_AT_RISK: "ट्रेन बदलने से चूक सकते हैं। दूसरी ट्रेनें नीचे दी हैं।",
    sub_LIKELY_MISSED: "शायद कनेक्शन छूट जाएगा। अभी दूसरी ट्रेन के बारे में सोचें।",
    sub_MISSED: "कनेक्शन छूट गया। आपकी मंज़िल की अगली ट्रेनें ये हैं।",
    sub_CONNECTED: "आपको अगली ट्रेन मिल गई। यात्रा शुभ हो।",
    waiting: "पहले अपडेट का इंतज़ार…", chance_missing: "छूटने की संभावना", arrives: (s) => `${s} पहुँचेगी`,
    spare_time: "बदलने के लिए बचा समय", reach: (c) => `${c} पहुँचें`, min: "मिनट", outcome: "नतीजा",
    missed: "छूट गई", made_it_short: "मिल गई", no_reports: "अभी कोई रिपोर्ट नहीं", last_update: (n) => `${n} मिनट पहले अपडेट`,
    held_chip: "अलर्ट रुका: डेटा अधूरा", held_tip: "जोखिम ज़्यादा है, पर डेटा अधूरा है, इसलिए अलर्ट रुका है",
    low_conf: "कम भरोसा", alert_held: (t) => `अलर्ट ${t} तक रुका`, told_made_it: "आपको ट्रेन मिल गई",
    change_took: (n) => `बदलने में ${n} मिनट`, made_it_btn: "मुझे ट्रेन मिल गई", change_ph: "बदलने में (मिनट)",
    ask_title: "क्या आपको कनेक्शन मिला?", ask_sub: "आपका जवाब जाँचता है कि हमारे प्रतिशत कितने सही हैं।",
    ask_yes: "हाँ, मिल गई", ask_no: "नहीं, छूट गई", told_missed: "आपने बताया कि ट्रेन छूट गई",
    t_outcome: "धन्यवाद! आपका जवाब \"हमारी सटीकता\" में गिना गया।",
    backups_title: (c) => `${c} के लिए दूसरी ट्रेनें`, backups_sub: "अगर कनेक्शन छूट जाए", switch: "बदलें",
    later: (n) => `${n} मिनट बाद`, why_title: "हम ऐसा क्यों सोचते हैं", as_of: (t) => `${t} तक`, sim_time: "सिम्युलेटेड समय",
    access_title: (s) => `${s} पर सहायता`, details: "विवरण", tab_chart: "समय के साथ जोखिम", tab_decisions: "फ़ैसले",
    tab_updates: "ट्रेन अपडेट", tab_learned: "हमने क्या सीखा",
    messages: "संदेश", messages_none: "अभी कुछ नहीं भेजा। कनेक्शन सच में ख़तरे में हो तभी हम बताते हैं।",
    sent_to: (c) => `${c} पर भेजा`, in_app: "सिर्फ़ ऐप में (कोई संपर्क नहीं दिया)", full_msg: "पूरा संदेश",
    settings: "सेटिंग्स", sleep: "स्लीप मोड", wake: (t) => `हम ${t} पर जगाएँगे`,
    share: "परिवार के लिए लिंक", share_d: "सिर्फ़ देखने वाला पेज: यात्रा और जोखिम। आपकी संपर्क जानकारी कभी नहीं।",
    copy: "कॉपी", copied: "लिंक कॉपी हुआ", stop: "नज़र रखना बंद करें", stop_confirm: "इस यात्रा पर नज़र रखना बंद करें और इतिहास मिटाएँ?",
    demo_title: "डेमो नियंत्रण", demo_badge: "सिम्युलेटेड रात", step10: "+10 मिनट", play: "चलाएँ", pause: "रोकें",
    to_end: "अंत तक", restart: "फिर से", speed: "गति", slow: "धीमी", normal: "सामान्य", fast: "तेज़",
    rel_now: "पहली ट्रेन अभी आनी है", rel_before: (n) => `पहली ट्रेन आने से ${n} मिनट पहले`,
    rel_after: (n) => `पहली ट्रेन के तय समय के ${n} मिनट बाद`,
    live_title: "देरी बताएँ", live_d: "स्टेशन बोर्ड या ऐप पर देरी दिखी? जोड़ें, हम फिर से जाँचेंगे।",
    r_delay: "देरी (मिनट)", r_source: "स्रोत", r_arrived: (c) => `${c} पहुँच गई`, r_submit: "रिपोर्ट जोड़ें",
    real_note: "रनिंग स्टेटस RailRadar से (यात्रियों से मिली, अनौपचारिक)।",
    t_created: "कनेक्शन पर नज़र रखी जा रही है", t_switched: "दूसरी ट्रेन पर बदल दिया", t_made_it: "धन्यवाद! इससे अगले यात्री को मदद मिलेगी।",
    t_report: "रिपोर्ट जुड़ गई", t_stopped: "नज़र रखना बंद",
    fog_dense_fog: "घना कोहरा", fog_fog: "कोहरा", fog_mist: "धुंध", fog_clear: "साफ़ मौसम",
    offline: (t) => `आप ऑफ़लाइन हैं। इस डिवाइस पर सहेजा आख़िरी अपडेट दिख रहा है${t ? ` (${t})` : ""}।`,
  },
};
UI.en.conn_from = (a, b) => `Connection from ${a} to ${b}`;
UI.hi.conn_from = (a, b) => `${a} से ${b} की अगली ट्रेन`;

const STATE_LABEL = {
  en: { ON_TRACK: "On track", WATCH: "Watching", AT_RISK: "At risk", LIKELY_MISSED: "Likely missed", MISSED: "Missed", CONNECTED: "Connected" },
  hi: { ON_TRACK: "ठीक है", WATCH: "नज़र में", AT_RISK: "ख़तरे में", LIKELY_MISSED: "शायद छूटेगी", MISSED: "छूट गई", CONNECTED: "मिल गई" },
};
const HEADLINE_HI = {
  ON_TRACK: "कनेक्शन सुरक्षित लग रहा है", WATCH: "देरी पर नज़र", AT_RISK: "कनेक्शन ख़तरे में",
  LIKELY_MISSED: "कनेक्शन शायद छूटेगा", MISSED: "कनेक्शन छूट गया", CONNECTED: "कनेक्शन मिल गया",
};
const STATE_ICON = { ON_TRACK: "check-circle", WATCH: "eye", AT_RISK: "alert", LIKELY_MISSED: "x-circle", MISSED: "x-circle", CONNECTED: "check-circle" };
const KIND_STATE = { AT_RISK: "AT_RISK", LIKELY_MISSED: "LIKELY_MISSED", ALL_CLEAR: "ON_TRACK", MISSED: "MISSED", CONNECTED: "CONNECTED", SWITCHED: "ON_TRACK" };

function L(key, ...args) {
  const v = UI[state.lang][key] ?? UI.en[key];
  return typeof v === "function" ? v(...args) : v;
}

// ---- helpers --------------------------------------------------------------------------------

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const icon = (name, cls = "") => `<svg class="icon ${cls}" aria-hidden="true"><use href="icons.svg#${name}"/></svg>`;
const hhmm = (iso) => (iso ? iso.slice(11, 16) : "–");
const pct = (p) => (p == null ? "–" : `${Math.round(p * 100)}`);
const minsBetween = (a, b) => (new Date(b) - new Date(a)) / 60000;
const duration = (a, b) => { const m = Math.round(minsBetween(a, b)); return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`; };
const stationName = (code) => {
  const s = state.stations[code];
  if (!s) return code;
  return state.lang === "hi" && s.name_hi ? s.name_hi : s.name;
};
// Real-train journeys can use any of India's stations: fetch their names (en/hi) from the directory once.
async function ensureStations(codes) {
  const missing = [...new Set(codes.filter((c) => c && !state.stations[c]))];
  await Promise.all(missing.map((c) => api(`/stations/${encodeURIComponent(c)}`)
    .then((v) => { state.stations[c] = v.station; }).catch(() => undefined)));
}
const platformsText = (s) => (s && s.platforms ? L("st_platforms", s.platforms, s.platforms_source) : "");
const niceDate = (iso) => {
  const d = new Date(`${iso}T00:00:00`);
  return Number.isNaN(+d) ? iso : d.toLocaleDateString(state.lang === "hi" ? "hi-IN" : "en-IN", { weekday: "short", day: "numeric", month: "short" });
};

function badge(st) {
  return `<span class="badge st-${esc(st)}"><span class="lamp"></span>${esc(STATE_LABEL[state.lang][st] || st)}</span>`;
}

function signal(st) {
  const cls = { ON_TRACK: "g", CONNECTED: "g", WATCH: "a", AT_RISK: "a blink", LIKELY_MISSED: "r", MISSED: "r" }[st] || "";
  return `<span class="signal ${cls}" role="img" aria-label="${esc(STATE_LABEL[state.lang][st] || st)}"><i class="r"></i><i class="a"></i><i class="g"></i></span>`;
}

function toast(msg, kind = "") {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.innerHTML = `${icon(kind === "error" ? "alert" : "check")}<span>${esc(msg)}</span>`;
  $("toasts").appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

// Each journey has a secret key that only this browser holds; the server needs it to open the journey.
const KEYS_KEY = "fogmode-keys";
function tripKeys() {
  try { return JSON.parse(localStorage.getItem(KEYS_KEY) || "{}") || {}; } catch (_) { return {}; }
}
function saveTripKeys(keys) { localStorage.setItem(KEYS_KEY, JSON.stringify(keys)); }

async function api(path, opts = {}) {
  const keys = tripKeys();
  const headers = { "Content-Type": "application/json" };
  const one = path.match(/^\/trips\/([A-Za-z0-9]+)/);
  if (one && keys[one[1]]) headers["X-Trip-Key"] = keys[one[1]];
  if (/^\/trips(\?|$)/.test(path)) headers["X-Trip-Keys"] = Object.entries(keys).map(([id, k]) => `${id}:${k}`).join(",");
  const res = await fetch(API + path, {
    ...opts,
    headers,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = res.status === 204 ? null : await res.json();
  if (!res.ok) throw new Error((data && data.error) || `HTTP ${res.status}`);
  if (data && data.owner_key && data.trip) { keys[data.trip.trip_id] = data.owner_key; saveTripKeys(keys); }
  if (one && opts.method === "DELETE" && path === `/trips/${one[1]}`) { delete keys[one[1]]; saveTripKeys(keys); }
  if (!opts.method || opts.method === "GET") showOffline(res.headers.get("X-Fogmode-Offline"));
  return data;
}

// ---- offline (a train in fog rarely has signal) ------------------------------------------------

function showOffline(savedAt) {
  const el = $("offline-banner");
  el.hidden = !savedAt && navigator.onLine;
  if (!el.hidden) {
    const when = savedAt && !Number.isNaN(Date.parse(savedAt)) ? new Date(savedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : null;
    el.innerHTML = `${icon("wifi-off")}${esc(L("offline", when))}`;
  }
}
window.addEventListener("offline", () => showOffline(null));
window.addEventListener("online", () => { showOffline(null); route(); });
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("sw.js").catch(() => undefined));
}

// ---- shell + router ------------------------------------------------------------------------------

function applyLang() {
  document.documentElement.lang = state.lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = L(el.dataset.i18n); });
  const btn = $("lang-toggle");
  btn.querySelector("span").textContent = L("lang_button");
  btn.lang = state.lang === "hi" ? "en" : "hi";
  showTheme();
}

// The theme button shows where it goes: a moon in light mode, a sun in dark mode.
function showTheme() {
  const btn = $("theme-toggle");
  if (!btn || !window.fogTheme) return;
  const dark = window.fogTheme.current() === "dark";
  const label = L(dark ? "theme_to_light" : "theme_to_dark");
  btn.setAttribute("aria-label", label);
  btn.title = label;
  btn.querySelector("use").setAttribute("href", `icons.svg#${dark ? "sun" : "moon"}`);
}

async function toggleLang() {
  state.lang = state.lang === "hi" ? "en" : "hi";
  localStorage.setItem("fogmode-lang", state.lang);
  applyLang();
  if (state.tripId && location.hash.startsWith("#/trip/")) {
    try { state.view = await api(`/trips/${state.tripId}/settings`, { method: "POST", body: { lang: state.lang } }); } catch (_) { /* keep */ }
  }
  route();
}

function stopTimers() {
  stopPlay();
  clearInterval(state.liveTimer);
  state.liveTimer = null;
}

async function route() {
  const h = location.hash || "#/";
  const section = h === "#/" || h.startsWith("#/trip") ? "home" : h.startsWith("#/station") ? "stations" : h.slice(2).split("/")[0];
  document.querySelectorAll("[data-nav]").forEach((a) => {
    a.classList.toggle("active", a.dataset.nav === section);
    if (a.dataset.nav === section) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  $("new-btn").hidden = h.startsWith("#/new");
  $("help-menu").open = false;
  const trip = h.match(/^#\/trip\/([\w-]+)/);
  const stn = h.match(/^#\/station\/([A-Za-z]+)/);
  if (!trip) { stopTimers(); state.tripId = null; state.view = null; }
  try {
    if (trip) return await showTripPage(trip[1]);
    if (h.startsWith("#/new")) return renderWizard(h.split("/")[2] || null);
    if (h === "#/about") return renderLanding(false);
    if (h === "#/check") return await renderCheck();
    if (h === "#/fog") return await renderFog();
    if (h === "#/stations") return renderStations();
    if (stn) return await renderStation(stn[1].toUpperCase());
    if (h === "#/help/missed") return await renderMissed();
    if (h === "#/profile") return renderProfile();
    return await renderHome();
  } catch (err) {
    $("view").innerHTML = `<div class="card empty-state">${icon("alert")}<h2>Something went wrong</h2><p>${esc(err.message)}</p><a class="btn" href="#/">${esc(L("all_journeys"))}</a></div>`;
  }
}

async function init() {
  state.catalog = await api("/catalog");
  state.catalog.stations.forEach((s) => { state.stations[s.code] = s; });
  $("lang-toggle").addEventListener("click", toggleLang);
  if (window.fogTheme) {
    $("theme-toggle").addEventListener("click", () => window.fogTheme.toggle());
    window.fogTheme.onChange(showTheme);
  } else $("theme-toggle").hidden = true;
  // Help menu: close it when clicking elsewhere or pressing Escape.
  document.addEventListener("click", (e) => { const m = $("help-menu"); if (m.open && !m.contains(e.target)) m.open = false; });
  document.addEventListener("keydown", (e) => {
    const m = $("help-menu");
    if (e.key === "Escape" && m.open) { m.open = false; m.querySelector("summary").focus(); }
  });
  $("view").addEventListener("click", onClick);
  $("view").addEventListener("change", onChange);
  $("view").addEventListener("input", onInput);
  $("view").addEventListener("submit", onSubmit);
  window.addEventListener("hashchange", () => { route(); window.scrollTo(0, 0); });
  window.addEventListener("resize", () => { if (state.view && state.tab === "chart") renderChart(state.view); });
  applyLang();
  api("/railradar").then((rr) => { state.railradar = rr; }).catch(() => { state.railradar = { enabled: false }; });
  await route();
}

// ---- landing + home ------------------------------------------------------------------------------

function boardHtml() {
  // An illustrative arrivals board using the sample trains from the demo.
  const rows = [
    ["92411", "FOGLINE EXPRESS", "NDLS", "06:20", `<span class="late">07:05</span>`, `<span class="late">LATE 45</span>`, ""],
    ["93505", "PURVANCHAL INTERCITY", "GKP", "07:15", "07:15", `<span class="st risk">AT RISK 71%</span>`, ""],
    ["93507", "RAPTI EXPRESS", "GKP", "09:15", "09:15", `<span class="st ok">BACKUP</span>`, ""],
    ["93509", "GORAKHPUR SUPERFAST", "GKP", "11:40", "11:40", `<span class="st">ON TIME</span>`, ""],
  ];
  return `
    <div class="board" aria-label="${esc(L("board_aria"))}">
      <div class="fog" aria-hidden="true"><span></span><span></span><span></span></div>
      <div class="board-head"><span>${esc(L("board_head"))}</span><span class="clock-sm">04:40</span></div>
      <div class="board-row cols"><span>TRAIN</span><span>NAME</span><span class="h-sm">SCH</span><span class="h-sm">EXP</span><span class="st">STATUS</span></div>
      ${rows.map((r) => `<div class="board-row"><span>${r[0]}</span><span class="nm">${r[1]}</span><span class="h-sm">${r[3]}</span><span class="h-sm">${r[4]}</span><span class="st">${r[5]}</span></div>`).join("")}
      <div class="board-ticker"><b>FOG MODE ▸</b> ${esc(L("board_ticker"))}</div>
    </div>
    <div class="board-caption">${esc(L("board_caption"))}</div>`;
}

// "Try a foggy night", with a small second line saying it runs on sample data.
function demoLabel() {
  return `<span class="btn-text"><span>${esc(L("cta_demo"))}</span><small>${esc(L("cta_demo_note"))}</small></span>`;
}

function landingHtml(full) {
  return `
    <section class="hero">
      <div>
        <span class="kicker">${esc(L("eyebrow"))}</span>
        <h1>${esc(L("hero_title"))}</h1>
        <p class="lead">${esc(L("hero_lead"))}</p>
        <div class="cta">
          <a class="btn btn-primary btn-lg btn-stack" href="#/new/demo" title="${esc(state.catalog?.data_note || "")}">${demoLabel()}${icon("arrow-right")}</a>
          <a class="btn btn-lg" href="#/new/live">${esc(L("cta_live"))}</a>
        </div>
      </div>
      <div>${boardHtml()}</div>
    </section>
    <section class="section">
      <div class="section-title"><h2>${esc(L("what_title"))}</h2></div>
      <div class="ruled">${["f1", "f2", "f3"].map((k, i) => `
        <div><span class="no">0${i + 1}</span><h3>${esc(L(`${k}_t`))}</h3><p>${esc(L(`${k}_d`))}</p></div>`).join("")}</div>
    </section>
    <section class="section">
      <div class="section-title"><h2>${esc(L("proof_title"))}</h2><a href="compare.html">${esc(L("proof_link"))} →</a></div>
      <div class="ruled proof">
        <div><div class="big">99.3%</div><div class="lbl">${esc(L("p1"))}</div><div class="vs">${esc(L("p1_vs"))}</div></div>
        <div><div class="big">16.9%</div><div class="lbl">${esc(L("p2"))}</div><div class="vs">${esc(L("p2_vs"))}</div></div>
        <div><div class="big">0.08</div><div class="lbl">${esc(L("p3"))}</div><div class="vs">${esc(L("p3_vs"))}</div></div>
      </div>
    </section>
    <section class="section">
      <div class="section-title"><h2>${esc(L("how_title"))}</h2></div>
      <ol class="steps">${["h1", "h2", "h3"].map((k, i) => `<li><span class="n">${i + 1}</span><div><h3>${esc(L(`${k}_t`))}</h3><p>${esc(L(`${k}_d`))}</p></div></li>`).join("")}</ol>
    </section>
    ${full ? `<section class="section">
      <div class="section-title"><h2>${esc(L("also_title"))}</h2></div>
      <div class="also">${[["moon", "a1"], ["message", "a2"], ["users", "a3"], ["wifi-off", "a4"]].map(([ic, k]) =>
        `<div>${icon(ic)}<span>${esc(L(k))}</span></div>`).join("")}</div>
    </section>` : ""}`;
}

function renderLanding(full = true) {
  $("view").innerHTML = landingHtml(full || location.hash === "#/about");
}

async function renderHome() {
  state.trips = await api("/trips");
  if (!state.trips.length) { renderLanding(true); return; }
  const next = nextTrip(state.trips);
  const rest = state.trips.filter((t) => t !== next);
  $("view").innerHTML = `
    <div class="page-head">
      <div><h1>${esc(L("journeys_title"))}</h1><p>${esc(L("journeys_sub"))}</p></div>
      <div class="row">
        <a class="btn btn-stack" href="#/new/demo" title="${esc(state.catalog?.data_note || "")}">${icon("sparkles")}${demoLabel()}</a>
      </div>
    </div>
    ${next ? nextTripHtml(next) : ""}
    <div class="quick-links">
      <a href="#/check">${icon("shield")}<span><strong>${esc(L("nav_check"))}</strong>${esc(L("q_check"))}</span>${icon("chevron-right")}</a>
      <a href="#/fog">${icon("fog")}<span><strong>${esc(L("nav_fog"))}</strong>${esc(L("q_fog"))}</span>${icon("chevron-right")}</a>
      <a href="#/help/missed">${icon("lifebuoy")}<span><strong>${esc(L("foot_missed"))}</strong>${esc(L("q_missed"))}</span>${icon("chevron-right")}</a>
    </div>
    ${rest.length ? `<div class="section-title sm"><h2>${esc(next ? L("other_journeys") : L("journeys_title"))}</h2></div>
    <div class="journey-grid">${rest.map(journeyCard).join("")}</div>` : ""}`;
}

const TERMINAL = new Set(["MISSED", "CONNECTED"]);

function nextTrip(trips) {
  // The journey to show first: still being watched, live before demo, soonest first.
  const open = trips.filter((t) => !TERMINAL.has(t.state));
  open.sort((a, b) => (a.mode === b.mode ? 0 : a.mode === "live" ? -1 : 1) || a.date.localeCompare(b.date));
  return open[0] || null;
}

function nextTripHtml(t) {
  const [from, via, to] = t.route.split(" → ");
  return `
    <button class="next-trip st-${esc(t.state)}" data-action="open" data-id="${esc(t.trip_id)}">
      <span class="nt-signal">${signal(t.state)}</span>
      <span class="nt-main">
        <span class="t-kind">${esc(L("next_journey"))} · ${esc(L(t.mode))} · ${esc(niceDate(t.date))}</span>
        <span class="nt-route">${esc(stationName(from))} ${icon("arrow-right")} ${esc(stationName(to))}</span>
        <span class="t-via">${esc(L("change_at", stationName(via)))} · <span class="mono">${esc(t.trains.replace(" + ", " → "))}</span></span>
      </span>
      <span class="nt-risk"><span class="t-pct">${pct(t.p_miss)}%<small>${esc(L("chance"))}</small></span>${badge(t.state)}</span>
      <span class="nt-open">${esc(L("open_journey"))}${icon("arrow-right")}</span>
    </button>`;
}

function journeyCard(t) {
  const [from, via, to] = t.route.split(" → ");
  const terminal = t.state === "MISSED" || t.state === "CONNECTED";
  return `
    <button class="ticket st-${esc(t.state)}" data-action="open" data-id="${esc(t.trip_id)}">
      <div class="t-main">
        <span class="t-kind">${esc(L(t.mode))} · ${esc(L("ticket_kind"))}</span>
        <span class="t-route">${esc(stationName(from))} ${icon("arrow-right")} ${esc(stationName(to))}</span>
        <span class="t-via">${esc(L("change_at", stationName(via)))}</span>
        <span class="t-trains">${esc(t.trains.replace(" + ", " → "))}</span>
      </div>
      <div class="t-stub">
        <span class="t-date">${esc(niceDate(t.date))}</span>
        ${terminal ? badge(t.state) : `<span class="t-pct">${pct(t.p_miss)}%<small>${esc(L("chance"))}</small></span>${badge(t.state)}`}
      </div>
    </button>`;
}

// ---- new journey wizard ------------------------------------------------------------------------------

function newWizard(kind) {
  const lko = state.catalog.corridors.findIndex((c) => c.via === "LKO");
  const p = profile();
  return {
    step: 1, mode: kind === "live" ? "live" : "demo", corridor: lko >= 0 ? lko : 0, real: false,
    from: "", via: "", to: "", date: new Date(Date.now() + 86400000).toISOString().slice(0, 10),
    trains: null, conns: null, leg1: null, leg2: null, loading: false, error: "",
    mobility: p.mobility, contact: p.contact, sleep: p.sleep, scenario: "creeping_delay",
  };
}

function wizRoute(w) {
  if (w.real) return { from: w.from.trim().toUpperCase(), via: w.via.trim().toUpperCase(), to: w.to.trim().toUpperCase(), source: "railradar" };
  return state.catalog.corridors[w.corridor];
}
const srcParam = (c) => (c.source ? `&source=${c.source}` : "");

function renderWizard(kind) {
  if (!state.wiz || kind !== null) state.wiz = newWizard(kind);
  if (kind !== null) { history.replaceState(null, "", "#/new"); }
  const w = state.wiz;
  const steps = [L("step1"), L("step2"), L("step3")];
  const body = w.step === 1 ? wizStep1(w) : w.step === 2 ? wizStep2(w) : wizStep3(w);
  $("view").innerHTML = `
    <div class="wizard">
      <a class="back" href="#/">${icon("arrow-left")}${esc(L("all_journeys"))}</a>
      <ol class="stepper">${steps.map((s, i) => `<li class="${i + 1 < w.step ? "done" : i + 1 === w.step ? "current" : ""}">${i + 1}. ${esc(s)}</li>`).join("")}</ol>
      <form class="card wizard-panel" id="wiz-form" autocomplete="off" novalidate>
        ${body}
        <p class="form-error" role="alert">${esc(w.error)}</p>
        <div class="wizard-nav">
          ${w.step > 1 ? `<button type="button" class="btn" data-action="wiz-back">${icon("arrow-left")}${esc(L("back"))}</button>` : `<span></span>`}
          ${w.step < 3
            ? `<button type="submit" class="btn btn-primary" ${w.loading ? "disabled" : ""}>${esc(L("next"))}${icon("arrow-right")}</button>`
            : `<button type="submit" class="btn btn-primary" ${w.loading ? "disabled" : ""}>${icon("eye")}${esc(L("start"))}</button>`}
        </div>
      </form>
    </div>`;
  document.querySelectorAll(".train-list").forEach((list) => {
    const sel = list.querySelector('[aria-checked="true"]');
    if (sel) list.scrollTop = Math.max(0, sel.offsetTop - 8);
  });
}

function choice(action, value, checked, ic, title, sub, disabled = false) {
  return `<button type="button" class="choice" role="radio" aria-checked="${checked}" aria-label="${esc(sub ? `${title}. ${sub}` : title)}" data-action="${action}" data-value="${esc(value)}" ${disabled ? "disabled" : ""}>
    ${ic ? `<span class="choice-icon">${icon(ic)}</span>` : ""}
    <span><span class="choice-title">${esc(title)}</span>${sub ? `<span class="choice-sub" style="display:block">${esc(sub)}</span>` : ""}</span>
    <span class="check">${icon("check")}</span></button>`;
}

function wizStep1(w) {
  const rr = state.railradar || { enabled: false };
  return `
    <h2>${esc(L("w1_title"))}</h2><p class="sub">${esc(L("w1_sub"))}</p>
    <div class="stack-lg">
      <div class="choice-grid" role="radiogroup">
        ${choice("wiz-mode", "demo", w.mode === "demo", "sparkles", L("kind_demo"), L("kind_demo_sub"))}
        ${choice("wiz-mode", "live", w.mode === "live", "live", L("kind_live"), L("kind_live_sub"))}
      </div>
      ${w.mode === "live" ? `
        <label class="switch"><input type="checkbox" id="w-real" ${w.real ? "checked" : ""} ${rr.enabled ? "" : "disabled"}>
          <span class="switch-text"><strong>${esc(L("real_t"))}</strong><span>${esc(rr.enabled ? `${L("real_d")} ${L("rr_budget", rr.remaining, rr.limit)}` : L("rr_off"))}</span></span></label>` : ""}
      ${w.real ? `
        <div>
          <div class="grid-3">
            <label class="field"><span>${esc(L("from_code"))}</span><input class="input code" data-wiz="from" value="${esc(w.from)}" placeholder="NDLS" maxlength="6"><span class="hint" id="wn-from">${esc(codeName(w.from))}</span></label>
            <label class="field"><span>${esc(L("via_code"))}</span><input class="input code" data-wiz="via" value="${esc(w.via)}" placeholder="LKO" maxlength="6"><span class="hint" id="wn-via">${esc(codeName(w.via))}</span></label>
            <label class="field"><span>${esc(L("to_code"))}</span><input class="input code" data-wiz="to" value="${esc(w.to)}" placeholder="GKP" maxlength="6"><span class="hint" id="wn-to">${esc(codeName(w.to))}</span></label>
          </div>
          <p class="hint" style="margin-top:6px">${esc(L("codes_hint"))}</p>
        </div>` : `
        <div class="field"><span class="field-label">${esc(L("route"))}</span>
          <div class="choice-grid" role="radiogroup">${state.catalog.corridors.map((c, i) =>
            choice("wiz-corridor", i, w.corridor === i, "route", `${stationName(c.from)} → ${stationName(c.to)}`, L("change_at", stationName(c.via)))).join("")}</div>
        </div>`}
      <label class="field" style="max-width:260px"><span>${esc(L("date"))}</span><input type="date" class="input" data-wiz="date" value="${esc(w.date)}" required></label>
    </div>`;
}

function gapClass(buffer) { return buffer >= 40 ? ["gap-good", L("comfortable")] : buffer >= 20 ? ["gap-tight", L("tight")] : ["gap-risky", L("risky")]; }

function trainOpt(t, action, checked, tag = "") {
  return `<button type="button" class="train-opt" role="radio" aria-checked="${checked}" aria-label="${esc(`${t.train_no} ${t.train_name}, ${hhmm(t.sched_dep)} to ${hhmm(t.sched_arr)}`)}" data-action="${action}" data-value="${esc(action === "wiz-leg2" ? `${t.train_no}|${t.date}` : t.train_no)}">
    <span>
      <span class="t-no">${esc(t.train_no)}</span><span class="t-name">${esc(t.train_name)}</span>
      <span class="t-times"><strong>${hhmm(t.sched_dep)}</strong><span class="t-line"></span><strong>${hhmm(t.sched_arr)}</strong><span class="t-dur">${duration(t.sched_dep, t.sched_arr)}</span></span>
    </span>${tag}</button>`;
}

function wizStep2(w) {
  const c = wizRoute(w);
  const skel = `<div class="stack">${[1, 2, 3].map(() => `<div class="skeleton" style="height:64px"></div>`).join("")}</div>`;
  const trains = w.trains == null ? skel : w.trains.length ? `<div class="train-list" role="radiogroup">${w.trains.map((t) => trainOpt(t, "wiz-leg1", t.train_no === w.leg1)).join("")}</div>`
    : `<div class="notice">${icon("info")}${esc(L("no_trains"))}</div>`;
  let conns = "";
  if (!w.leg1) conns = `<div class="notice">${icon("info")}${esc(L("pick_first"))}</div>`;
  else if (w.conns == null) conns = skel;
  else if (!w.conns.length) conns = `<div class="notice warn">${icon("alert")}${esc(L("no_conns"))}</div>`;
  else {
    conns = `<div class="train-list" role="radiogroup">${w.conns.map((o) => {
      const [cls, label] = gapClass(o.buffer_min);
      return trainOpt(o, "wiz-leg2", `${o.train_no}|${o.date}` === w.leg2, `<span class="gap-tag ${cls}">${esc(label)}<small>${esc(L("gap", o.gap_min))}</small></span>`);
    }).join("")}</div>`;
  }
  return `
    <h2>${esc(L("w2_title"))}</h2><p class="sub">${esc(L("w2_sub"))}</p>
    <div class="stack-lg">
      <div class="field"><span class="field-label">${esc(L("first_from", stationName(c.from)))}</span>${trains}</div>
      <div class="field" id="conn-field"><span class="field-label">${esc(L("conn_from", stationName(c.via), stationName(c.to)))}</span>${conns}</div>
    </div>`;
}

function wizStep3(w) {
  const c = wizRoute(w);
  const leg1 = (w.trains || []).find((t) => t.train_no === w.leg1);
  const leg2 = (w.conns || []).find((o) => `${o.train_no}|${o.date}` === w.leg2);
  return `
    <h2>${esc(L("w3_title"))}</h2><p class="sub">${esc(L("w3_sub"))}</p>
    <div class="stack-lg">
      <label class="field"><span>${esc(L("contact"))}</span>
        <input class="input" type="text" data-wiz="contact" value="${esc(w.contact)}" placeholder="${esc(L("contact_ph"))}" inputmode="email">
        <span class="hint">${esc(L("contact_hint"))}</span></label>
      <div class="field"><span class="field-label">${esc(L("travelling"))}</span>
        <div class="choice-grid" role="radiogroup">
          ${choice("wiz-mob", "normal", w.mobility === "normal", "bag", L("mob_normal"), L("mob_normal_sub"))}
          ${choice("wiz-mob", "luggage", w.mobility === "luggage", "luggage", L("mob_luggage"), L("mob_luggage_sub"))}
          ${choice("wiz-mob", "assisted", w.mobility === "assisted", "access", L("mob_assisted"), L("mob_assisted_sub"))}
        </div></div>
      <label class="switch"><input type="checkbox" id="w-sleep" ${w.sleep ? "checked" : ""}>
        <span class="switch-text"><strong>${esc(L("sleep_t"))}</strong><span>${esc(L("sleep_d"))}</span></span></label>
      ${w.mode === "demo" ? `<div class="field"><span class="field-label">${esc(L("scenario"))}</span>
        <div class="choice-grid" role="radiogroup">${state.catalog.scenarios.map((s) =>
          choice("wiz-scen", s.key, w.scenario === s.key, null, s.title, s.description)).join("")}</div></div>` : ""}
      <dl class="summary">
        <dt>${esc(L("s_route"))}</dt><dd>${esc(stationName(c.from))} → ${esc(stationName(c.via))} → ${esc(stationName(c.to))}</dd>
        <dt>${esc(L("s_trains"))}</dt><dd>${leg1 ? `${esc(leg1.train_no)} ${hhmm(leg1.sched_dep)}` : "–"}${leg2 ? ` · ${esc(leg2.train_no)} ${hhmm(leg2.sched_dep)}` : ""}</dd>
        <dt>${esc(L("s_alerts"))}</dt><dd>${esc(w.contact.trim() || L("app_only"))}${w.sleep ? ` · ${esc(L("sleep_t"))}` : ""}</dd>
      </dl>
    </div>`;
}

async function wizLoadTrains() {
  const w = state.wiz;
  const c = wizRoute(w);
  w.trains = null; w.conns = null; w.leg1 = null; w.leg2 = null;
  renderWizard(null);
  try {
    w.trains = await api(`/trains?from=${encodeURIComponent(c.from)}&via=${encodeURIComponent(c.via)}&date=${w.date}${srcParam(c)}`);
  } catch (err) { w.trains = []; w.error = err.message; }
  const pref = w.trains.find((t) => t.train_no === "92411");
  if (pref && !c.source) { w.leg1 = pref.train_no; await wizLoadConns("93505"); return; }
  renderWizard(null);
}

async function wizLoadConns(preferred) {
  const w = state.wiz;
  const c = wizRoute(w);
  w.conns = null; w.leg2 = null;
  renderWizard(null);
  try {
    w.conns = await api(`/connections?from=${encodeURIComponent(c.from)}&via=${encodeURIComponent(c.via)}&to=${encodeURIComponent(c.to)}&date=${w.date}&leg1_train=${encodeURIComponent(w.leg1)}${srcParam(c)}`);
  } catch (err) { w.conns = []; w.error = err.message; }
  const pick = w.conns.find((o) => o.train_no === preferred) || w.conns.find((o) => o.buffer_min >= 20) || w.conns[0];
  if (pick) w.leg2 = `${pick.train_no}|${pick.date}`;
  if (c.source) api("/railradar").then((rr) => { state.railradar = rr; }).catch(() => undefined);
  renderWizard(null);
}

async function wizNext() {
  const w = state.wiz;
  w.error = "";
  if (w.step === 1) {
    const c = wizRoute(w);
    if (w.real && !(c.from && c.via && c.to)) { w.error = L("codes_hint"); return renderWizard(null); }
    if (!w.date) return renderWizard(null);
    w.step = 2;
    return wizLoadTrains();
  }
  if (w.step === 2) {
    if (!w.leg1 || !w.leg2) { w.error = L("pick_first"); return renderWizard(null); }
    w.step = 3;
    return renderWizard(null);
  }
  const c = wizRoute(w);
  const [leg2Train, leg2Date] = w.leg2.split("|");
  w.loading = true;
  renderWizard(null);
  try {
    const view = await api("/trips", {
      method: "POST",
      body: {
        from: c.from, via: c.via, to: c.to, source: c.source, date: w.date,
        leg1_train: w.leg1, leg2_train: leg2Train, leg2_date: leg2Date,
        mobility: w.mobility, contact: w.contact.trim(), mode: w.mode, sleep: w.sleep, lang: state.lang,
        scenario: w.mode === "demo" ? w.scenario : null,
      },
    });
    state.wiz = null;
    state.view = view;
    toast(L("t_created"));
    location.hash = `#/trip/${view.trip.trip_id}`;
  } catch (err) {
    w.loading = false; w.error = err.message;
    renderWizard(null);
  }
}

// ---- trip page -------------------------------------------------------------------------------------

async function showTripPage(id) {
  if (state.tripId !== id || !$("t-status")) {
    stopTimers();
    state.tripId = id;
    state.tab = "chart";
    state.shareOpen = false;
    $("view").innerHTML = tripSkeleton();
    if (!state.view || state.view.trip.trip_id !== id) state.view = await api(`/trips/${id}`);
  } else {
    state.view = await api(`/trips/${id}`);
  }
  await ensureStations(state.view.trip.legs.flatMap((l) => [l.from_code, l.to_code]));
  renderTrip(state.view, true);
  clearInterval(state.liveTimer);
  if (state.view.trip.mode === "live") {
    state.liveTimer = setInterval(async () => {
      if (state.tripId !== id) return;
      try { state.view = await api(`/trips/${id}`); renderTrip(state.view, false); } catch (_) { /* offline */ }
    }, 30000);
  }
}

function tripSkeleton() {
  return `
    <div class="trip-head" id="t-head"><div style="width:100%"><div class="skeleton" style="height:28px;width:40%"></div></div></div>
    <div class="trip-layout">
      <div class="trip-main">
        <section class="card status-card" id="t-status"><div class="skeleton" style="height:220px"></div></section>
        <section class="card" id="t-route"></section>
        <section class="card" id="t-backups" hidden></section>
        <section class="card" id="t-access" hidden></section>
        <section class="card" id="t-why"></section>
        <section class="card" id="t-details"></section>
      </div>
      <aside class="trip-side">
        <section class="card" id="t-control"></section>
        <section class="card" id="t-messages"></section>
        <section class="card" id="t-settings"></section>
      </aside>
    </div>`;
}

function renderTrip(v, full) {
  if (!$("t-status")) return;
  const [l1, l2] = v.trip.legs;
  const st = (v.latest && v.latest.state) || v.trip.state;
  $("t-head").innerHTML = `
    <div>
      <a class="back" href="#/">${icon("arrow-left")}${esc(L("all_journeys"))}</a>
      <h1>${esc(stationName(l1.from_code))} ${icon("arrow-right")} ${esc(stationName(l2.to_code))}</h1>
      <div class="meta">
        <span>${icon("calendar")} ${esc(niceDate(l1.date))}</span><span>·</span>
        <span>${esc(L("change_at", stationName(l1.to_code)))}</span>
        <span class="chip">${icon(v.trip.mode === "demo" ? "sparkles" : "live")}${esc(L(v.trip.mode))}</span>
        ${v.trip.source === "railradar" ? `<span class="chip" title="${esc(L("real_note"))}">${icon("info")}RailRadar · unofficial</span>` : ""}
      </div>
    </div>
    ${badge(st)}`;
  renderStatus(v);
  renderRoute(v);
  renderBackups(v);
  renderAccess(v);
  renderWhy(v);
  renderDetails(v, full);
  renderControl(v, full);
  renderMessages(v);
  renderSettings(v);
}

function renderStatus(v) {
  const s = v.latest;
  const el = $("t-status");
  const l2 = v.trip.legs[1];
  if (!s) {
    el.className = "card status-card";
    el.innerHTML = `<div class="band"></div><div class="status-top">${signal("")}<div><div class="headline">${esc(L("waiting"))}</div></div></div>`;
    return;
  }
  const terminal = s.state === "MISSED" || s.state === "CONNECTED";
  el.className = `card status-card st-${s.state}`;
  const fogLabel = s.fog ? L(`fog_${s.fog.label.replace(" ", "_")}`) : "";
  const vis = s.fog && s.fog.visibility_m != null ? ` · ${s.fog.visibility_m >= 1000 ? `${(s.fog.visibility_m / 1000).toFixed(1)} km` : `${s.fog.visibility_m} m`}` : "";
  const stale = s.staleness_min == null ? L("no_reports") : L("last_update", Math.round(s.staleness_min));
  const chips = [
    s.held ? `<span class="chip warn" title="${esc(L("held_tip"))}">${icon("clock")}${esc(L("held_chip"))}</span>` : "",
    !s.confident && !terminal && !s.held ? `<span class="chip warn">${icon("info")}${esc(L("low_conf"))}</span>` : "",
    v.trip.pending_alert ? `<span class="chip accent">${icon("moon")}${esc(L("alert_held", hhmm(v.wake_at)))}</span>` : "",
    s.fog ? `<span class="chip" title="${esc(s.fog.source)}">${icon("fog")}${esc(fogLabel)}${esc(vis)}</span>` : "",
    v.trip.mobility === "assisted" ? `<span class="chip">${icon("access")}${esc(L("mob_assisted"))}</span>` : "",
    terminal ? "" : `<span class="chip">${icon("clock")}${esc(stale)}</span>`,
  ].join("");
  const slack = Math.round(s.slack_min);
  el.innerHTML = `
    <div class="band"></div>
    <div class="status-top">
      ${signal(s.state)}
      <div><div class="headline">${esc(state.lang === "hi" && /^[\x00-\x7F]*$/.test(s.headline) ? HEADLINE_HI[s.state] || s.headline : s.headline)}</div><div class="subline">${esc(L(`sub_${s.state}`))}</div></div>
    </div>
    <div class="chips">${chips}</div>
    <div class="stats">
      <div><div class="k">${esc(terminal ? L("outcome") : L("chance_missing"))}</div>
        <div class="v risk">${terminal ? esc(s.state === "MISSED" ? L("missed") : L("made_it_short")) : `${pct(s.p_miss)}<small>%</small>`}</div></div>
      <div><div class="k">${esc(L("arrives", stationName(v.trip.legs[0].to_code)))}</div>
        <div class="v">${hhmm(s.est_arrival)}</div><div class="s">±${Math.round(s.arrival_sigma_min)} ${esc(L("min"))}</div></div>
      <div><div class="k">${esc(L("spare_time"))}</div><div class="v">${slack}<small>${esc(L("min"))}</small></div>
        <div class="s">${esc(L("gap", Math.round(minsBetween(v.trip.legs[0].sched_arr, l2.sched_dep))))}</div></div>
      <div><div class="k">${esc(L("reach", stationName(l2.to_code)))}</div>${s.state === "MISSED" && (s.alternatives || [])[0]
        ? `<div class="v">${hhmm(s.alternatives[0].sched_arr)}</div><div class="s">${esc(s.alternatives[0].train_no)} ${esc(s.alternatives[0].train_name)}</div>`
        : `<div class="v">${s.destination_eta ? hhmm(s.destination_eta) : "–"}</div>`}</div>
    </div>
    ${v.trip.made_it
      ? `<div class="status-actions"><span class="chip accent">${icon("check")}${esc(L("told_made_it"))}${v.trip.made_it.transfer_min ? ` · ${esc(L("change_took", v.trip.made_it.transfer_min))}` : ""}</span></div>`
      : v.trip.outcome && !v.trip.outcome.made_it
      ? `<div class="status-actions"><span class="chip">${icon("info")}${esc(L("told_missed"))}</span></div>`
      : v.trip.mode === "live" && (terminal || new Date() >= new Date(l2.sched_dep))
      ? `<div class="status-actions ask-outcome"><div><strong>${esc(L("ask_title"))}</strong><span class="muted small">${esc(L("ask_sub"))}</span></div>
          <button type="button" class="btn btn-sm" data-action="outcome" data-value="yes">${icon("check")}${esc(L("ask_yes"))}</button>
          <button type="button" class="btn btn-sm btn-ghost" data-action="outcome" data-value="no">${esc(L("ask_no"))}</button></div>`
      : terminal ? "" : `<form class="status-actions made-it-form" data-form="made-it">
          <button type="submit" class="btn btn-sm">${icon("check")}${esc(L("made_it_btn"))}</button>
          <input class="input" type="number" min="1" max="120" name="minutes" placeholder="${esc(L("change_ph"))}" aria-label="${esc(L("change_ph"))}">
        </form>`}`;
}

function renderRoute(v) {
  const [l1, l2] = v.trip.legs;
  const x = v.interchange || {};
  const st = (v.latest && v.latest.state) || v.trip.state;
  const pf = (p) => (p ? ` · pf ${esc(p)}` : "");
  $("t-route").className = `card route st-${st}`;
  $("t-route").innerHTML = `
    <div class="route-stops">
      <div class="stop"><span class="time">${hhmm(l1.sched_dep)}</span><span class="stn">${esc(stationName(l1.from_code))}</span><span class="code">${esc(l1.from_code)}${pf(l1.dep_platform)}</span></div>
      <div class="stop mid"><span class="time">${hhmm(l1.sched_arr)} → ${hhmm(l2.sched_dep)}</span><span class="stn">${esc(stationName(l1.to_code))}</span>
        <span class="change-note">${esc(L("gap", Math.round(minsBetween(l1.sched_arr, l2.sched_dep))))}${x.transfer_min ? ` · ${x.transfer_min}–${x.transfer_max} ${esc(L("min"))}` : ""}</span></div>
      <div class="stop end"><span class="time">${hhmm(l2.sched_arr)}</span><span class="stn">${esc(stationName(l2.to_code))}</span><span class="code">${esc(l2.to_code)}</span></div>
    </div>
    <div class="route-track"><span class="node"></span><span class="seg"></span><span class="node mid"></span><span class="seg two"></span><span class="node"></span></div>
    <div class="route-legs">
      <div class="leg">${icon("train")}<div><strong>${esc(l1.train_no)} ${esc(l1.train_name)}</strong><span>${duration(l1.sched_dep, l1.sched_arr)}${pf(l1.arr_platform)}</span></div></div>
      <div class="leg"><div><strong>${esc(l2.train_no)} ${esc(l2.train_name)}</strong><span>${duration(l2.sched_dep, l2.sched_arr)}${pf(l2.dep_platform)}</span></div>${icon("train")}</div>
    </div>`;
}

function renderBackups(v) {
  const s = v.latest;
  const alts = (s && s.alternatives) || [];
  const el = $("t-backups");
  el.hidden = !alts.length;
  if (!alts.length) return;
  const dest = stationName(alts[0].to_code);
  el.innerHTML = `
    <div class="card-head"><h2>${icon("swap")}${esc(L("backups_title", dest))}</h2><span class="muted small">${esc(L("backups_sub"))}</span></div>
    <div class="card-body backup-list">${alts.map((a) => `
      <div class="backup">
        <div><div class="b-name">${esc(a.train_no)} ${esc(a.train_name)}</div>
          <div class="b-sub">${hhmm(a.sched_dep)}${a.dep_platform ? ` · pf ${esc(a.dep_platform)}` : ""} · ${esc(L("spare", a.buffer_min))} · ${pct(a.p_miss)}% ${esc(L("chance"))}</div></div>
        <div class="b-times"><strong>${hhmm(a.sched_arr)}</strong>${esc(L("later", a.later_by_min))}</div>
        ${v.trip.made_it ? "<span></span>" : `<button class="btn btn-sm" data-action="switch" data-value="${esc(a.train_no)}|${esc(a.date)}">${icon("swap")}${esc(L("switch"))}</button>`}
      </div>`).join("")}</div>
    ${["AT_RISK", "LIKELY_MISSED", "MISSED"].includes(s.state) ? `<a class="card-foot-link" href="#/help/missed">${icon("lifebuoy")}${esc(L("missed_link"))}${icon("chevron-right")}</a>` : ""}`;
}

function renderAccess(v) {
  const st = v.interchange, acc = st && st.access;
  const el = $("t-access");
  el.hidden = !(v.trip.mobility === "assisted" && acc);
  if (el.hidden) return;
  el.innerHTML = `
    <div class="card-head"><h2>${icon("access")}${esc(L("access_title", stationName(st.code)))}</h2>
      <span class="muted small">${esc(state.lang === "hi" ? acc.note_hi : acc.note_en)}</span></div>
    <div class="card-body"><ul class="why-list">${(acc[state.lang] || acc.en).map((l) => `<li>${esc(l)}</li>`).join("")}</ul></div>`;
}

function renderWhy(v) {
  const s = v.latest;
  $("t-why").hidden = !s;
  if (!s) return;
  $("t-why").innerHTML = `
    <div class="card-head"><h2>${icon("info")}${esc(L("why_title"))}</h2>
      <span class="muted small">${esc(L("as_of", hhmm(s.at)))}${v.trip.mode === "demo" ? ` · ${esc(L("sim_time"))}` : ""}</span></div>
    <div class="card-body">
      <ul class="why-list">${s.explanation.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>
      ${s.fog && s.fog.source.startsWith("Open-Meteo") ? `<p class="attribution">Weather data by <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo.com</a> (CC BY 4.0)</p>` : ""}
      ${v.trip.source === "railradar" ? `<p class="attribution">${esc(L("real_note"))}</p>` : ""}
    </div>`;
}

function renderDetails(v, full) {
  const tabs = [["chart", "chart", L("tab_chart")], ["decisions", "list", L("tab_decisions")], ["updates", "train", L("tab_updates")], ["learned", "learn", L("tab_learned")]];
  const el = $("t-details");
  if (full || !el.querySelector(".tabs")) {
    el.innerHTML = `
      <div class="tabs" role="tablist">${tabs.map(([k, , label]) =>
        `<button role="tab" aria-selected="${state.tab === k}" data-action="tab" data-value="${k}">${esc(label)}</button>`).join("")}</div>
      <div class="tab-panel" id="tab-panel"></div>`;
  }
  const panel = $("tab-panel");
  if (state.tab === "chart") { panel.innerHTML = `<div class="chart-wrap" id="chart"></div>`; renderChart(v); }
  if (state.tab === "decisions") panel.innerHTML = timelineHtml(v);
  if (state.tab === "updates") panel.innerHTML = updatesHtml(v);
  if (state.tab === "learned") panel.innerHTML = learnedHtml(v);
}

function timelineHtml(v) {
  const rows = [...v.history].reverse();
  return `<ol class="timeline">${rows.length ? rows.map((h) => `
    <li class="${h.alert_kind ? "tl-alert" : h.held ? "tl-held" : ""}">
      <span class="tl-time">${hhmm(h.at)}</span>${badge(h.state)}<span class="tl-text">${esc(h.decision || "")}</span>
    </li>`).join("") : `<li class="muted">No checks yet.</li>`}</ol>`;
}

function updatesHtml(v) {
  const now = v.latest ? v.latest.at : null;
  const rows = [...v.observations].reverse();
  if (!rows.length) return `<p class="muted">No running-status reports yet.</p>`;
  return `<div class="table-scroll"><table class="table">
    <thead><tr><th>Reported</th><th>Delay</th><th>Source</th><th></th></tr></thead>
    <tbody>${rows.map((o, i) => {
      const age = now ? minsBetween(o.reported_at, now) : 0;
      const prev = rows[i + 1];
      const clash = prev && minsBetween(prev.reported_at, o.reported_at) <= 30 && Math.abs(prev.delay_min - o.delay_min) > 15;
      return `<tr class="${age > 30 ? "old" : ""}">
        <td>${hhmm(o.reported_at)}${now ? ` <span class="muted small">(${Math.round(age)} min ago)</span>` : ""}</td>
        <td><strong>${o.arrived ? "arrived " : ""}+${Math.round(o.delay_min)} min</strong></td>
        <td>${esc(o.source)}</td>
        <td>${clash ? `<span class="chip warn">disagrees with previous</span>` : ""}</td></tr>`;
    }).join("")}</tbody></table></div>
    <p class="muted small" style="margin-top:12px">Older updates fade. Reports that disagree are flagged and the alert waits until two agree.</p>`;
}

function learnedHtml(v) {
  const Ln = v.learned;
  if (!Ln) return "";
  const tr = Ln.transfer;
  const transfer = tr
    ? `<p>Changing trains at <strong>${esc(stationName(tr.station))}</strong>: travellers reported <strong>${tr.mean_min} min</strong> on average (${tr.reports} report${tr.reports === 1 ? "" : "s"}). Fog Mode blends this with the timetable's typical change time.</p>`
    : `<p class="muted">No change times reported at ${esc(stationName(v.trip.legs[0].to_code))} yet. Tap "I made my connection" and say how long the change took: the next traveller gets a better estimate.</p>`;
  const rows = Ln.sources.map((s) => `<tr><td>${esc(s.source)}</td><td>${s.right} of ${s.reports}</td><td>${Math.round(s.trust * 100)}%</td></tr>`).join("");
  const sources = rows
    ? `<div class="table-scroll" style="margin-top:16px"><table class="table"><thead><tr><th>Source</th><th>Right when the train arrived</th><th>Trust</th></tr></thead><tbody>${rows}</tbody></table></div>
       <p class="muted small" style="margin-top:12px">When reports disagree, Fog Mode leans towards the source that has been right more often.</p>`
    : `<p class="muted" style="margin-top:12px">No arrivals scored yet. When a train arrives, every report about it from the last 3 hours is checked against the real delay.</p>`;
  return `<p class="muted small" style="margin-bottom:12px">${Ln.scope === "demo" ? "From demo trips only (kept apart from live data)." : "From live trips."}</p>${transfer}${sources}`;
}

function relLabel(t) {
  if (t == null) return "";
  if (t === 0) return L("rel_now");
  return t < 0 ? L("rel_before", -t) : L("rel_after", t);
}

function renderControl(v, full) {
  const el = $("t-control");
  if (v.trip.mode === "live") {
    const l1 = v.trip.legs[0];
    el.className = "card";
    if (!full && el.querySelector("form")) return;
    el.innerHTML = `
      <div class="card-head"><h2>${icon("live")}${esc(L("live_title"))}</h2></div>
      <form class="card-body stack" data-form="report">
        <p class="muted small">${esc(L("live_d"))}</p>
        <div class="grid-2">
          <label class="field"><span>${esc(L("r_delay"))}</span><input class="input" type="number" name="delay" min="-30" max="1440" required></label>
          <label class="field"><span>${esc(L("r_source"))}</span><select class="select" name="source"><option>manual report</option><option>station board</option><option>crowd report</option></select></label>
        </div>
        <label class="switch"><input type="checkbox" name="arrived"><span class="switch-text"><strong>${esc(L("r_arrived", stationName(l1.to_code)))}</strong></span></label>
        <button type="submit" class="btn btn-primary btn-block">${esc(L("r_submit"))}</button>
      </form>`;
    return;
  }
  const sim = v.sim || {};
  const playing = !!state.playTimer;
  const span = sim.start_t != null ? Math.max(1, Math.abs(sim.start_t) + 120) : 1;
  const prog = sim.done ? 100 : Math.min(100, Math.max(0, ((sim.t - sim.start_t) / span) * 100));
  if (!full && $("sim-clock")) {
    $("sim-clock").textContent = hhmm(sim.now);
    $("sim-rel").textContent = relLabel(sim.t);
    $("sim-prog").style.width = `${prog}%`;
    ["sim-step", "sim-play", "sim-run"].forEach((id) => { $(id).disabled = !!sim.done; });
    $("sim-play").innerHTML = playing ? `${icon("pause")}${esc(L("pause"))}` : `${icon("play")}${esc(L("play"))}`;
    if (sim.done) stopPlay();
    return;
  }
  el.className = "card demo-card";
  const scen = v.scenario || {};
  el.innerHTML = `
    <div class="card-head"><h2>${icon("sparkles")}${esc(L("demo_title"))}</h2><span class="chip accent">${esc(L("demo_badge"))}</span></div>
    <div class="card-body stack">
      <div class="desk-clock"><div class="fog" aria-hidden="true"><span></span><span></span></div>
        <div class="clock" id="sim-clock">${hhmm(sim.now)}</div><div class="clock-sub" id="sim-rel">${esc(relLabel(sim.t))}</div>
        <div class="progress"><span id="sim-prog" style="width:${prog}%"></span></div></div>
      <div class="btn-row">
        <button class="btn btn-sm" id="sim-step" data-action="sim-step" ${sim.done ? "disabled" : ""}>${esc(L("step10"))}</button>
        <button class="btn btn-sm btn-primary" id="sim-play" data-action="sim-play" ${sim.done ? "disabled" : ""}>${playing ? `${icon("pause")}${esc(L("pause"))}` : `${icon("play")}${esc(L("play"))}`}</button>
        <button class="btn btn-sm" id="sim-run" data-action="sim-run" ${sim.done ? "disabled" : ""}>${icon("skip")}${esc(L("to_end"))}</button>
      </div>
      <div class="grid-2">
        <label class="field"><span>${esc(L("scenario"))}</span><select class="select" id="sim-scenario">${state.catalog.scenarios.map((s) =>
          `<option value="${esc(s.key)}" ${s.key === scen.key ? "selected" : ""}>${esc(s.title)}</option>`).join("")}</select></label>
        <label class="field"><span>${esc(L("speed"))}</span><select class="select" id="sim-speed">
          <option value="1500">${esc(L("slow"))}</option><option value="800" selected>${esc(L("normal"))}</option><option value="300">${esc(L("fast"))}</option></select></label>
      </div>
      <button class="btn btn-sm" data-action="sim-reset">${icon("reset")}${esc(L("restart"))}</button>
      <p class="muted small">${esc(scen.description || "")}</p>
    </div>`;
}

function renderMessages(v) {
  const msgs = [...v.inbox].reverse();
  $("t-messages").innerHTML = `
    <div class="card-head"><h2>${icon("bell")}${esc(L("messages"))}</h2>${msgs.length ? `<span class="chip">${msgs.length}</span>` : ""}</div>
    <div class="card-body">
      <p class="muted small" style="margin-bottom:12px">${esc(v.trip.contact ? L("sent_to", v.trip.contact) : L("in_app"))}</p>
      ${msgs.length ? `<div class="msgs">${msgs.map((m, i) => `
        <div class="msg">
          <div class="msg-top">${badge(KIND_STATE[m.kind] || "WATCH")}<span class="meta">${hhmm(alertTime(v, m))}</span></div>
          <div class="subj">${esc(m.subject)}</div>
          ${m.sms ? `<div class="sms" title="What a phone number receives">${esc(m.sms)}</div>` : ""}
          <details ${i === 0 ? "open" : ""}><summary>${esc(L("full_msg"))}</summary><pre>${esc(m.message)}</pre></details>
        </div>`).join("")}</div>` : `<p class="muted small">${esc(L("messages_none"))}</p>`}
    </div>`;
}

function alertTime(v, m) {
  if (m.kind === "SWITCHED") {
    const sw = v.trip.switches.find((x) => m.subject.includes(`→ ${x.to_train} `));
    if (sw) return sw.at;
  }
  const a = v.alerts.find((x) => x.subject === m.subject && x.kind === m.kind);
  return a ? a.at : m.sent_at;
}

function renderSettings(v) {
  const t = v.trip;
  const url = t.share_token ? new URL(`share.html#${t.share_token}`, location.href).href : "";
  $("t-settings").innerHTML = `
    <div class="card-head"><h2>${esc(L("settings"))}</h2></div>
    <div class="card-body stack">
      <label class="switch"><input type="checkbox" id="set-sleep" ${t.sleep ? "checked" : ""}>
        <span class="switch-text"><strong>${esc(L("sleep"))}</strong><span>${esc(t.sleep && v.wake_at ? L("wake", hhmm(v.wake_at)) : L("sleep_d"))}</span></span></label>
      <label class="switch"><input type="checkbox" id="set-share" ${t.share_token ? "checked" : ""}>
        <span class="switch-text"><strong>${esc(L("share"))}</strong><span>${esc(L("share_d"))}</span></span></label>
      ${t.share_token ? `<div class="share-box"><input class="input" type="text" readonly value="${esc(url)}" id="share-url" aria-label="${esc(L("share"))}">
        <button class="btn btn-sm" data-action="share-copy">${icon("copy")}${esc(L("copy"))}</button></div>` : ""}
      <button class="btn btn-ghost btn-sm btn-danger" data-action="stop" style="align-self:flex-start">${icon("trash")}${esc(L("stop"))}</button>
    </div>`;
}

// ---- trip actions ----------------------------------------------------------------------------------

async function tripAction(path, body, okMsg) {
  try {
    state.view = await api(`/trips/${state.tripId}/${path}`, { method: "POST", body });
    renderTrip(state.view, true);
    if (okMsg) toast(okMsg);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function simAction(body, rebuild = false) {
  const id = state.tripId;
  try {
    const view = await api(`/trips/${id}/sim`, { method: "POST", body });
    if (state.tripId !== id) return null;
    state.view = view;
    renderTrip(view, rebuild);
    return view;
  } catch (err) {
    stopPlay();
    toast(err.message, "error");
    return null;
  }
}

function togglePlay() {
  if (state.playTimer) { stopPlay(); renderControl(state.view, false); return; }
  const tick = async () => {
    const v = await simAction({ action: "step" });
    if (!v || v.sim.done) { stopPlay(); if (state.view) renderControl(state.view, false); }
  };
  state.playTimer = setInterval(tick, Number(($("sim-speed") || {}).value || 800));
  renderControl(state.view, false);
  tick();
}

function stopPlay() {
  clearInterval(state.playTimer);
  state.playTimer = null;
}

// ---- events ----------------------------------------------------------------------------------------

async function onClick(e) {
  const el = e.target.closest("[data-action]");
  if (!el) return;
  const a = el.dataset.action, val = el.dataset.value;
  const w = state.wiz;
  switch (a) {
    case "open": location.hash = `#/trip/${el.dataset.id}`; break;
    case "wiz-mode": w.mode = val; if (val === "demo") w.real = false; renderWizard(null); break;
    case "wiz-corridor": w.corridor = Number(val); renderWizard(null); break;
    case "wiz-leg1": w.leg1 = val; w.error = ""; await wizLoadConns(null); break;
    case "wiz-leg2": w.leg2 = val; w.error = ""; renderWizard(null); break;
    case "wiz-mob": w.mobility = val; renderWizard(null); break;
    case "wiz-scen": w.scenario = val; renderWizard(null); break;
    case "wiz-back": w.step -= 1; w.error = ""; renderWizard(null); break;
    case "tab": state.tab = val; renderDetails(state.view, true); break;
    case "outcome": await tripAction("outcome", { made_it: val === "yes" }, L("t_outcome")); break;
    case "switch": { const [train_no, date] = val.split("|"); await tripAction("switch", { train_no, date }, L("t_switched")); break; }
    case "share-copy": {
      const url = $("share-url").value;
      try { await navigator.clipboard.writeText(url); toast(L("copied")); } catch (_) { $("share-url").select(); }
      break;
    }
    case "stop":
      if (!confirm(L("stop_confirm"))) return;
      stopTimers();
      await api(`/trips/${state.tripId}`, { method: "DELETE" });
      toast(L("t_stopped"));
      location.hash = "#/";
      break;
    case "sim-step": await simAction({ action: "step" }); break;
    case "sim-play": togglePlay(); break;
    case "sim-run": stopPlay(); await simAction({ action: "run" }); break;
    case "sim-reset": stopPlay(); await simAction({ action: "reset", scenario: $("sim-scenario").value }, true); break;
    default: await consumerClick(a, val); break;
  }
}

async function onChange(e) {
  const t = e.target;
  const w = state.wiz;
  if (await consumerChange(t)) return;
  if (t.id === "w-real") { w.real = t.checked; renderWizard(null); return; }
  if (t.id === "w-sleep") { w.sleep = t.checked; return; }
  if (t.dataset.wiz === "date") { w.date = t.value; return; }
  if (t.id === "set-sleep") { await tripAction("settings", { sleep: t.checked }); return; }
  if (t.id === "set-share") {
    if (t.checked) { await tripAction("share", {}); return; }
    try { await api(`/trips/${state.tripId}/share`, { method: "DELETE" }); } catch (err) { toast(err.message, "error"); }
    state.view = await api(`/trips/${state.tripId}`);
    renderTrip(state.view, true);
    return;
  }
  if (t.id === "sim-speed" && state.playTimer) { stopPlay(); togglePlay(); }
}

function onInput(e) {
  if (e.target.dataset.chk && state.chk) { chkStationInput(e.target.dataset.chk, e.target.value); return; }
  const k = e.target.dataset.wiz;
  if (k && state.wiz && k !== "date") state.wiz[k] = e.target.value;
  if (["from", "via", "to"].includes(k) && $(`wn-${k}`)) showCodeName(k, e.target.value);
}

// Under each station-code box of the real-train form: the station's name, from the directory.
const codeName = (code) => {
  const c = (code || "").trim().toUpperCase();
  const s = state.stations[c];
  return s ? (state.lang === "hi" && s.name_hi ? s.name_hi : s.name) : "";
};
const codeTimers = {};
function showCodeName(k, value) {
  clearTimeout(codeTimers[k]);
  const c = value.trim().toUpperCase();
  $(`wn-${k}`).textContent = codeName(c);
  if (!/^[A-Z]{1,6}$/.test(c) || state.stations[c]) return;
  codeTimers[k] = setTimeout(async () => {
    await ensureStations([c]);
    const el = $(`wn-${k}`);
    if (el && (state.wiz?.[k] || "").trim().toUpperCase() === c) el.textContent = codeName(c) || L("st_none");
  }, 250);
}

async function onSubmit(e) {
  e.preventDefault();
  const f = e.target;
  if (f.id === "wiz-form") return wizNext();
  if (consumerSubmit(f)) return undefined;
  if (f.dataset.form === "made-it") {
    const min = f.elements.minutes.value;
    return tripAction("made-it", { transfer_min: min ? Number(min) : null }, L("t_made_it"));
  }
  if (f.dataset.form === "report") {
    const l1 = state.view.trip.legs[0];
    try {
      await api("/status", { method: "POST", body: {
        train_no: l1.train_no, date: l1.date, delay_min: Number(f.elements.delay.value),
        source: f.elements.source.value, arrived: f.elements.arrived.checked, station: f.elements.arrived.checked ? l1.to_code : null,
      } });
      toast(L("t_report"));
      state.view = await api(`/trips/${state.tripId}`);
      renderTrip(state.view, true);
    } catch (err) { toast(err.message, "error"); }
  }
  return undefined;
}

// ---- chart: chance of missing over time -----------------------------------------------------------

function renderChart(v) {
  const el = $("chart");
  if (!el) return;
  const pts = v.history;
  if (pts.length < 2) { el.innerHTML = `<p class="muted">The chart appears after a couple of checks.</p>`; return; }
  const W = Math.max(320, el.clientWidth || 700), H = 240;
  const m = { l: 40, r: 78, t: 16, b: 28 };
  const t0 = new Date(pts[0].at), t1 = new Date(pts[pts.length - 1].at);
  const span = Math.max(60 * 60000, t1 - t0);
  const x = (iso) => m.l + ((new Date(iso) - t0) / span) * (W - m.l - m.r);
  const y = (p) => m.t + (1 - p) * (H - m.t - m.b);
  const yTicks = [0, 0.25, 0.5, 0.75, 1];
  const xTicks = [];
  const step = span > 6 * 3600000 ? 60 : 30;
  const start = new Date(t0); start.setSeconds(0, 0);
  start.setMinutes(Math.ceil(start.getMinutes() / step) * step);
  for (let t = +start; t <= +t0 + span; t += step * 60000) xTicks.push(t);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(p.at).toFixed(1)},${y(p.p_miss).toFixed(1)}`).join("");
  const area = `${line}L${x(pts[pts.length - 1].at).toFixed(1)},${y(0)}L${x(pts[0].at).toFixed(1)},${y(0)}Z`;
  const refs = [[0.35, "Watch 35%"], [0.6, "At risk 60%"], [0.9, "Likely 90%"]];
  const alerts = pts.filter((p) => p.alert_kind);
  el.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Chance of missing the connection over time">
      <g class="grid">${yTicks.map((t) => `<line x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}"/>`).join("")}</g>
      <g class="axis">
        ${yTicks.map((t) => `<text x="${m.l - 6}" y="${y(t) + 4}" text-anchor="end">${t * 100}%</text>`).join("")}
        ${xTicks.map((t) => `<text x="${x(new Date(t).toISOString())}" y="${H - 8}" text-anchor="middle">${istLabel(t)}</text>`).join("")}
      </g>
      <g class="ref">${refs.map(([p, label]) => `<line x1="${m.l}" x2="${W - m.r}" y1="${y(p)}" y2="${y(p)}"/>
        <text x="${W - m.r + 6}" y="${y(p) + 4}">${label}</text>`).join("")}</g>
      <path class="area" d="${area}"/>
      <path class="series" d="${line}"/>
      ${alerts.map((p) => `<circle class="alert-mark st-${esc(KIND_STATE[p.alert_kind])}" style="fill: var(--c)" cx="${x(p.at)}" cy="${y(p.p_miss)}" r="5"/>
        <text class="alert-label" x="${x(p.at) > W - m.r - 50 ? x(p.at) - 8 : x(p.at)}" y="${Math.max(11, y(p.p_miss) - 10)}" text-anchor="${x(p.at) > W - m.r - 50 ? "end" : "middle"}">${esc(p.alert_kind.replace("_", " "))}</text>`).join("")}
      <line class="cross" id="cross" y1="${m.t}" y2="${H - m.b}" visibility="hidden"/>
      <circle class="hover-dot" id="hover-dot" r="4.5" visibility="hidden"/>
      <rect id="hit" x="${m.l}" y="0" width="${W - m.l - m.r}" height="${H}" fill="transparent"/>
    </svg>`;
  const svg = el.querySelector("svg");
  const tip = $("tooltip");
  const move = (ev) => {
    const r = svg.getBoundingClientRect();
    const px = ((ev.clientX - r.left) / r.width) * W;
    let best = pts[0];
    for (const p of pts) if (Math.abs(x(p.at) - px) < Math.abs(x(best.at) - px)) best = p;
    const cx = x(best.at), cy = y(best.p_miss);
    $("cross").setAttribute("x1", cx); $("cross").setAttribute("x2", cx); $("cross").setAttribute("visibility", "visible");
    $("hover-dot").setAttribute("cx", cx); $("hover-dot").setAttribute("cy", cy); $("hover-dot").setAttribute("visibility", "visible");
    tip.hidden = false;
    tip.innerHTML = `<div>${hhmm(best.at)} · ${badge(best.state)}</div>
      <div>${esc(L("chance_missing"))} <strong>${pct(best.p_miss)}%</strong></div>
      <div>Est. delay <strong>${Math.round(best.delay_est_min)} min</strong> · spare ${Math.round(best.slack_min)} min</div>
      <div class="muted">${best.confident ? "fresh data" : "patchy data"}${best.alert_kind ? ` · alert sent: ${esc(best.alert_kind)}` : ""}</div>`;
    tip.style.left = `${Math.min(window.innerWidth - 250, ev.clientX + 14)}px`;
    tip.style.top = `${ev.clientY + 14}px`;
  };
  const leave = () => {
    tip.hidden = true;
    $("cross").setAttribute("visibility", "hidden");
    $("hover-dot").setAttribute("visibility", "hidden");
  };
  $("hit").addEventListener("mousemove", move);
  $("hit").addEventListener("mouseleave", leave);
}

function istLabel(ms) {
  // Times are shown in IST regardless of the viewer's time zone.
  return new Date(ms + 330 * 60000).toISOString().slice(11, 16);
}

// ---- before you travel: check a connection, fog tonight, stations, help, profile -----------------

Object.assign(UI.en, {
  nav_check: "Check a connection", nav_fog: "Fog tonight", nav_stations: "Stations",
  tab_journeys: "Journeys", tab_check: "Check", tab_fog: "Fog", tab_stations: "Stations", tab_profile: "Profile",
  foot_missed: "If you miss a train", foot_about: "About", foot_accuracy: "Our accuracy", help_btn: "Help",
  acc_sub: "How Fog Mode did on 400 simulated fog nights.", about_sub: "What Fog Mode does and how it works.",
  next_journey: "Next journey", open_journey: "Open", other_journeys: "Other journeys",
  q_check: "Before you book, see how often a change fails in fog.", q_fog: "Tonight's forecast at the big junctions.",
  q_missed: "What to do, step by step.", missed_link: "Missed it? What to do next",
  // check a connection
  chk_title: "Check a connection", chk_sub: "Before you book: how often would this change fail on a foggy night?",
  chk_first: "First train", chk_go: "Check", chk_safe_gap: (s, n) => `At ${s}, give yourself at least ${n} min on a foggy night.`,
  chk_pick: (t) => `Safest pick: ${t}`, chk_none_safe: "None of these connections is safe on a foggy night. Think about an earlier first train.",
  chk_fails: (p) => `Fails on ${p}% of foggy nights`, chk_clear: (p) => `${p}% on a clear night`,
  v_safe: "Safe", v_tight: "Tight", v_risky: "Risky", chk_track: "Watch this", chk_best: "Best pick",
  chk_note: "Estimated from 4,000 simulated winter nights on sample trains, not from real train history.",
  chk_empty: "Pick your route and first train, then press Check.",
  chk_note_real: "Real timetable from RailRadar (crowdsourced, unofficial). The fog percentages are estimates from 4,000 simulated winter nights on these trains, not real delay history.",
  chk_find: "Find trains", chk_station_ph: "Name or code", chk_find_first: "Enter the three stations and press Find trains.",
  chk_no_trains: (a, b) => `No direct trains from ${a} to ${b} on that day. Try another date or change station.`,
  chk_unknown: (v) => `No station matches “${v}”.`,
  // fog tonight
  fog_title: "Fog tonight", fog_sub: (a, b) => `Forecast visibility near each station, ${a} to ${b}.`,
  fog_worst: (t) => `thickest around ${t}`, fog_lowest: (t) => `lowest around ${t}`, fog_window: (a, b) => `Fog from ${a} to ${b}`, fog_none: "No fog expected",
  fog_yours: "On your journey", fog_unavailable: "The forecast isn't available right now. Check your connection and try again.",
  fog_legend: "Each block is one hour, 18:00 to 10:00.", fog_note: "A weather forecast, not a promise. Fog can form or lift quickly.",
  vis: (m) => (m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${m} m`),
  // stations
  st_title: "Stations", st_sub: "Look up any station in India, or see change times, help and facilities at the demo junctions.",
  st_platforms: (n, src) => `About ${n} platforms${src ? ` · source: ${src}` : ""}`, st_change: (a, b) => `Change in ${a}–${b} min`,
  st_changing: "Changing trains here", st_usual: (n) => `Usually ${n} min`, st_range: (a, b) => `Between ${a} and ${b} min with a light bag, depending on the platforms`,
  st_luggage: (n) => `About ${n} min with heavy luggage`, st_assisted: (n) => `About ${n} min if you need assistance`,
  st_learned: (n, m) => `${n} travellers told us their change took ${m} min on average.`,
  st_help: "Help for assisted travel", st_facilities: "While you wait", st_departures: "Departures", st_arrivals: "Arrivals",
  st_to: "To", st_from: "From", st_time: "Time", st_pf: "Pf", st_fog: "See tonight's fog", st_sample: "Sample info for the demo. Check with station staff.",
  st_find: "Find any station in India", st_find_ph: "Name or code, e.g. Varanasi or BSB", st_none: "No station matches that.",
  st_corridor: "Demo junctions", st_more: "Showing the closest matches. Type more to narrow it down.",
  st_real_t: "Not on the demo routes", st_real_d: "Fog Mode's sample trains don't stop here, so there are no change times or trains to show. With real trains turned on (RailRadar), you can plan a journey through this station.",
  st_sources: "Station list from datameet and Wikidata (both CC0). Platform counts from Wikidata or Wikipedia, only where they have one.",
  st_state: (st, z) => [st, z ? `${z} zone` : ""].filter(Boolean).join(" · "),
  // missed
  m_title: "If you miss a train", m_sub: "It happens a lot on foggy nights. Here's what to do, in order.",
  m_yours: "Your journey", m_yours_d: "Your backup trains are on the journey page. Switch with one tap.",
  m_steps: [
    ["Check the next trains", "Open your journey in Fog Mode to see the next trains to your destination and the chance of making each one."],
    ["Ask at the enquiry counter", "Ask whether you can travel on a later train with your ticket. The rules depend on your ticket and how it was booked, so check before you board."],
    ["Know your refund options", "If the first train ran very late, you may be able to file a TDR for a refund on IRCTC. Read the current rules there before you decide."],
    ["Get help if you need it", "Call Rail Madad on 139 for help at the station, including wheelchair and porter assistance."],
    ["Wait somewhere warm", "Use the waiting room or book a retiring room for a few hours. The station guide lists what's there."],
    ["Tell your family", "Turn on the family link on your journey so they can see your new arrival time."],
  ],
  m_links: "Official links", m_l1: "IRCTC: tickets, TDR and refunds", m_l2: "Rail Madad: help and complaints (139)", m_l3: "NTES: official running status",
  m_note: "General guidance, not official railway rules. Always check with railway staff.",
  // profile
  p_title: "Your profile", p_sub: "Set these once and new journeys start with them.", p_saved: "Saved on this device only.",
  p_lang: "Language", p_sleep_d: "Start new journeys with sleep mode on.", p_save: "Save", p_clear: "Clear saved details",
  p_done: "Profile saved", p_cleared: "Saved details cleared",
});
Object.assign(UI.hi, {
  nav_check: "कनेक्शन जाँचें", nav_fog: "आज रात कोहरा", nav_stations: "स्टेशन",
  tab_journeys: "यात्राएँ", tab_check: "जाँचें", tab_fog: "कोहरा", tab_stations: "स्टेशन", tab_profile: "प्रोफ़ाइल",
  foot_missed: "ट्रेन छूट जाए तो", foot_about: "परिचय", foot_accuracy: "हमारी सटीकता", help_btn: "मदद",
  acc_sub: "कोहरे की 400 सिम्युलेटेड रातों पर Fog Mode कैसा रहा।", about_sub: "Fog Mode क्या करता है और कैसे काम करता है।",
  next_journey: "अगली यात्रा", open_journey: "खोलें", other_journeys: "दूसरी यात्राएँ",
  q_check: "बुक करने से पहले देखें कि कोहरे में कनेक्शन कितनी बार छूटता है।", q_fog: "बड़े जंक्शनों पर आज रात का पूर्वानुमान।",
  q_missed: "क्या करें, क़दम दर क़दम।", missed_link: "ट्रेन छूट गई? आगे क्या करें",
  chk_title: "कनेक्शन जाँचें", chk_sub: "बुक करने से पहले: कोहरे वाली रात में यह कनेक्शन कितनी बार छूटेगा?",
  chk_first: "पहली ट्रेन", chk_go: "जाँचें", chk_safe_gap: (s, n) => `${s} पर कोहरे वाली रात में कम से कम ${n} मिनट रखें।`,
  chk_pick: (t) => `सबसे सुरक्षित: ${t}`, chk_none_safe: "कोहरे वाली रात में इनमें से कोई कनेक्शन सुरक्षित नहीं। पहले वाली ट्रेन के बारे में सोचें।",
  chk_fails: (p) => `कोहरे वाली ${p}% रातों में छूटता है`, chk_clear: (p) => `साफ़ रात में ${p}%`,
  v_safe: "सुरक्षित", v_tight: "कम समय", v_risky: "जोखिम", chk_track: "नज़र रखें", chk_best: "सबसे अच्छा",
  chk_note: "नमूना ट्रेनों पर सर्दियों की 4,000 सिम्युलेटेड रातों से अनुमान, असली ट्रेन इतिहास से नहीं।",
  chk_empty: "रूट और पहली ट्रेन चुनें, फिर जाँचें दबाएँ।",
  chk_note_real: "RailRadar से असली समय-सारणी (यात्रियों से मिली, अनौपचारिक)। कोहरे के प्रतिशत इन्हीं ट्रेनों पर सर्दियों की 4,000 सिम्युलेटेड रातों से अनुमान हैं, असली देरी के इतिहास से नहीं।",
  chk_find: "ट्रेनें खोजें", chk_station_ph: "नाम या कोड", chk_find_first: "तीनों स्टेशन लिखें और ट्रेनें खोजें दबाएँ।",
  chk_no_trains: (a, b) => `उस दिन ${a} से ${b} की कोई सीधी ट्रेन नहीं। दूसरी तारीख़ या दूसरा स्टेशन आज़माएँ।`,
  chk_unknown: (v) => `“${v}” से मिलता कोई स्टेशन नहीं।`,
  fog_title: "आज रात कोहरा", fog_sub: (a, b) => `हर स्टेशन के पास अनुमानित दृश्यता, ${a} से ${b} तक।`,
  fog_worst: (t) => `सबसे घना लगभग ${t} पर`, fog_lowest: (t) => `सबसे कम लगभग ${t} पर`, fog_window: (a, b) => `${a} से ${b} तक कोहरा`, fog_none: "कोहरे की उम्मीद नहीं",
  fog_yours: "आपकी यात्रा में", fog_unavailable: "अभी पूर्वानुमान उपलब्ध नहीं। नेटवर्क जाँचें और फिर कोशिश करें।",
  fog_legend: "हर खाना एक घंटा है, 18:00 से 10:00 तक।", fog_note: "यह मौसम का पूर्वानुमान है, वादा नहीं। कोहरा जल्दी बन या छँट सकता है।",
  vis: (m) => (m >= 1000 ? `${(m / 1000).toFixed(1)} किमी` : `${m} मीटर`),
  st_title: "स्टेशन", st_sub: "भारत का कोई भी स्टेशन देखें, या डेमो जंक्शनों पर ट्रेन बदलने का समय, सहायता और सुविधाएँ।",
  st_platforms: (n, src) => `लगभग ${n} प्लेटफ़ॉर्म${src ? ` · स्रोत: ${src}` : ""}`, st_change: (a, b) => `बदलने में ${a}–${b} मिनट`,
  st_changing: "यहाँ ट्रेन बदलना", st_usual: (n) => `आमतौर पर ${n} मिनट`, st_range: (a, b) => `हल्के सामान के साथ, प्लेटफ़ॉर्म के हिसाब से ${a} से ${b} मिनट`,
  st_luggage: (n) => `भारी सामान के साथ लगभग ${n} मिनट`, st_assisted: (n) => `सहायता की ज़रूरत हो तो लगभग ${n} मिनट`,
  st_learned: (n, m) => `${n} यात्रियों ने बताया कि उन्हें औसतन ${m} मिनट लगे।`,
  st_help: "सहायता वाली यात्रा के लिए", st_facilities: "इंतज़ार के दौरान", st_departures: "प्रस्थान", st_arrivals: "आगमन",
  st_to: "कहाँ तक", st_from: "कहाँ से", st_time: "समय", st_pf: "प्लेटफ़ॉर्म", st_fog: "आज रात का कोहरा देखें", st_sample: "डेमो के लिए नमूना जानकारी। स्टेशन स्टाफ़ से पुष्टि करें।",
  st_find: "भारत का कोई भी स्टेशन खोजें", st_find_ph: "नाम या कोड, जैसे वाराणसी या BSB", st_none: "इससे मिलता कोई स्टेशन नहीं।",
  st_corridor: "डेमो जंक्शन", st_more: "सबसे क़रीबी नतीजे। और लिखकर खोज छोटी करें।",
  st_real_t: "डेमो रूट पर नहीं", st_real_d: "Fog Mode की नमूना ट्रेनें यहाँ नहीं रुकतीं, इसलिए ट्रेन बदलने का समय या ट्रेनें नहीं दिखेंगी। असली ट्रेनें (RailRadar) चालू हों तो आप इस स्टेशन से होकर यात्रा प्लान कर सकते हैं।",
  st_sources: "स्टेशन सूची datameet और Wikidata से (दोनों CC0)। प्लेटफ़ॉर्म की संख्या Wikidata या Wikipedia से, सिर्फ़ जहाँ उपलब्ध हो।",
  st_state: (st, z) => [st, z ? `${z} ज़ोन` : ""].filter(Boolean).join(" · "),
  m_title: "ट्रेन छूट जाए तो", m_sub: "कोहरे वाली रातों में ऐसा अक्सर होता है। क्रम से ये करें।",
  m_yours: "आपकी यात्रा", m_yours_d: "दूसरी ट्रेनें यात्रा वाले पेज पर हैं। एक टैप में बदलें।",
  m_steps: [
    ["अगली ट्रेनें देखें", "Fog Mode में अपनी यात्रा खोलें: मंज़िल की अगली ट्रेनें और कितना समय बचा है, वहाँ दिखेगा।"],
    ["पूछताछ काउंटर पर पूछें", "पूछें कि क्या आप इसी टिकट पर बाद की ट्रेन से जा सकते हैं। नियम टिकट और बुकिंग पर निर्भर हैं, इसलिए चढ़ने से पहले पुष्टि करें।"],
    ["रिफ़ंड के विकल्प जानें", "अगर पहली ट्रेन बहुत देर से चली, तो शायद IRCTC पर TDR भरकर रिफ़ंड मिल सके। फ़ैसले से पहले वहाँ मौजूदा नियम पढ़ें।"],
    ["ज़रूरत हो तो मदद लें", "स्टेशन पर मदद के लिए Rail Madad 139 पर कॉल करें, व्हीलचेयर और कुली सहायता भी।"],
    ["गरम जगह पर इंतज़ार करें", "प्रतीक्षालय इस्तेमाल करें या कुछ घंटों के लिए रिटायरिंग रूम बुक करें। स्टेशन गाइड में सब लिखा है।"],
    ["परिवार को बताएँ", "यात्रा पर परिवार के लिए लिंक चालू करें, ताकि वे पहुँचने का नया समय देख सकें।"],
  ],
  m_links: "आधिकारिक लिंक", m_l1: "IRCTC: टिकट, TDR और रिफ़ंड", m_l2: "Rail Madad: मदद और शिकायत (139)", m_l3: "NTES: आधिकारिक रनिंग स्टेटस",
  m_note: "सामान्य मार्गदर्शन, रेलवे के आधिकारिक नियम नहीं। हमेशा रेलवे स्टाफ़ से पुष्टि करें।",
  p_title: "आपकी प्रोफ़ाइल", p_sub: "एक बार भरें, हर नई यात्रा इन्हीं से शुरू होगी।", p_saved: "सिर्फ़ इसी डिवाइस पर सहेजा जाता है।",
  p_lang: "भाषा", p_sleep_d: "नई यात्राएँ स्लीप मोड चालू के साथ शुरू करें।", p_save: "सहेजें", p_clear: "सहेजी जानकारी मिटाएँ",
  p_done: "प्रोफ़ाइल सहेजी गई", p_cleared: "सहेजी जानकारी मिट गई",
});

const PROFILE_KEY = "fogmode-profile";

function profile() {
  let p = {};
  try { p = JSON.parse(localStorage.getItem(PROFILE_KEY) || "{}") || {}; } catch (_) { p = {}; }
  return { contact: typeof p.contact === "string" ? p.contact : "", mobility: ["normal", "luggage", "assisted"].includes(p.mobility) ? p.mobility : "normal", sleep: !!p.sleep };
}

const pageHead = (title, sub, extra = "") => `<div class="page-head"><div><h1>${esc(title)}</h1><p>${esc(sub)}</p></div>${extra}</div>`;
const mobLabel = (m) => L(`mob_${m}`);
const VERDICT_ST = { safe: "ON_TRACK", tight: "WATCH", risky: "LIKELY_MISSED" };

// -- check a connection ---------------------------------------------------------------------------

function newCheck() {
  const lko = state.catalog.corridors.findIndex((c) => c.via === "LKO");
  return { corridor: lko >= 0 ? lko : 0, date: new Date(Date.now() + 86400000).toISOString().slice(0, 10),
    leg1: null, mobility: profile().mobility, trains: null, result: null, loading: false, error: "",
    real: false, from: "NDLS", via: "LKO", to: "GKP" };
}

// Sample routes, or (real trains) any three stations: From, Change at, To.
function chkRoute(k) {
  if (k.real) return { from: k.from, via: k.via, to: k.to, source: "railradar" };
  return state.catalog.corridors[k.corridor];
}
const CHK_STOPS = ["from", "via", "to"];

async function renderCheck() {
  // The real-trains switch needs to know whether this server has RailRadar on.
  if (!state.railradar) state.railradar = await api("/railradar").catch(() => ({ enabled: false }));
  if (!state.chk) { state.chk = newCheck(); await chkLoadTrains(false); }
  drawCheck();
  if (state.chk.real) CHK_STOPS.forEach((key) => chkShowName(key));
}

async function chkLoadTrains(draw = true) {
  const k = state.chk, c = chkRoute(k);
  k.trains = null; k.result = null; k.error = "";
  if (draw) drawCheck();
  try { k.trains = await api(`/trains?from=${c.from}&via=${c.via}&date=${k.date}${srcParam(c)}`); } catch (err) { k.trains = []; k.error = err.message; }
  if (!k.trains.some((t) => t.train_no === k.leg1)) k.leg1 = (k.trains.find((t) => t.train_no === "92411") || k.trains.find((t) => t.sched_dep.slice(11, 13) >= "19") || k.trains[0] || {}).train_no || null;
  if (k.real && !k.trains.length && !k.error) k.error = L("chk_no_trains", stationName(c.from), stationName(c.via));
  if (k.real) chkRefreshBudget();
  if (draw) drawCheck();
}

// Real trains: turn whatever was typed (a code, or a name) into station codes, then load the first trains.
async function chkFind() {
  const k = state.chk;
  k.error = "";
  for (const key of CHK_STOPS) {
    const typed = (k[key] || "").trim();
    const code = await resolveStation(typed);
    if (!code) { k.error = typed ? L("chk_unknown", typed) : L("codes_hint"); drawCheck(); return; }
    k[key] = code;
  }
  await chkLoadTrains();
}

async function resolveStation(typed) {
  if (!typed) return null;
  const up = typed.toUpperCase();
  if (/^[A-Z]{1,6}$/.test(up)) { await ensureStations([up]); if (state.stations[up]) return up; }
  const r = await api(`/stations?q=${encodeURIComponent(typed)}`).catch(() => ({ stations: [] }));
  const s = r.stations[0];
  if (s) state.stations[s.code] = state.stations[s.code] || s;
  return s ? s.code : null;
}

function chkRefreshBudget() {
  api("/railradar").then((rr) => { state.railradar = rr; const el = $("chk-budget"); if (el) el.textContent = chkBudgetText(); }).catch(() => undefined);
}
const chkBudgetText = () => {
  const rr = state.railradar || { enabled: false };
  return rr.enabled ? `${L("real_d")} ${L("rr_budget", rr.remaining, rr.limit)}` : L("rr_off");
};

// Typing in a station box: show the station's name under it, suggest matches, and forget old trains.
const chkTimers = {};
function chkStationInput(key, value) {
  const k = state.chk;
  k[key] = value;
  if (k.trains !== null || k.result) {
    k.trains = null; k.result = null; k.leg1 = null;
    const slot = $("chk-leg1-slot");
    if (slot) slot.innerHTML = chkFindButton();
    const res = $("chk-result");
    if (res) res.innerHTML = `<div class="notice">${icon("info")}${esc(L("chk_find_first"))}</div>`;
    const go = $("chk-go");
    if (go) go.disabled = true;
  }
  chkShowName(key);
  clearTimeout(chkTimers[key]);
  const q = value.trim();
  if (q.length < 2) return;
  chkTimers[key] = setTimeout(async () => {
    const r = await api(`/stations?q=${encodeURIComponent(q)}`).catch(() => ({ stations: [] }));
    const list = $(`chk-list-${key}`);
    if (!list || (state.chk[key] || "").trim() !== q) return;
    r.stations.forEach((s) => { state.stations[s.code] = state.stations[s.code] || s; });
    list.innerHTML = r.stations.map((s) => `<option value="${esc(s.code)}">${esc(stationName(s.code))}</option>`).join("");
  }, 200);
}

async function chkShowName(key) {
  const el = $(`chk-n-${key}`);
  if (!el) return;
  const c = (state.chk[key] || "").trim().toUpperCase();
  el.textContent = codeName(c);
  if (!/^[A-Z]{1,6}$/.test(c) || state.stations[c]) return;
  await ensureStations([c]);
  if ($(`chk-n-${key}`) && (state.chk[key] || "").trim().toUpperCase() === c) $(`chk-n-${key}`).textContent = codeName(c);
}

const chkFindButton = () => `<button type="button" class="btn" data-action="chk-find">${icon("search")}${esc(L("chk_find"))}</button>`;

async function chkRun() {
  const k = state.chk, c = chkRoute(k);
  if (!k.leg1) return;
  k.loading = true; k.error = ""; drawCheck();
  try {
    k.result = await api(`/check?from=${c.from}&via=${c.via}&to=${c.to}&date=${k.date}&leg1_train=${k.leg1}&mobility=${k.mobility}${srcParam(c)}`);
  } catch (err) { k.error = err.message; }
  k.loading = false;
  if (k.real) chkRefreshBudget();
  drawCheck();
  const r = $("chk-result");
  if (r && k.result) r.scrollIntoView({ behavior: "smooth", block: "start" });
}

function drawCheck() {
  const k = state.chk;
  const rr = state.railradar || { enabled: false };
  const opt = (v, label, sel) => `<option value="${esc(v)}" ${sel ? "selected" : ""}>${esc(label)}</option>`;
  const trains = k.trains == null ? (k.real && !k.loading ? chkFindButton() : `<select class="input" disabled><option>…</option></select>`)
    : `<select class="input" id="chk-leg1">${k.trains.map((t) => opt(t.train_no, `${t.train_no} ${t.train_name} · ${hhmm(t.sched_dep)} → ${hhmm(t.sched_arr)}`, t.train_no === k.leg1)).join("")}</select>`;
  const stop = (key, label, ph) => `
    <label class="field"><span>${esc(L(label))}</span>
      <input class="input" id="chk-${key}" data-chk="${key}" value="${esc(k[key])}" placeholder="${esc(ph)}" list="chk-list-${key}"
        autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="40">
      <datalist id="chk-list-${key}"></datalist><span class="hint" id="chk-n-${key}"></span></label>`;
  const route = k.real
    ? `<div class="chk-stops grid-3">${stop("from", "from_code", "NDLS")}${stop("via", "via_code", "LKO")}${stop("to", "to_code", "GKP")}</div>`
    : `<label class="field"><span>${esc(L("route"))}</span><select class="input" id="chk-corridor">${state.catalog.corridors.map((c, i) =>
        opt(i, `${stationName(c.from)} → ${stationName(c.to)}`, i === k.corridor)).join("")}</select></label>`;
  const empty = k.real && k.trains == null ? L("chk_find_first") : L("chk_empty");
  $("view").innerHTML = `
    ${pageHead(L("chk_title"), L("chk_sub"))}
    <form class="card card-pad check-form ${k.real ? "real" : ""}" data-form="check">
      <label class="switch chk-real"><input type="checkbox" id="chk-real" ${k.real ? "checked" : ""} ${rr.enabled ? "" : "disabled"}>
        <span class="switch-text"><strong>${esc(L("real_t"))}</strong><span id="chk-budget">${esc(chkBudgetText())}</span></span></label>
      ${route}
      <label class="field"><span>${esc(L("date"))}</span><input type="date" class="input" id="chk-date" value="${esc(k.date)}"></label>
      <label class="field wide"><span>${esc(L("chk_first"))}</span><span id="chk-leg1-slot">${trains}</span></label>
      <label class="field"><span>${esc(L("travelling"))}</span><select class="input" id="chk-mob">${["normal", "luggage", "assisted"].map((m) => opt(m, mobLabel(m), m === k.mobility)).join("")}</select></label>
      <button type="submit" class="btn btn-primary" id="chk-go" ${k.loading || !k.leg1 ? "disabled" : ""}>${icon("shield")}${esc(L("chk_go"))}</button>
    </form>
    <p class="form-error" role="alert">${esc(k.error)}</p>
    <div id="chk-result">${k.result ? checkResultHtml(k.result) : k.loading ? `<div class="skeleton" style="height:260px"></div>` : `<div class="notice">${icon("info")}${esc(empty)}</div>`}</div>`;
  if (k.real) CHK_STOPS.forEach((key) => { const el = $(`chk-n-${key}`); if (el) el.textContent = codeName(k[key]); });
}

function checkResultHtml(r) {
  const best = r.options.find((o) => o.train_no === r.recommended);
  const via = stationName(r.station.code);
  return `
    <section class="check-summary ${best ? "ok" : "bad"}">
      ${signal(best ? "ON_TRACK" : "LIKELY_MISSED")}
      <div><div class="headline">${esc(L("chk_safe_gap", via, r.safe_gap_min))}</div>
        <div class="subline">${best ? esc(L("chk_pick", `${best.train_no} ${best.train_name}, ${hhmm(best.sched_dep)}`)) : esc(L("chk_none_safe"))}</div></div>
    </section>
    <section class="card">
      <div class="card-head"><h2>${icon("train")}${esc(L("conn_from", via, stationName(r.options[0] ? r.options[0].to_code : "")))}</h2>
        <span class="muted small">${esc(L("first_from", stationName(r.leg1.from_code)))}: ${esc(r.leg1.train_no)} · ${hhmm(r.leg1.sched_arr)}</span></div>
      <div class="check-list">${r.options.map((o) => {
        const p = Math.round(o.p_fog * 100), st = VERDICT_ST[o.verdict];
        const pTxt = (x) => (x > 0 && x < 0.005 ? "<1" : String(Math.round(x * 100)));
        return `
        <div class="check-row v-${o.verdict} ${o.train_no === r.recommended ? "best" : ""}">
          <div class="cr-train"><span class="t-no">${esc(o.train_no)}</span> <strong>${esc(o.train_name)}</strong>
            ${o.train_no === r.recommended ? `<span class="chip accent">${icon("check")}${esc(L("chk_best"))}</span>` : ""}
            <span class="cr-times">${hhmm(o.sched_dep)} → ${hhmm(o.sched_arr)}${o.dep_platform ? ` · pf ${esc(o.dep_platform)}` : ""} · ${esc(L("gap", o.gap_min))}</span></div>
          <div class="cr-meter">
            <div class="meter" role="img" aria-label="${esc(L("chk_fails", pTxt(o.p_fog)))}"><span style="width:${Math.max(p, 1)}%"></span></div>
            <div class="cr-p"><strong>${esc(L("chk_fails", pTxt(o.p_fog)))}</strong><span>${esc(L("chk_clear", pTxt(o.p_clear)))}</span></div>
          </div>
          <div class="cr-end">
            <span class="badge st-${st}"><span class="lamp"></span>${esc(L(`v_${o.verdict}`))}</span>
            <button type="button" class="btn btn-sm" data-action="chk-track" data-value="${esc(o.train_no)}|${esc(o.date)}">${icon("eye")}${esc(L("chk_track"))}</button>
          </div>
        </div>`;
      }).join("")}</div>
    </section>
    <p class="muted small">${esc(L(state.chk && state.chk.real ? "chk_note_real" : "chk_note"))}</p>`;
}

function chkTrack(val) {
  // Hand the chosen pair to the journey wizard, at the alerts step.
  const k = state.chk, r = k.result;
  const w = newWizard("live");
  Object.assign(w, { corridor: k.corridor, date: k.date, trains: k.trains, conns: r.options, leg1: k.leg1, leg2: val, mobility: k.mobility, step: 3 });
  if (k.real) Object.assign(w, { real: true, from: k.from, via: k.via, to: k.to });
  state.wiz = w;
  location.hash = "#/new";
}

// -- fog tonight ---------------------------------------------------------------------------------

async function renderFog() {
  $("view").innerHTML = `${pageHead(L("fog_title"), "")}<div class="skeleton" style="height:320px"></div>`;
  const [fog, trips] = await Promise.all([api("/fog"), api("/trips").catch(() => [])]);
  const mine = new Set();
  trips.filter((t) => !TERMINAL.has(t.state)).forEach((t) => t.route.split(" → ").forEach((c) => mine.add(c)));
  const fogLbl = (l) => L(`fog_${l.replace(" ", "_")}`);
  const rows = fog.stations.map((s) => {
    const name = state.lang === "hi" && s.name_hi ? s.name_hi : s.name;
    if (!s.available) return `<div class="fog-row"><div class="fr-name"><a href="#/station/${esc(s.code)}">${esc(name)}</a><span class="code">${esc(s.code)}</span></div><div class="muted small">–</div></div>`;
    const st = { "dense fog": "LIKELY_MISSED", fog: "AT_RISK", mist: "WATCH", clear: "ON_TRACK" }[s.worst.label];
    return `
      <div class="fog-row">
        <div class="fr-name"><a href="#/station/${esc(s.code)}">${esc(name)}</a><span class="code">${esc(s.code)}</span>
          ${mine.has(s.code) ? `<span class="chip accent">${icon("train")}${esc(L("fog_yours"))}</span>` : ""}</div>
        <div class="fr-worst"><span class="badge st-${st}"><span class="lamp"></span>${esc(fogLbl(s.worst.label))}</span>
          <span class="mono">${esc(L("vis", s.worst.visibility_m))}</span><span class="muted small">${esc(L(s.worst.label === "clear" ? "fog_lowest" : "fog_worst", hhmm(s.worst.time)))}</span></div>
        <div class="fr-strip" aria-label="${esc(s.fog_from ? L("fog_window", hhmm(s.fog_from), hhmm(s.fog_until)) : L("fog_none"))}">
          ${s.hours.map((h) => `<i class="fv-${h.label.replace(" ", "-")}" title="${esc(`${hhmm(h.time)} · ${fogLbl(h.label)} · ${L("vis", h.visibility_m)}`)}"></i>`).join("")}</div>
        <div class="fr-window small">${esc(s.fog_from ? L("fog_window", hhmm(s.fog_from), hhmm(s.fog_until)) : L("fog_none"))}</div>
      </div>`;
  }).join("");
  $("view").innerHTML = `
    ${pageHead(L("fog_title"), L("fog_sub", hhmm(fog.from), hhmm(fog.until)))}
    ${fog.available ? `
      <section class="card fog-card">
        <div class="fog-legend small"><span>${esc(L("fog_legend"))}</span>
          ${["clear", "mist", "fog", "dense fog"].map((l) => `<span class="lg"><i class="fv-${l.replace(" ", "-")}"></i>${esc(fogLbl(l))}</span>`).join("")}</div>
        ${rows}
      </section>
      <p class="muted small">${esc(L("fog_note"))} <span class="attribution">Weather data by <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo.com</a> (CC BY 4.0)</span></p>`
      : `<div class="notice warn">${icon("wifi-off")}${esc(L("fog_unavailable"))}</div>`}`;
}

// -- stations ------------------------------------------------------------------------------------

function renderStations() {
  const list = state.catalog.stations;
  $("view").innerHTML = `
    ${pageHead(L("st_title"), L("st_sub"))}
    <section class="card card-pad station-find">
      <label class="field"><span>${esc(L("st_find"))}</span>
        <span class="search-box">${icon("search")}<input class="input" type="search" id="station-q" placeholder="${esc(L("st_find_ph"))}" autocomplete="off" maxlength="40" aria-controls="station-results"></span></label>
      <div id="station-results" class="link-list" aria-live="polite"></div>
    </section>
    <div class="section-title sm"><h2>${esc(L("st_corridor"))}</h2></div>
    <div class="station-grid">${list.map((s) => `
      <a class="station-card" href="#/station/${esc(s.code)}">
        <span class="sc-code">${esc(s.code)}</span>
        <span class="sc-name">${esc(stationName(s.code))}</span>
        <span class="sc-meta">${esc(L("st_change", s.transfer_min, s.transfer_max))}</span>
        ${s.platforms ? `<span class="sc-meta small">${esc(platformsText(s))}</span>` : ""}
        ${icon("chevron-right")}
      </a>`).join("")}</div>
    <p class="muted small">${esc(L("st_sample"))} ${esc(L("st_sources"))}</p>`;
  let timer = 0;
  let seq = 0;
  $("station-q").addEventListener("input", (e) => {
    clearTimeout(timer);
    const q = e.target.value.trim();
    timer = setTimeout(async () => {
      const mine = ++seq;
      const out = $("station-results");
      if (!q) { out.innerHTML = ""; return; }
      const r = await api(`/stations?q=${encodeURIComponent(q)}`).catch(() => ({ stations: [] }));
      if (mine !== seq || !$("station-results")) return;
      out.innerHTML = r.stations.length ? r.stations.map((s) => `
        <a href="#/station/${esc(s.code)}"><span><span class="mono">${esc(s.code)}</span> ${esc(state.lang === "hi" && s.name_hi ? s.name_hi : s.name)}</span>
          <span class="muted small">${esc([L("st_state", s.state, s.zone), platformsText(s)].filter(Boolean).join(" · "))}</span>${icon("chevron-right")}</a>`).join("")
        + (r.stations.length >= 12 ? `<p class="muted small">${esc(L("st_more"))}</p>` : "")
        : `<p class="muted small">${esc(L("st_none"))}</p>`;
    }, 180);
  });
}

async function renderStation(code) {
  $("view").innerHTML = `<div class="skeleton" style="height:360px"></div>`;
  const v = await api(`/stations/${code}`);
  if (location.hash.toUpperCase() !== `#/STATION/${code.toUpperCase()}`) return undefined; // moved on meanwhile
  const s = v.station;
  state.stations[s.code] = state.stations[s.code] || s;
  if (!v.in_sample) return renderDirectoryStation(s);
  const list = (items) => `<ul class="why-list">${items.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>`;
  const table = (rows, otherLabel) => `<div class="table-scroll"><table class="table"><thead><tr><th>${esc(L("st_time"))}</th><th>Train</th><th>${esc(otherLabel)}</th><th>${esc(L("st_pf"))}</th></tr></thead>
    <tbody>${rows.map((r) => `<tr><td class="mono">${esc(r.time)}</td><td><span class="mono">${esc(r.train_no)}</span> ${esc(r.name)}</td><td>${esc(stationName(r.station))}</td><td class="mono">${esc(r.platform || "–")}</td></tr>`).join("")}</tbody></table></div>`;
  $("view").innerHTML = `
    <div class="trip-head">
      <div>
        <a class="back" href="#/stations">${icon("arrow-left")}${esc(L("st_title"))}</a>
        <h1>${esc(stationName(s.code))} <span class="code-tag">${esc(s.code)}</span></h1>
        <div class="meta">${s.platforms ? `<span>${esc(platformsText(s))}</span><span>·</span>` : ""}<a href="#/fog">${icon("fog")} ${esc(L("st_fog"))}</a></div>
      </div>
    </div>
    <div class="station-layout">
      <div class="stack-lg">
        <section class="card">
          <div class="card-head"><h2>${icon("swap")}${esc(L("st_changing"))}</h2></div>
          <div class="card-body">
            <div class="stats three">
              <div><div class="k">${esc(L("mob_normal"))}</div><div class="v">${s.transfer_typical}<small>${esc(L("min"))}</small></div></div>
              <div><div class="k">${esc(L("mob_luggage"))}</div><div class="v">${Math.round(s.transfer_typical * 1.3)}<small>${esc(L("min"))}</small></div></div>
              <div><div class="k">${esc(L("mob_assisted"))}</div><div class="v">${Math.round(s.transfer_typical * 1.6)}<small>${esc(L("min"))}</small></div></div>
            </div>
            <p class="muted small" style="margin-top:12px">${esc(L("st_range", s.transfer_min, s.transfer_max))}.${v.learned ? ` ${esc(L("st_learned", v.learned.reports, v.learned.mean_min))}` : ""}</p>
          </div>
        </section>
        ${s.facilities ? `<section class="card"><div class="card-head"><h2>${icon("clock")}${esc(L("st_facilities"))}</h2><span class="muted small">${esc(L("st_sample"))}</span></div>
          <div class="card-body">${list(s.facilities[state.lang] || s.facilities.en)}</div></section>` : ""}
        ${s.access ? `<section class="card"><div class="card-head"><h2>${icon("access")}${esc(L("st_help"))}</h2><span class="muted small">${esc(L("st_sample"))}</span></div>
          <div class="card-body">${list(s.access[state.lang] || s.access.en)}</div></section>` : ""}
      </div>
      <div class="stack-lg">
        ${v.departures.length ? `<section class="card"><div class="card-head"><h2>${icon("train")}${esc(L("st_departures"))}</h2><span class="muted small">${esc(L("sample_pill"))}</span></div>${table(v.departures, L("st_to"))}</section>` : ""}
        ${v.arrivals.length ? `<section class="card"><div class="card-head"><h2>${icon("train")}${esc(L("st_arrivals"))}</h2><span class="muted small">${esc(L("sample_pill"))}</span></div>${table(v.arrivals, L("st_from"))}</section>` : ""}
      </div>
    </div>`;
}

function renderDirectoryStation(s) {
  const name = state.lang === "hi" && s.name_hi ? s.name_hi : s.name;
  const other = state.lang === "hi" ? s.name : s.name_hi;
  const meta = [L("st_state", s.state, s.zone), platformsText(s)].filter(Boolean);
  $("view").innerHTML = `
    <div class="trip-head">
      <div>
        <a class="back" href="#/stations">${icon("arrow-left")}${esc(L("st_title"))}</a>
        <h1>${esc(name)} <span class="code-tag">${esc(s.code)}</span></h1>
        ${other && other !== name ? `<p class="muted">${esc(other)}</p>` : ""}
        ${meta.length ? `<div class="meta">${meta.map((m) => `<span>${esc(m)}</span>`).join("<span>·</span>")}</div>` : ""}
      </div>
    </div>
    <div class="narrow">
      <div class="notice">${icon("info")}<div><strong>${esc(L("st_real_t"))}</strong><p>${esc(L("st_real_d"))}</p></div></div>
      <p class="muted small" style="margin-top:12px">${esc(L("st_sources"))}</p>
    </div>`;
}

// -- if you miss a train -------------------------------------------------------------------------

async function renderMissed() {
  const trips = await api("/trips").catch(() => []);
  const hit = trips.find((t) => ["AT_RISK", "LIKELY_MISSED", "MISSED"].includes(t.state) && t.mode === "live")
    || trips.find((t) => ["AT_RISK", "LIKELY_MISSED", "MISSED"].includes(t.state));
  const links = [["https://www.irctc.co.in/", L("m_l1")], ["https://railmadad.indianrailways.gov.in/", L("m_l2")], ["https://enquiry.indianrail.gov.in/mntes/", L("m_l3")]];
  $("view").innerHTML = `
    <div class="narrow">
      ${pageHead(L("m_title"), L("m_sub"))}
      ${hit ? `<button class="next-trip compact st-${esc(hit.state)}" data-action="open" data-id="${esc(hit.trip_id)}">
          <span class="nt-signal">${signal(hit.state)}</span>
          <span class="nt-main"><span class="t-kind">${esc(L("m_yours"))}</span>
            <span class="nt-route">${esc(stationName(hit.route.split(" → ")[0]))} ${icon("arrow-right")} ${esc(stationName(hit.route.split(" → ")[2]))}</span>
            <span class="t-via">${esc(L("m_yours_d"))}</span></span>
          <span class="nt-open">${esc(L("open_journey"))}${icon("arrow-right")}</span></button>` : ""}
      <ol class="steps vertical">${L("m_steps").map(([t, d], i) => `<li><span class="n">${i + 1}</span><div><h3>${esc(t)}</h3><p>${esc(d)}</p></div></li>`).join("")}</ol>
      <section class="card">
        <div class="card-head"><h2>${icon("external")}${esc(L("m_links"))}</h2></div>
        <div class="link-list">${links.map(([u, t]) => `<a href="${u}" target="_blank" rel="noopener">${esc(t)}<span class="muted small">${esc(u.replace("https://", "").replace(/\/$/, ""))}</span>${icon("external")}</a>`).join("")}</div>
      </section>
      <p class="muted small">${esc(L("m_note"))}</p>
    </div>`;
}

// -- profile -------------------------------------------------------------------------------------

function renderProfile() {
  const p = state.profileDraft || profile();
  state.profileDraft = p;
  $("view").innerHTML = `
    <div class="narrow">
      ${pageHead(L("p_title"), L("p_sub"))}
      <form class="card card-pad stack-lg" data-form="profile" autocomplete="off">
        <div class="field"><span class="field-label">${esc(L("p_lang"))}</span>
          <div class="choice-grid" role="radiogroup">
            ${choice("prof-lang", "en", state.lang === "en", "globe", "English", null)}
            ${choice("prof-lang", "hi", state.lang === "hi", "globe", "हिन्दी", null)}
          </div></div>
        <label class="field"><span>${esc(L("contact"))}</span>
          <input class="input" type="text" id="prof-contact" value="${esc(p.contact)}" placeholder="${esc(L("contact_ph"))}" inputmode="email">
          <span class="hint">${esc(L("contact_hint"))}</span></label>
        <div class="field"><span class="field-label">${esc(L("travelling"))}</span>
          <div class="choice-grid" role="radiogroup">
            ${choice("prof-mob", "normal", p.mobility === "normal", "bag", L("mob_normal"), L("mob_normal_sub"))}
            ${choice("prof-mob", "luggage", p.mobility === "luggage", "luggage", L("mob_luggage"), L("mob_luggage_sub"))}
            ${choice("prof-mob", "assisted", p.mobility === "assisted", "access", L("mob_assisted"), L("mob_assisted_sub"))}
          </div></div>
        <label class="switch"><input type="checkbox" id="prof-sleep" ${p.sleep ? "checked" : ""}>
          <span class="switch-text"><strong>${esc(L("sleep_t"))}</strong><span>${esc(L("p_sleep_d"))}</span></span></label>
        <div class="wizard-nav">
          <button type="button" class="btn btn-ghost" data-action="prof-clear">${icon("trash")}${esc(L("p_clear"))}</button>
          <button type="submit" class="btn btn-primary">${icon("check")}${esc(L("p_save"))}</button>
        </div>
        <p class="muted small">${icon("info")} ${esc(L("p_saved"))}</p>
      </form>
    </div>`;
}

async function consumerClick(a, val) {
  switch (a) {
    case "chk-track": chkTrack(val); return true;
    case "chk-find": chkFind(); return true;
    case "prof-mob":
      state.profileDraft.contact = $("prof-contact").value;
      state.profileDraft.mobility = val;
      renderProfile();
      return true;
    case "prof-lang":
      state.profileDraft.contact = $("prof-contact").value;
      if (val !== state.lang) await toggleLang();
      return true;
    case "prof-clear":
      localStorage.removeItem(PROFILE_KEY); state.profileDraft = null; toast(L("p_cleared")); renderProfile(); return true;
    default: return false;
  }
}

async function consumerChange(t) {
  const k = state.chk;
  if (t.id === "chk-real") {
    k.real = t.checked; k.result = null; k.error = "";
    if (k.real) { k.trains = null; k.leg1 = null; drawCheck(); CHK_STOPS.forEach((key) => chkShowName(key)); } else await chkLoadTrains();
    return true;
  }
  if (t.id === "chk-corridor") { k.corridor = Number(t.value); await chkLoadTrains(); return true; }
  if (t.dataset.chk) return true; // typing is handled on input
  if (t.id === "chk-date") {
    k.date = t.value;
    if (k.real && k.trains == null) { k.result = null; drawCheck(); } else await chkLoadTrains();
    return true;
  }
  if (t.id === "chk-leg1") { k.leg1 = t.value; k.result = null; drawCheck(); return true; }
  if (t.id === "chk-mob") { k.mobility = t.value; if (k.result) await chkRun(); return true; }
  if (t.id === "prof-sleep") { state.profileDraft.sleep = t.checked; return true; }
  return false;
}

function consumerSubmit(f) {
  if (f.dataset.form === "check") { if (state.chk.real && !state.chk.leg1) chkFind(); else chkRun(); return true; }
  if (f.dataset.form === "profile") {
    const p = { ...state.profileDraft, contact: $("prof-contact").value.trim() };
    localStorage.setItem(PROFILE_KEY, JSON.stringify(p));
    state.profileDraft = null;
    toast(L("p_done"));
    renderProfile();
    return true;
  }
  return false;
}

init().catch((err) => {
  $("view").innerHTML = `<div class="card empty-state"><h2>Could not reach Fog Mode</h2><p>${esc(err.message)}</p></div>`;
});
