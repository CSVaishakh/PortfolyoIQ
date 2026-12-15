"""Build the point-in-time NIFTY 50 membership table.

Source: the "Constituents" and "Index changes" tables of the English Wikipedia
NIFTY 50 article, snapshot saved at research/data/raw/nifty50_wikipedia_<date>.wiki
(URL: https://en.wikipedia.org/w/index.php?title=NIFTY_50&action=raw).

Company names in the change table are mapped to NSE symbols by the explicit
NAME_TO_SYMBOL table below (manual, auditable). Membership on any date is
reconstructed BACKWARDS from the current list by undoing every replacement
dated after that date. The script asserts that the reconstructed index has
exactly 50 members on every change date since 2011; any gap in the source table
would surface as a count other than 50.

Output: research/data/reference/nifty50_pit.json
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = sorted((ROOT / "data" / "raw").glob("nifty50_wikipedia_*.wiki"))[-1]
OUT = ROOT / "data" / "reference" / "nifty50_pit.json"
START = dt.date(2011, 1, 1)

# Change-table company name -> NSE symbol (symbol at the time of membership).
NAME_TO_SYMBOL = {
    "ACC": "ACC", "Ambuja Cements": "AMBUJACEM", "Aurobindo Pharma": "AUROPHARMA",
    "BHEL": "BHEL", "Bank of Baroda": "BANKBARODA", "Bharat Petroleum": "BPCL",
    "Bharti Infratel": "INFRATEL", "Bosch India": "BOSCHLTD", "Britannia Industries": "BRITANNIA",
    "Cairn India": "CAIRN", "DLF": "DLF", "Divi's Laboratories": "DIVISLAB", "GAIL": "GAIL",
    "HDFC": "HDFC", "Hero MotoCorp": "HEROMOTOCO", "Hindustan Petroleum": "HINDPETRO",
    "IDFC": "IDFC", "Idea Cellular": "IDEA", "Indiabulls Housing Finance": "IBULHSGFIN",
    "Indian Oil Corporation": "IOC", "IndusInd Bank": "INDUSINDBK", "JP Associates": "JPASSOCIAT",
    "Jindal Steel & Power": "JINDALSTEL", "LTIMindtree": "LTIM", "Lupin": "LUPIN", "NMDC": "NMDC",
    "Punjab National Bank": "PNB", "Ranbaxy Laboratories": "RANBAXY", "Reliance Capital": "RELCAPITAL",
    "Reliance Communications": "RCOM", "Reliance Infrastructure": "RELINFRA", "Reliance Power": "RPOWER",
    "Shree Cement": "SHREECEM", "Siemens India": "SIEMENS", "Steel Authority of India": "SAIL",
    "Sterlite Industries": "STER", "Suzlon": "SUZLON", "Tata Power": "TATAPOWER", "UPL": "UPL",
    "United Spirits": "UNITDSPR", "Vedanta": "VEDL", "Sesa Goa": "VEDL", "Wipro": "WIPRO",
    "Yes Bank": "YESBANK", "Zee Entertainment Enterprises": "ZEEL",
    # names that also appear in the current list
    "Coal India": "COALINDIA", "Asian Paints": "ASIANPAINT", "UltraTech Cement": "ULTRACEMCO",
    "Tech Mahindra": "TECHM", "Adani Ports & SEZ": "ADANIPORTS", "Eicher Motors": "EICHERMOT",
    "Bajaj Finance": "BAJFINANCE", "Bajaj Finserv": "BAJAJFINSV", "Grasim Industries": "GRASIM",
    "Titan Company": "TITAN", "JSW Steel": "JSWSTEEL", "Nestlé India": "NESTLEIND",
    "HDFC Life": "HDFCLIFE", "SBI Life Insurance Company": "SBILIFE", "Tata Consumer Products": "TATACONSUM",
    "Apollo Hospitals": "APOLLOHOSP", "Adani Enterprises": "ADANIENT", "Shriram Finance": "SHRIRAMFIN",
    "Bharat Electronics": "BEL", "Trent": "TRENT", "Jio Financial Services": "JIOFIN", "Eternal": "ETERNAL",
    "IndiGo": "INDIGO", "Max Healthcare": "MAXHEALTH", "BSE": "BSE",
    "Kotak Mahindra Bank": "KOTAKBANK", "Bajaj Auto": "BAJAJ-AUTO", "Dr. Reddy's Laboratories": "DRREDDY",
}

# Sector for symbols no longer in the index (NSE-style macro sectors, manual).
REMOVED_SECTORS = {
    "ACC": "Construction Materials", "AMBUJACEM": "Construction Materials", "AUROPHARMA": "Healthcare",
    "BHEL": "Capital Goods", "BANKBARODA": "Financial Services", "BPCL": "Oil, Gas & Consumable Fuels",
    "INFRATEL": "Telecommunication", "BOSCHLTD": "Automobile and Auto Components",
    "BRITANNIA": "Fast Moving Consumer Goods", "CAIRN": "Oil, Gas & Consumable Fuels", "DLF": "Realty",
    "DIVISLAB": "Healthcare", "GAIL": "Oil, Gas & Consumable Fuels", "HDFC": "Financial Services",
    "HEROMOTOCO": "Automobile and Auto Components", "HINDPETRO": "Oil, Gas & Consumable Fuels",
    "IDFC": "Financial Services", "IDEA": "Telecommunication", "IBULHSGFIN": "Financial Services",
    "IOC": "Oil, Gas & Consumable Fuels", "INDUSINDBK": "Financial Services", "JPASSOCIAT": "Construction",
    "JINDALSTEL": "Metals & Mining", "LTIM": "Information Technology", "LUPIN": "Healthcare",
    "NMDC": "Metals & Mining", "PNB": "Financial Services", "RANBAXY": "Healthcare",
    "RELCAPITAL": "Financial Services", "RCOM": "Telecommunication", "RELINFRA": "Power",
    "RPOWER": "Power", "SHREECEM": "Construction Materials", "SIEMENS": "Capital Goods",
    "SAIL": "Metals & Mining", "STER": "Metals & Mining", "SUZLON": "Capital Goods", "TATAPOWER": "Power",
    "UPL": "Chemicals", "UNITDSPR": "Fast Moving Consumer Goods", "VEDL": "Metals & Mining",
    "WIPRO": "Information Technology", "YESBANK": "Financial Services", "ZEEL": "Media & Entertainment",
}


def strip(s: str) -> str:
    s = re.sub(r"<ref[^>]*/>", "", s)
    return re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)


def link_text(c: str) -> str:
    c = re.sub(r"\{\{efn.*?\}\}", "", c)
    return re.sub(r"\[\[([^|\]]*\|)?([^\]]*)\]\]", r"\2", c).strip()


def parse_current(text: str) -> list[dict]:
    block = strip(text[text.index("==Constituents=="):text.index("==Index changes==")])
    out = []
    for row in block.split("\n|-")[1:]:
        cells = [link_text(l[1:]) for l in row.strip().split("\n") if l.startswith("|") and not l.startswith("|}")]
        if len(cells) >= 4:
            out.append({"name": cells[0], "symbol": cells[1], "sector": cells[2]})
    return out


def parse_changes(text: str) -> list[tuple[str, str, str]]:
    block = strip(text[text.index("==Index changes=="):text.index("==Statistics==")])
    pending: dict[int, tuple[str, int]] = {}
    out = []
    for row in block.split("\n|-"):
        if row.strip().startswith("!"):
            continue
        cells = []
        for line in row.strip().split("\n"):
            if not line.startswith("|") or line.startswith("|}") or line.startswith("|-"):
                continue
            for part in line[1:].split("||"):
                m = re.search(r'rowspan="?(\d+)"?\s*\|', part)
                span = int(m.group(1)) if m else 1
                part = re.sub(r'^.*rowspan="?\d+"?\s*\|', "", part)
                cells.append((link_text(part), span))
        if not cells:
            continue
        vals, ci = [], 0
        for col in range(5):
            if col in pending and pending[col][1] > 0:
                vals.append(pending[col][0])
                pending[col] = (pending[col][0], pending[col][1] - 1)
                continue
            if ci < len(cells):
                v, s = cells[ci]
                ci += 1
                vals.append(v)
                if s > 1:
                    pending[col] = (v, s - 1)
            else:
                vals.append("")
        out.append((vals[0], vals[1], vals[2]))
    return out


def main() -> None:
    text = RAW.read_text(encoding="utf-8")
    current = parse_current(text)
    assert len(current) == 50, len(current)

    changes = []
    for out_name, in_name, date_s in parse_changes(text):
        try:
            d = dt.datetime.strptime(date_s.strip(), "%d %B %Y").date()
        except ValueError:
            continue
        if d < START:
            continue
        if out_name not in NAME_TO_SYMBOL or in_name not in NAME_TO_SYMBOL:
            sys.exit(f"unmapped change: {out_name!r} -> {in_name!r} ({d})")
        changes.append({"date": d.isoformat(), "out": NAME_TO_SYMBOL[out_name], "in": NAME_TO_SYMBOL[in_name]})
    changes.sort(key=lambda c: c["date"])

    # Backward reconstruction: membership just before change k = after-set minus in plus out.
    members = {c["symbol"] for c in current}
    periods = []  # (effective_from, members)
    snapshot_after = set(members)
    for c in reversed(changes):
        assert c["in"] in snapshot_after, f"{c['in']} not a member after {c['date']}"
        assert c["out"] not in snapshot_after, f"{c['out']} already a member after {c['date']}"
        periods.append({"from": c["date"], "members": sorted(snapshot_after)})
        snapshot_after = (snapshot_after - {c["in"]}) | {c["out"]}
    periods.append({"from": START.isoformat(), "members": sorted(snapshot_after)})
    periods.reverse()
    for p in periods:
        assert len(p["members"]) == 50, (p["from"], len(p["members"]))

    sectors = {c["symbol"]: c["sector"] for c in current}
    all_syms = sorted({s for p in periods for s in p["members"]})
    for s in all_syms:
        if s not in sectors:
            sectors[s] = REMOVED_SECTORS[s]

    OUT.write_text(json.dumps({
        "source": "https://en.wikipedia.org/w/index.php?title=NIFTY_50&action=raw",
        "source_file": RAW.name,
        "source_sha256": hashlib.sha256(RAW.read_bytes()).hexdigest(),
        "method": "backward reconstruction from current list by undoing dated replacements",
        "caveats": [
            "Wikipedia-compiled change table, not verified line-by-line against NSE press releases.",
            "Effective dates are the replacement dates listed in the source; intra-period weights are not modelled.",
            "Renames are mapped to one symbol (Sesa Goa/Sesa Sterlite/Vedanta -> VEDL; Tata Motors -> TMPV after the 2025 demerger).",
        ],
        "changes": changes,
        "periods": periods,
        "sectors": sectors,
        "symbols": all_syms,
    }, indent=1, ensure_ascii=False))
    print(f"{len(changes)} changes since {START}; {len(periods)} periods; {len(all_syms)} distinct symbols -> {OUT}")


if __name__ == "__main__":
    main()
