"""
Builds data/directory.db: State > District > Taluk/Block > Gram Panchayat for all of India.

Source: Local Government Directory (LGD), Government of India  https://lgdirectory.gov.in
        (Government Open Data License - India)

To refresh the list with newer data:
  1. Open https://lgdirectory.gov.in/downloadDirectory.do
  2. Choose "All PRI Local Bodies of India", download it as CSV.
  3. Save it as  data/rural-local-body.csv
  4. Run:   python build_directory.py

Meaning of the levels (LGD "Panchayati Raj" tree):
  State / UT  ->  District Panchayat (Zilla Panchayat)
              ->  Intermediate Panchayat (Taluk / Block / Mandal / Panchayat Samiti)
              ->  Village Panchayat (Gram Panchayat)
A few states have only two levels (for example Goa, Sikkim, Manipur): their Gram Panchayats
sit directly under the district, so the portal skips the Taluk step for those districts.
"""
import collections
import csv
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV = os.path.join(HERE, "data", "rural-local-body.csv")
OUT = os.path.join(HERE, "data", "directory.db")


def nice(name):
    """UPPER CASE NAME -> Title Case Name."""
    name = re.sub(r"\s+", " ", (name or "").strip()).title()
    return re.sub(r"(?<=\w)'S\b", "'s", name)


def norm(header):
    return re.sub(r"[^a-z0-9]", "", header.lower())


def build(csv_path, out_path=OUT):
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        headers = next(reader)
        n = [norm(h) for h in headers]

        def col(*starts, exclude=()):
            for key in starts:
                for i, h in enumerate(n):
                    if h.startswith(key) and not any(x in h for x in exclude):
                        return i
            raise SystemExit(f"Column starting with {starts} not found. Headers are: {headers}")

        c_code = col("localbodycode")
        c_name = col("localbodynameinenglish", "localbodyname")
        c_type = col("localbodytypename")
        c_ip = col("intermediateblockpanchayatcode", "intermediate", "blockpanchayatcode")
        c_dp = col("districtpanchayatcode")
        c_sc = col("statecode")
        c_sn = col("statenameinenglish", "statename", "statenameinlocal")
        rows = []
        for r in reader:
            if len(r) > max(c_code, c_name, c_type, c_ip, c_dp, c_sc, c_sn):
                rows.append(r)

    def kind(r):
        t = r[c_type].lower()
        if "district" in t:
            return "D"
        if "intermediate" in t or "block" in t:
            return "I"
        if "village" in t or "gram" in t:
            return "G"
        return None

    by_code = {r[c_code].strip(): r for r in rows}
    states = {}
    districts = {}
    for r in rows:
        states[int(r[c_sc])] = nice(r[c_sn])
        if kind(r) == "D":
            districts[int(r[c_code])] = (int(r[c_sc]), nice(r[c_name]))

    gps = []
    pseudo = set()
    block_votes = collections.defaultdict(collections.Counter)
    skipped = 0
    for r in rows:
        if kind(r) != "G":
            continue
        parent = by_code.get(r[c_ip].strip())
        dp = by_code.get(r[c_dp].strip())
        block = None
        if parent is not None and kind(parent) == "I":
            block = int(parent[c_code])
            if dp is None:
                dp = by_code.get(parent[c_dp].strip())
        elif parent is not None and kind(parent) == "D":
            dp = parent                      # two-level state: GP sits directly under the district
        if dp is None or int(dp[c_code]) not in districts:
            # No district panchayat is listed (for example Puducherry). Keep the GP anyway,
            # under a placeholder district of its state.
            district = -int(r[c_sc])
            pseudo.add(district)
            skipped += 1
        else:
            district = int(dp[c_code])
        gps.append((int(r[c_code]), nice(r[c_name]), district, block, int(r[c_sc])))
        if block:
            block_votes[block][district] += 1

    for code in pseudo:                       # name the placeholder districts
        state_code = -code
        has_real = any(sc == state_code for sc, _ in districts.values())
        districts[code] = (state_code, "Other (district not listed)" if has_real else states[state_code])

    blocks = {}
    for r in rows:
        if kind(r) == "I" and int(r[c_code]) in block_votes:
            code = int(r[c_code])
            blocks[code] = (block_votes[code].most_common(1)[0][0], nice(r[c_name]))

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    if os.path.exists(out_path):
        os.remove(out_path)
    db = sqlite3.connect(out_path)
    db.executescript("""
        CREATE TABLE state    (code INTEGER PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE district (code INTEGER PRIMARY KEY, state_code INTEGER NOT NULL, name TEXT NOT NULL);
        CREATE TABLE block    (code INTEGER PRIMARY KEY, district_code INTEGER NOT NULL, name TEXT NOT NULL);
        CREATE TABLE gp       (code INTEGER PRIMARY KEY, name TEXT NOT NULL, district_code INTEGER NOT NULL,
                               block_code INTEGER, state_code INTEGER NOT NULL);
    """)
    used_states = {g[4] for g in gps}
    db.executemany("INSERT INTO state VALUES (?, ?)", [(c, nm) for c, nm in states.items() if c in used_states])
    db.executemany("INSERT INTO district VALUES (?, ?, ?)", [(c, s, nm) for c, (s, nm) in districts.items()])
    db.executemany("INSERT INTO block VALUES (?, ?, ?)", [(c, d, nm) for c, (d, nm) in blocks.items()])
    db.executemany("INSERT INTO gp VALUES (?, ?, ?, ?, ?)", gps)
    db.executescript("""
        CREATE INDEX idx_district_state ON district(state_code);
        CREATE INDEX idx_block_district ON block(district_code);
        CREATE INDEX idx_gp_block ON gp(block_code);
        CREATE INDEX idx_gp_district ON gp(district_code);
    """)
    db.commit()
    db.execute("VACUUM")
    db.close()
    print(f"Built {out_path}: {len(used_states)} states/UTs, {len(districts)} districts, "
          f"{len(blocks)} taluks/blocks, {len(gps)} gram panchayats ({skipped} placed under a placeholder district).")


if __name__ == "__main__":
    source = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CSV
    if not os.path.exists(source):
        raise SystemExit(f"File not found: {source}\nSee the instructions at the top of this file.")
    build(source)
