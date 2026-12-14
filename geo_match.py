"""
Turns the address of a map pin into State > District > Taluk > Gram Panchayat (+ a ward suggestion).

How it works
  1. The browser (Google Geocoder) or the server (OpenStreetMap Nominatim) turns latitude/longitude into
     a bag of place names, for example ["Karnataka", "Bengaluru Urban", "Hosakote", "Nandagudi", ...].
  2. match_address() compares those names with the official Local Government Directory in data/directory.db,
     one level at a time, and only keeps a level when the match is convincing.
  3. suggest_ward() reads "Ward 12" if the address contains it, otherwise looks at the ward chosen by
     citizens for complaints already pinned close by.

No open data set with ward boundaries exists for all of India, so the ward is a suggestion that the
citizen confirms; every other level is filled in only when the name matches clearly.
"""
import json
import math
import re
import urllib.parse
import urllib.request
from difflib import SequenceMatcher

import directory

# ---------------------------------------------------------------- name cleaning
# old / alternative spellings -> the spelling used for comparing
ALIASES = {
    "bangalore": "bengaluru", "bengalore": "bengaluru", "mysore": "mysuru", "mangalore": "mangaluru",
    "belgaum": "belagavi", "bijapur": "vijayapura", "gulbarga": "kalaburagi", "shimoga": "shivamogga",
    "tumkur": "tumakuru", "chikmagalur": "chikkamagaluru", "chikmagaluru": "chikkamagaluru",
    "hubli": "hubballi", "bellary": "ballari", "davangere": "davanagere", "chamrajnagar": "chamarajanagar",
    "chikballapura": "chikballapur", "chickballapur": "chikballapur",
    "dakshina": "dakshin", "kannada": "kannad", "uttara": "uttar",
    "bombay": "mumbai", "poona": "pune", "madras": "chennai", "calcutta": "kolkata", "gurgaon": "gurugram",
    "allahabad": "prayagraj", "trivandrum": "thiruvananthapuram", "cochin": "kochi", "calicut": "kozhikode",
    "vizag": "visakhapatnam", "orissa": "odisha", "uttaranchal": "uttarakhand", "pondicherry": "puducherry",
    "ahmadabad": "ahmedabad", "baroda": "vadodara", "mewat": "nuh", "hyderabad": "hyderabad",
    "ernakulam": "ernakulam", "alleppey": "alappuzha", "quilon": "kollam", "cannanore": "kannur",
    "palghat": "palakkad", "tanjore": "thanjavur", "trichy": "tiruchirappalli", "tuticorin": "thoothukudi",
    "nasik": "nashik", "jalgaon": "jalgaon", "kanpur": "kanpur", "bhubaneshwar": "bhubaneswar",
}
# words that carry no information about WHICH place it is
STOP = {"district", "dist", "taluk", "taluka", "tehsil", "tahsil", "tahasil", "block", "mandal", "gram",
        "panchayat", "gp", "village", "of", "the", "division", "subdistrict", "sub", "city", "municipality",
        "nct", "ward", "no"}


def norm(text):
    text = (text or "").lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    tokens = []
    for t in text.split():
        t = ALIASES.get(t, t)
        if t not in STOP:
            tokens.append(t)
    return " ".join(tokens)


