"""
Works out which State, District, Taluk, Gram Panchayat (and which ward) a map pin belongs to.

There is no public map of Gram Panchayat or ward boundaries for all of India, so this uses two clues:
  1. Place names around the pin. The browser asks OpenStreetMap (Nominatim) "what is at this spot?" and
     we match those names (state, district, taluk, village) with the official list in data/directory.db.
     Spellings differ a lot ("Dakshina Kannada" / "Dakshin Kannad"), so the match is fuzzy.
  2. Complaints that other people already filed near the same spot (within 600 m). Their Gram Panchayat
     and ward are a good hint, and the more complaints the portal has, the better this gets.

The answer is always a SUGGESTION. The citizen sees it and can change it.
"""
import difflib
import math
import re

import directory

NEAR_METRES = 600          # complaints this close are used as a hint
GP_FROM_NEARBY_METRES = 400

# words that say what a place IS, not what it is called
DROP = {"taluk", "taluka", "tehsil", "tahsil", "block", "mandal", "district", "dist", "zilla", "zila",
        "parishad", "panchayat", "gram", "grama", "village", "town", "city", "municipality", "division",
        "subdivision", "sub", "state", "samiti", "the", "of"}

STATE_ALIASES = {"orissa": "odisha", "pondicherry": "puducherry", "uttaranchal": "uttarakhand",
                 "andaman and nicobar": "andaman and nicobar islands",
                 "dadra and nagar haveli": "dadra and nagar haveli and daman and diu",
                 "daman and diu": "dadra and nagar haveli and daman and diu",
                 "dadra and nagar haveli and daman and diu": "dadra and nagar haveli and daman and diu"}

ISO_STATE = {"IN-AN": "Andaman And Nicobar Islands", "IN-AP": "Andhra Pradesh", "IN-AR": "Arunachal Pradesh",
             "IN-AS": "Assam", "IN-BR": "Bihar", "IN-CT": "Chhattisgarh", "IN-CG": "Chhattisgarh", "IN-GA": "Goa",
             "IN-GJ": "Gujarat", "IN-HR": "Haryana", "IN-HP": "Himachal Pradesh", "IN-JK": "Jammu And Kashmir",
             "IN-JH": "Jharkhand", "IN-KA": "Karnataka", "IN-KL": "Kerala", "IN-LA": "Ladakh", "IN-LD": "Lakshadweep",
             "IN-MP": "Madhya Pradesh", "IN-MH": "Maharashtra", "IN-MN": "Manipur", "IN-OR": "Odisha", "IN-OD": "Odisha",
             "IN-PY": "Puducherry", "IN-PB": "Punjab", "IN-RJ": "Rajasthan", "IN-SK": "Sikkim", "IN-TN": "Tamil Nadu",
             "IN-TG": "Telangana", "IN-TS": "Telangana", "IN-TR": "Tripura", "IN-UP": "Uttar Pradesh",
             "IN-UT": "Uttarakhand", "IN-UK": "Uttarakhand", "IN-WB": "West Bengal",
             "IN-DH": "The Dadra And Nagar Haveli And Daman And Diu", "IN-DN": "The Dadra And Nagar Haveli And Daman And Diu",
             "IN-DD": "The Dadra And Nagar Haveli And Daman And Diu"}

# parts of an OpenStreetMap address that are not place names
SKIP_KEYS = {"road", "house_number", "postcode", "country", "country_code", "state", "man_made", "amenity",
             "shop", "building", "highway", "natural", "tourism", "leisure", "office", "railway", "historic"}
PLACE_KEYS = ["village", "hamlet", "isolated_dwelling", "locality", "suburb", "neighbourhood", "quarter",
              "city_district", "town", "city", "municipality"]


def normalize(text):
    text = (text if isinstance(text, str) else "").lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    return " ".join(w for w in text.split() if w not in DROP)


_LOOSE = [("kh", "k"), ("gh", "g"), ("bh", "b"), ("dh", "d"), ("th", "t"), ("ph", "p"), ("sh", "s"), ("ch", "c"),
          ("aa", "a"), ("ee", "i"), ("oo", "u"), ("ou", "u"), ("w", "v"), ("z", "j")]


