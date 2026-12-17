"""
Read-only lookups in data/directory.db:  State > District > Taluk/Block > Gram Panchayat.
(The database is built by build_directory.py from the Government of India's Local Government Directory.)
"""
import os
import sqlite3
from collections import Counter

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "directory.db")


class DirectoryMissing(Exception):
    pass


def _query(sql, args=()):
    if not os.path.exists(DB_PATH):
        raise DirectoryMissing("data/directory.db not found. Run: python build_directory.py")
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def states():
    return [{"code": c, "name": n} for c, n in _query("SELECT code, name FROM state ORDER BY name")]


def districts(state_code):
    rows = _query("SELECT code, name FROM district WHERE state_code = ? "
                  "AND EXISTS (SELECT 1 FROM gp WHERE gp.district_code = district.code) ORDER BY name", (state_code,))
    return [{"code": c, "name": n} for c, n in rows]


def blocks(district_code):
    """Taluks of a district, and how many GPs sit directly under the district (states with two levels)."""
    rows = _query("SELECT code, name FROM block WHERE district_code = ? "
                  "AND EXISTS (SELECT 1 FROM gp WHERE gp.block_code = block.code) ORDER BY name", (district_code,))
    direct = _query("SELECT COUNT(*) FROM gp WHERE district_code = ? AND block_code IS NULL", (district_code,))[0][0]
    return {"blocks": [{"code": c, "name": n} for c, n in rows], "direct": direct}


def gps(district_code=None, block_code=None):
    """Gram Panchayats of a taluk (block_code) or those directly under a district (block_code = 0)."""
    if block_code:
        rows = _query("SELECT code, name FROM gp WHERE block_code = ? ORDER BY name", (block_code,))
    elif district_code is not None:
        rows = _query("SELECT code, name FROM gp WHERE district_code = ? AND block_code IS NULL ORDER BY name",
                      (district_code,))
    else:
        return []
    names = Counter(n for _, n in rows)
    # a few names repeat inside one taluk: add the code so people can tell them apart
    return [{"code": c, "name": n if names[n] == 1 else f"{n} ({c})"} for c, n in rows]


def gp_chain(code):
    """Everything about one Gram Panchayat, or None if the code does not exist."""
    rows = _query(
        "SELECT g.code, g.name, g.block_code, b.name, g.district_code, d.name, g.state_code, s.name "
        "FROM gp g JOIN district d ON d.code = g.district_code JOIN state s ON s.code = g.state_code "
        "LEFT JOIN block b ON b.code = g.block_code WHERE g.code = ?", (code,))
    if not rows:
        return None
    c, name, bc, bn, dc, dn, sc, sn = rows[0]
    return {"code": c, "name": name, "block_code": bc, "block_name": bn,
            "district_code": dc, "district_name": dn, "state_code": sc, "state_name": sn}


def counts():
    return {t: _query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("state", "district", "block", "gp")}


def name_of(kind, code):
    """Name of a state, district or block by its code (None if unknown)."""
    if kind not in ("state", "district", "block") or not code:
        return None
    rows = _query(f"SELECT name FROM {kind} WHERE code = ?", (code,))
    return rows[0][0] if rows else None


def gps_in_district(district_code):
    """Every Gram Panchayat of a district as (code, name, block_code or None)."""
    return _query("SELECT code, name, block_code FROM gp WHERE district_code = ?", (district_code,))