def similarity(a, b):
    """0..1 how alike two already-normalised names are."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ta, tb = set(a.split()), set(b.split())
    if ta and tb and (ta <= tb or tb <= ta) and min(len(a), len(b)) >= 4:
        return 0.9
    ratio = SequenceMatcher(None, a, b)
    if ratio.real_quick_ratio() < 0.6 or ratio.quick_ratio() < 0.6:
        return 0.0
    return ratio.ratio()


def best(candidates, options, threshold):
    """Best (option, score) for a list of candidate texts. `options` = [{'code','name'}]."""
    cands = [c for c in {norm(c) for c in candidates} if c]
    top, top_score = None, 0.0
    runner = 0.0
    for opt in options:
        n = opt.get("_norm") or norm(opt["name"])
        score = max((similarity(c, n) for c in cands), default=0.0)
        if score > top_score:
            runner, top, top_score = top_score, opt, score
        elif score > runner:
            runner = score
    if top is None or top_score < threshold:
        return None, top_score, runner
    return top, top_score, runner


def ranked(candidates, options, limit=4, floor=0.6):
    cands = [c for c in {norm(c) for c in candidates} if c]
    scored = []
    for opt in options:
        n = norm(opt["name"])
        s = max((similarity(c, n) for c in cands), default=0.0)
        if s >= floor:
            scored.append((s, opt))
    scored.sort(key=lambda x: -x[0])
    return [o for _, o in scored[:limit]]


# ---------------------------------------------------------------- address -> names
SKIP_TYPES = {"country", "postal_code", "postal_code_suffix", "route", "street_number", "street_address",
              "premise", "subpremise", "plus_code", "floor", "room", "post_box", "intersection"}
SKIP_KEYS = {"country", "country_code", "postcode", "road", "house_number", "house_name", "ISO3166-2-lvl4",
             "ISO3166-2-lvl3", "ISO3166-2-lvl6", "region"}


def names_from_google(components):
    """components: [{'types': [...], 'long_name': '...'}, ...] from the Google Geocoder (browser side)."""
    names = []
    for comp in components or []:
        try:
            types = set(comp.get("types") or [])
            text = str(comp.get("long_name") or "").strip()
        except AttributeError:
            continue
        if text and not (types & SKIP_TYPES):
            names.append(text[:80])
    return names[:60]


def names_from_nominatim(address):
    names = []
    for key, value in (address or {}).items():
        if key in SKIP_KEYS or not isinstance(value, str):
            continue
        names.append(value[:80])
    return names


_geo_cache = {}


def reverse_nominatim(lat, lng):
    """OpenStreetMap reverse geocoding (no key needed). Returns (names, formatted_address)."""
    cache_key = (round(lat, 4), round(lng, 4))
    if cache_key in _geo_cache:
        return _geo_cache[cache_key]
    query = urllib.parse.urlencode({"format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lng:.6f}",
                                    "zoom": 18, "addressdetails": 1, "accept-language": "en"})
    req = urllib.request.Request("https://nominatim.openstreetmap.org/reverse?" + query,
                                 headers={"User-Agent": "GramPanchayatComplaintPortal/6 (student project)"})
    with urllib.request.urlopen(req, timeout=8) as resp:          # may raise: the caller handles it
        data = json.loads(resp.read().decode("utf-8"))
    result = (names_from_nominatim(data.get("address")), str(data.get("display_name") or "")[:240])
    if len(_geo_cache) > 500:
        _geo_cache.clear()
    _geo_cache[cache_key] = result
    return result


# ---------------------------------------------------------------- names -> official chain
def match_address(names):
    """
    Returns {'state': {...}|None, 'district': ..., 'block': ..., 'gp': ..., 'suggestions': [gp, ...]}
    Each found level is {'code', 'name', 'score'}. A level is only filled when the level above it was found.
    """
    out = {"state": None, "district": None, "block": None, "gp": None, "suggestions": []}

    def pack(opt, score):
        return {"code": opt["code"], "name": opt["name"], "score": round(score, 2)}

    # State
    st, score, _ = best(names, directory.states(), 0.84)
    if not st:
        return out
    out["state"] = pack(st, score)

    # District
    di, score, _ = best(names, directory.districts(st["code"]), 0.84)
    if not di:
        return out
    out["district"] = pack(di, score)

    # Taluk / block (some states have none: their GPs sit directly under the district)
    blk_data = directory.blocks(di["code"])
    bl, bscore, _ = best(names, blk_data["blocks"], 0.84)
    if bl:
        out["block"] = pack(bl, bscore)

    # Gram Panchayat: first inside the taluk, then anywhere in the district (needs a stronger match)
    in_block = directory.gps(district_code=di["code"], block_code=bl["code"]) if bl else []
    if not bl and blk_data["direct"] > 0 and not blk_data["blocks"]:
        in_block = directory.gps(district_code=di["code"], block_code=0)
    gp, gscore, _ = best(names, in_block, 0.86)
    if not gp:
        # a village name that belongs to another taluk of the district
        everything = []
        for b in blk_data["blocks"]:
            everything += directory.gps(district_code=di["code"], block_code=b["code"])
        gp, gscore, _ = best(names, everything, 0.92)
        in_block = in_block or everything
    if gp:
        chain = directory.gp_chain(gp["code"])
        out["gp"] = pack(gp, gscore)
        if chain:
            out["block"] = ({"code": chain["block_code"] or 0, "name": chain["block_name"] or "Directly under the district panchayat",
                             "score": 1.0} if chain["block_code"] or not bl else out["block"])
    else:
        out["suggestions"] = [{"code": o["code"], "name": o["name"]} for o in ranked(names, in_block, limit=4)]
    return out


# ---------------------------------------------------------------- ward
WARD_RE = re.compile(r"\bward\b\s*(?:no\.?|number|#)?\s*[-:]?\s*(\d{1,3})\b", re.I)


def ward_from_names(names, wards):
    for text in names:
        m = WARD_RE.search(text)
        if m and m.group(1).lstrip("0") in wards:
            return m.group(1).lstrip("0")
    return None


def distance_m(la1, ln1, la2, ln2):
    p1, p2 = math.radians(la1), math.radians(la2)
    a = (math.sin((p2 - p1) / 2) ** 2 +
         math.cos(p1) * math.cos(p2) * math.sin(math.radians(ln2 - ln1) / 2) ** 2)
    return 6371000 * 2 * math.asin(math.sqrt(a))


def ward_from_neighbours(rows, lat, lng, radius_m=400, take=5):
    """rows = [(ward, latitude, longitude), ...] of complaints in the same Gram Panchayat.
    The ward most common among the nearest pins within `radius_m` metres (ties: the closest)."""
    near = []
    for ward, la, ln in rows:
        d = distance_m(lat, lng, la, ln)
        if d <= radius_m:
            near.append((d, ward))
    if not near:
        return None, 0
    near.sort()
    nearest = [w for _, w in near[:take]]
    votes = {}
    for w in nearest:
        votes[w] = votes.get(w, 0) + 1
    top = max(votes.values())
    winner = next(w for w in nearest if votes[w] == top)     # nearest among the most common
    return winner, len(nearest)