def loose(text):
    """Spelling-tolerant form: 'Dakshina Kannada' and 'Dakshin Kannad' look alike."""
    text = text.replace(" ", "")
    for old, new in _LOOSE:
        text = text.replace(old, new)
    text = re.sub(r"(.)\1+", r"\1", text)
    return re.sub(r"[aeiou]+$", "", text)


def score(a, b):
    """How alike two normalised names are, from 0 to 1."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    la, lb = loose(a), loose(b)
    if la and la == lb:
        return 0.97
    return max(difflib.SequenceMatcher(None, a, b).ratio(), difflib.SequenceMatcher(None, la, lb).ratio())


def ranked(candidates, terms, minimum):
    """candidates: [(code, name, extra)], terms: [normalised text]. Best matches first: (score, code, name, extra, term)."""
    found = []
    prepared = [(code, name, extra, normalize(name)) for code, name, extra in candidates]
    for term in terms:
        if not term:
            continue
        matcher = difflib.SequenceMatcher()
        matcher.set_seq2(term)
        for code, name, extra, norm in prepared:
            if not norm:
                continue
            matcher.set_seq1(norm)
            if matcher.real_quick_ratio() < minimum * 0.8 and loose(norm) != loose(term):
                continue
            s = score(norm, term)
            if s >= minimum:
                found.append((s, code, name, extra, term))
    found.sort(key=lambda f: -f[0])
    return found


def clear_winner(matches):
    """The best match, unless a different candidate is just as good (then we cannot tell)."""
    if not matches:
        return None
    top = matches[0]
    for other in matches[1:]:
        if other[1] != top[1] and other[0] >= top[0] - 0.02:
            return None
    return top


def terms_from(address):
    """Place-name texts of an OpenStreetMap address: {key: normalised text}."""
    out = {}
    for key, value in (address or {}).items():
        if not isinstance(value, str) or key in SKIP_KEYS or key.startswith("ISO3166") or len(value) > 100:
            continue
        norm = normalize(value)
        if norm:
            out[key] = norm
    return out


def distance_metres(lat1, lng1, lat2, lng2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(a))


def find_state(address, terms):
    states = directory.states()
    for key in ("ISO3166-2-lvl4", "ISO3166-2-lvl3"):
        name = ISO_STATE.get((address or {}).get(key, ""))
        if name:
            for s in states:
                if s["name"] == name:
                    return s
    wanted = []
    raw = normalize((address or {}).get("state", ""))
    if raw:
        wanted.append(STATE_ALIASES.get(raw, raw))
    wanted += [STATE_ALIASES.get(t, t) for t in terms.values()]
    cands = [(s["code"], s["name"], s) for s in states]
    top = clear_winner(ranked(cands, wanted[:1] or wanted, 0.8)) if raw else None
    return top[3] if top else None


def locate(lat, lng, address=None, near=None):
    """
    address: OpenStreetMap address parts (may be empty).  near: complaints close to the pin,
    each {"panchayat_id", "ward", "distance"}, nearest first.
    Returns what could be worked out; "level" says how far we got: gp, block, district, state or none.
    """
    address = {str(k): v for k, v in (address or {}).items() if isinstance(v, str)}   # only text values
    near = near or []
    terms = terms_from(address)
    state_term = normalize(address.get("state", ""))
    area_terms = [t for t in terms.values() if t != state_term]
    place_terms = [terms[k] for k in PLACE_KEYS if k in terms]

    out = {"level": "none", "state": None, "district": None, "block": None, "gp": None,
           "names": {}, "how": "", "ward": None, "ward_count": 0, "message": ""}
    used_names = False

    state = find_state(address, terms)
    district = block = gp = None
    if state:
        out["state"] = state["code"]
        out["names"]["state"] = state["name"]
        used_names = True
        districts = [d for d in directory.districts(state["code"]) if not d["name"].startswith("Other (district")]
        used_term = None
        if len(districts) == 1:
            district = districts[0]
        elif districts:
            win = clear_winner(ranked([(d["code"], d["name"], d) for d in districts], area_terms, 0.78))
            if win:
                district, used_term = win[3], win[4]
        if district:
            out["district"] = district["code"]
            out["names"]["district"] = district["name"]
            info = directory.blocks(district["code"])
            blocks = info["blocks"]
            if not blocks and info["direct"]:
                block = {"code": 0, "name": ""}                      # two-level state: no taluk step
            elif blocks:
                # the term that named the district must not also name the taluk (a taluk can share the district's name)
                block_terms = list(area_terms)
                if used_term in block_terms:
                    block_terms.remove(used_term)           # only one copy: a second copy may name the taluk
                win = clear_winner(ranked([(b["code"], b["name"], b) for b in blocks], block_terms, 0.82))
                if win:
                    block = win[3]
            if block is not None:
                out["block"] = block["code"]
                if block["name"]:
                    out["names"]["block"] = block["name"]
            # Gram Panchayat: the village name is usually the Panchayat name
            if block is not None:
                pool = [(g["code"], g["name"], block["code"]) for g in
                        (directory.gps(district_code=district["code"], block_code=block["code"]) or [])]
            else:
                pool = [(c, n, b or 0) for c, n, b in directory.gps_in_district(district["code"])]
            win = clear_winner(ranked(pool, place_terms, 0.88)) if place_terms else None
            if win:
                gp = {"code": win[1], "name": win[2], "block": win[3]}
                out["gp"] = gp["code"]
                if block is None:
                    out["block"] = gp["block"]
                    block = {"code": gp["block"], "name": directory.name_of("block", gp["block"]) or ""}
                    if block["name"]:
                        out["names"]["block"] = block["name"]
                out["names"]["gp"] = gp["name"]

    # a complaint filed within a few hundred metres is a good hint for the Gram Panchayat
    used_near = False
    if not gp and near and near[0]["distance"] <= GP_FROM_NEARBY_METRES:
        chain = directory.gp_chain(near[0]["panchayat_id"])
        consistent = (not district or chain["district_code"] == district["code"]) and \
                     (not out["state"] or chain["state_code"] == out["state"])
        if chain and consistent:
            out.update({"state": chain["state_code"], "district": chain["district_code"],
                        "block": chain["block_code"] or 0, "gp": chain["code"]})
            out["names"] = {"state": chain["state_name"], "district": chain["district_name"], "gp": chain["name"]}
            if chain["block_name"]:
                out["names"]["block"] = chain["block_name"]
            gp = {"code": chain["code"]}
            used_near = True

    out["level"] = ("gp" if out["gp"] else "block" if out["block"] and out["names"].get("block")
                    else "district" if out["district"] else "state" if out["state"] else "none")
    out["how"] = ("names and nearby complaints" if used_names and used_near else
                  "nearby complaints" if used_near else "place names" if used_names else "")

    # ward: the one most used by complaints filed close to this spot in the same Gram Panchayat
    if out["gp"]:
        wards = {}
        for n in near:
            if n["panchayat_id"] == out["gp"] and n["ward"]:
                wards.setdefault(n["ward"], []).append(n["distance"])
        if wards:
            ward = sorted(wards.items(), key=lambda kv: (-len(kv[1]), min(kv[1])))[0]
            out["ward"], out["ward_count"] = ward[0], len(ward[1])

    n = out["names"]
    place = ", ".join(x for x in (n.get("gp"), n.get("block"), n.get("district"), n.get("state")) if x)
    if out["level"] == "gp":
        out["message"] = f"Detected: {place} (from {out['how']}). Please check it."
    elif out["level"] in ("block", "district", "state"):
        asks = {"block": "your Gram Panchayat", "district": "the taluk and Gram Panchayat", "state": "the district, taluk and Gram Panchayat"}
        out["message"] = f"Detected {place}. Please choose {asks[out['level']]}."
    else:
        out["message"] = "Could not work out the area from this spot. Please choose it from the lists."
    if out["ward"]:
        out["message"] += (f" Ward {out['ward']} is suggested because {out['ward_count']} complaint"
                           f"{'' if out['ward_count'] == 1 else 's'} filed within {NEAR_METRES} m used it.")
    return out
