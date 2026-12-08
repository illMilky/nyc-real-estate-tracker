"""Publish map locations independently of the sales collector."""
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from tracker import get_json, OUT

PLUTO = "https://data.cityofnewyork.us/resource/64uk-42ks.json"
META = "https://data.cityofnewyork.us/api/views/64uk-42ks.json"
LOC = OUT.parent / "locations.json"

def bbl(value):
    try:
        result = str(int(float(value))).zfill(10)
        return result if re.fullmatch(r"4\d{9}", result) else None
    except (TypeError, ValueError, OverflowError):
        return None

def street(value):
    value = str(value or "").upper().split(",")[0].strip()
    value = re.sub(r"\s+(?:APT|UNIT|#)\s*\S+$", "", value)
    parts = value.split()
    if parts:
        parts[-1] = {"ST":"STREET","AVE":"AVENUE","BLVD":"BOULEVARD","RD":"ROAD","DR":"DRIVE","LN":"LANE","PL":"PLACE","CT":"COURT"}.get(parts[-1],parts[-1])
    return " ".join(parts)

def point(row):
    try:
        lat, lon = float(row["latitude"]), float(row["longitude"])
        if 40.70 <= lat <= 40.77 and -73.90 <= lon <= -73.78:
            return [round(lat, 6), round(lon, 6)]
    except (KeyError, TypeError, ValueError):
        pass
    return None

def match(sales, lots):
    direct = defaultdict(set)
    address = defaultdict(set)
    for row in lots:
        key, xy = bbl(row.get("bbl")), point(row)
        if not key or not xy:
            continue
        direct[key].add(tuple(xy))
        normalized = street(row.get("address"))
        if normalized:
            address[(key[:6],normalized)].add(tuple(xy))
    result = {}
    for sale in sales:
        key = sale["bbl"]
        candidates = direct.get(key, set())
        method = "PLUTO tax lot"
        if not candidates and sale["property_type"] == "CONDO":
            candidates = address.get((key[:6],street(sale["address"])), set())
            method = "PLUTO exact block and street address"
        if len(candidates) == 1:
            lat, lon = next(iter(candidates))
            result[sale["id"]] = {"lat": lat, "lon": lon, "method": method}
    return result

def collect_lots(blocks):
    rows = []
    for start in range(0,len(blocks),35):
        block_list = ",".join(str(x) for x in blocks[start:start+35])
        where = "borocode = '4' AND block in (" + block_list + ")"
        offset = 0
        while True:
            batch = get_json(PLUTO, {"$select":"bbl,address,latitude,longitude",
                "$where":where,"$order":":id","$limit":2000,"$offset":offset})
            if not isinstance(batch,list):
                raise ValueError("Invalid PLUTO response")
            rows.extend(batch)
            if len(batch) < 2000:
                break
            offset += len(batch)
    return rows

def main():
    sales = json.loads(OUT.read_text())
    records = sales["transactions"]
    pluto_revision = get_json(META).get("rowsUpdatedAt")
    if not pluto_revision:
        raise ValueError("Missing PLUTO revision")
    old = json.loads(LOC.read_text()) if LOC.exists() else {}
    if old.get("sales_revision") == sales["source_revision"] and old.get("pluto_revision") == pluto_revision and old.get("record_count") == len(records):
        print("Map locations unchanged")
        return
    blocks = sorted({int(s["bbl"][1:6]) for s in records})
    lots = collect_lots(blocks)
    if get_json(META).get("rowsUpdatedAt") != pluto_revision:
        raise ValueError("PLUTO changed during collection")
    locations = match(records,lots)
    if not locations:
        raise ValueError("No verified locations; preserving previous file")
    result = {"source":"NYC PLUTO","pluto_revision":pluto_revision,
      "sales_revision":sales["source_revision"],"record_count":len(records),
      "mapped_count":len(locations),"unmapped_count":len(records)-len(locations),
      "updated_at":datetime.now(timezone.utc).isoformat(),"locations":locations}
    temp = LOC.with_suffix(".tmp")
    temp.write_text(json.dumps(result,separators=(",",":"))+"\n")
    temp.replace(LOC)
    print(f"Mapped {len(locations)} of {len(records)} records")

if __name__ == "__main__":
    main()
