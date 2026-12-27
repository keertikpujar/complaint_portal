"""Language support: English, Kannada and Hindi.

How it works
  * Every text in the pages is written in English inside  _("...")  (templates and app.py).
  * translations.py holds the Kannada and Hindi version of each English text.
  * The language is chosen with the switch in the top bar (it visits /lang/kn, /lang/hi or /lang/en)
    and remembered in a cookie. English is the default.
  * A text that has no translation yet is simply shown in English, so a missing word never breaks a page.

To add a language later: add it to LANGS, add a column to every entry in translations.py
(and a font in static/style.css if its script needs one).
"""
import re

from flask import g, has_request_context

from translations import TRANSLATIONS

LANGS = {"en": "English", "kn": "ಕನ್ನಡ", "hi": "हिन्दी"}      # code -> name written in its own script
COOKIE = "gp_lang"
_INDEX = {"kn": 0, "hi": 1}

MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    "kn": ["ಜನವರಿ", "ಫೆಬ್ರವರಿ", "ಮಾರ್ಚ್", "ಏಪ್ರಿಲ್", "ಮೇ", "ಜೂನ್", "ಜುಲೈ", "ಆಗಸ್ಟ್", "ಸೆಪ್ಟೆಂಬರ್", "ಅಕ್ಟೋಬರ್", "ನವೆಂಬರ್", "ಡಿಸೆಂಬರ್"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
}

# Texts the browser scripts need (maps, pickers, "same problem" box). Sent to the page once, see base.html.
JS_KEYS = [
    "All states / UTs", "Select state / UT", "All districts", "Select district", "All taluks / blocks",
    "Select taluk / block", "All gram panchayats", "Select gram panchayat", "Directly under the district panchayat",
    "Loading states...", "Loading districts...", "Loading taluks...", "Loading gram panchayats...",
    "Could not load the list. Please check your connection and try again.",
    "Location permission was blocked. Allow location for this site in your browser settings and try again.",
    "Your device could not find its position. Try again outdoors or with GPS turned on.",
    "Finding your location took too long. Please try again.",
    "Problem location", "Complaint location", "Pin set: {lat}, {lng}", "(about {m} m accuracy)", "No location pin yet.",
    "Is it one of these Gram Panchayats?", "Could not reach the server. Please choose the area yourself.",
    "Could not detect the area. Please choose it from the lists.", "not available", "not used in this state",
    "choose manually", "please choose", "Ward {n}",
    "Area detected from the pin. Please check the Gram Panchayat and ward below ({detail}).",
    "Area detected from the pin. Please check the Gram Panchayat and ward below (the ward could not be detected, please choose it).",
    "Part of the area was detected. Please choose the rest from the lists.",
    "Could not match this spot to a Gram Panchayat. Please choose the area from the lists.",
    "Could not match this spot to a Gram Panchayat. You can still submit the complaint for {registered}.",
    "Could not reach the server. You can still submit the complaint for your registered Gram Panchayat.",
    "Could not detect the area. You can still submit the complaint for your registered Gram Panchayat.",
    "not detected",
    "This location is in {detected} Gram Panchayat. You can file complaints only for {registered}.",
    "Location matches your registered Gram Panchayat ({registered}). Please check the ward ({detail}).",
    "Location matches your registered Gram Panchayat ({registered}). Please choose the ward.",
    "This browser cannot detect your location.", "Detecting your location...", "Could not detect your location.",
    "Speak", "Stop", "Listening...", "Stopped.", "{n} / {max} characters",
    "Voice input is not supported in this browser. You can still type your complaint.",
    "Microphone permission was blocked. Allow microphone access in your browser settings and try again.",
    "No speech was heard. Please speak clearly near the microphone and try again.",
    "No internet connection or speech service is unreachable. Please check your connection or type your complaint.",
    "This speaking language is not available in your browser. Try another language or type your complaint.",
    "No microphone was found on your device. Please connect a microphone or type your complaint.",
    "Voice input stopped due to an error. Please try again or type your complaint.",
    "Maximum {max} characters reached. Voice input stopped.",
    "Could not start voice input. Please try again or type your complaint.",
    "Same problem, add me", "Your complaint", "You added yourself", "View", "Filed {date}",
    "{n} person", "{n} people", "Charts need an internet connection.",
    "Received", "Submitted", "Assigned", "In Progress", "Resolved", "Rejected",
]

# English sentences that contain {words}: used to translate notifications and timeline notes that were
# saved in English in the database. Longest first, so the most specific sentence wins.
_DYNAMIC = sorted(
    [k for k in TRANSLATIONS if "{" in k and k != "Complaint {ref}" and any(k.startswith(p) for p in (
        "New complaint", "Your complaint", "You were added to complaint {ref}. You will get",
        "Another citizen", "Complaint {ref}", "Complaint registered", "Status changed", "Assigned to {name}"))],
    key=len, reverse=True)
_PATTERNS = []
for _key in _DYNAMIC:
    _rx = re.escape(_key)
    _rx = re.sub(r"\\\{(\w+)\\\}", lambda m: "(?P<%s>.+?)" % m.group(1), _rx)
    _PATTERNS.append((re.compile("^" + _rx + "$", re.S), _key))


def pick_language(request):
    """Language of this visitor: ?lang=xx, else the cookie, else English."""
    for code in (request.args.get("lang"), request.cookies.get(COOKIE)):
        if code in LANGS:
            return code
    return "en"


def current_lang():
    return g.get("lang", "en") if has_request_context() else "en"


def _lookup(text, lang):
    entry = TRANSLATIONS.get(text)
    if not entry or lang not in _INDEX:
        return text
    return entry[_INDEX[lang]] or text


def _(text, **values):
    """Translate an English text into the visitor's language and fill in the {words}."""
    out = _lookup(text, current_lang())
    if values:
        try:
            out = out.format_map(values)
        except (KeyError, IndexError, ValueError):
            out = text.format_map(values)
    return out


def people(n):
    """'1 person' / '3 people' in the visitor's language."""
    return _("{n} person" if n == 1 else "{n} people", n=n)


def translate_message(message):
    """Translate a notification or timeline note that was stored in English. Names and typed remarks stay as they are."""
    lang = current_lang()
    if not message or lang == "en":
        return message
    main, sep, remark = message.partition(" Remark: ")
    out = _translate_sentence(main, lang)
    if sep:
        out += " " + _lookup("Remark: {remark}", lang).format(remark=remark)
    return out


def _translate_sentence(text, lang):
    for rx, key in _PATTERNS:
        m = rx.match(text)
        if m:
            values = {k: _lookup(v, lang) for k, v in m.groupdict().items()}   # 'Water Supply', 'Resolved' ...
            return _lookup(key, lang).format_map(values)
    return _lookup(text, lang)


def month_name(month, lang, short=False):
    name = MONTHS.get(lang, MONTHS["en"])[month - 1]
    return name[:3] if short and lang == "en" else name


def js_strings(lang):
    """{English text: text in the visitor's language} for the browser scripts."""
    return {k: _lookup(k, lang) for k in JS_KEYS}
