"""Publish map locations independently of the sales collector."""
import json
import re
from collections import defaultdict, Counter
from datetime import datetime, timezone
from pathlib import Path
from tracker import get_json, OUT

PLUTO = "https://data.cityofnewyork.us/resource/64uk-42ks.json"
META = "https://data.cityofnewyork.us/api/views/64uk-42ks.json"
LOC = OUT.parent / "locations.json"
ADDRESS_ID = "uf93-f8nk"
ADDRESS_API = f"https://data.cityofnewyork.us/resource/{ADDRESS_ID}.json"
ADDRESS_META = f"https://data.cityofnewyork.us/api/views/{ADDRESS_ID}.json"
MATCH_VERSION = 2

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

def canonical_address(value):
    value = street(value).replace(".", "").replace("–", "-").replace("—", "-")
    parts = value.split()
    if len(parts) < 2 or not re.fullmatch(r"[0-9]+(?:-[0-9]+)?[A-Z]?", parts[0]):
        return None
    # Queens house numbers are conventionally hyphenated; preserve all digits.
    house = parts[0].replace("-", "")
    rest = parts[1:]
    rest[0] = re.sub(r"^(\d+)(?:ST|ND|RD|TH)$", r"\1", rest[0])
    rest[-1] = {"ST":"STREET","AVE":"AVENUE","BLVD":"BOULEVARD","RD":"ROAD","DR":"DRIVE","LN":"LANE","PL":"PLACE","CT":"COURT","TER":"TERRACE","PKWY":"PARKWAY"}.get(rest[-1],rest[-1])
    return house, " ".join(rest)

def enhanced_pluto(sales, lots, existing):
    """Use normalized exact street address on the same block, never nearest point."""
    index = defaultdict(set)
    for row in lots:
        key, xy, addr = bbl(row.get("bbl")), point(row), canonical_address(row.get("address"))
        if key and xy and addr:
            index[(key[:6],addr)].add(tuple(xy))
    out = {}
    for s in sales:
        if s["id"] in existing or s.get("property_type") not in ("CONDO","CO-OP"):
            continue
        addr = canonical_address(s.get("address"))
        candidates = index.get((s["bbl"][:6],addr), set()) if addr else set()
        if len(candidates)==1:
            lat,lon=next(iter(candidates))
            out[s["id"]]={"lat":lat,"lon":lon,"method":"PLUTO normalized exact block and street address"}
    return out

def address_fields(meta):
    fields = {c["fieldName"].lower():c["fieldName"] for c in meta.get("columns",[]) if c.get("fieldName")}
    def choose(*names):
        for name in names:
            if name in fields:
                return fields[name]
        raise ValueError("AddressPoint missing required field: "+"/".join(names)+"; available: "+",".join(sorted(fields)))
    return {"house":choose("h_no","house_number","hno"),"street":choose("st_name","street_name","streetname"),"zip":choose("zipcode","zip_code","zip"),"borough":choose("borocode","boroughcode","boro_code","borough_code","borough"),"geom":choose("the_geom","geometry","geom","location")}

def house_variants(address):
    addr = canonical_address(address)
    if not addr:
        return []
    number = street(address).split()[0].replace(".", "")
    raw = addr[0]
    variants={number,raw}
    # Try a Queens style split before the last two digits, allowing a suffix.
    m=re.fullmatch(r"(\d{1,3})(\d{2})([A-Z]?)",raw)
    if m:
        variants.add(m[1]+"-"+m[2]+m[3])
    return sorted(variants)

def collect_addresses(sales, meta):
    fields=address_fields(meta)
    by_zip=defaultdict(set)
    for s in sales:
        zip_code=str(s.get("zip") or "")
        if re.fullmatch(r"\d{5}",zip_code):
            by_zip[zip_code].update(house_variants(s.get("address")))
    all_rows=[]
    cols=meta.get("columns",[])
    borough_column=next(c for c in cols if c.get("fieldName")==fields["borough"])
    borough_values="'4','QUEENS'" if borough_column.get("dataTypeName")=="text" else "4"
    for zip_code,houses in sorted(by_zip.items()):
        names=sorted(houses)
        for start in range(0,len(names),50):
            subset=names[start:start+50]
            quoted=",".join("'"+v+"'" for v in subset)
            where=f"{fields['borough']} in ({borough_values}) AND {fields['zip']} = '{zip_code}' AND {fields['house']} in ({quoted})"
            offset=0
            while True:
                batch=get_json(ADDRESS_API,{"$select":",".join(fields.values()),"$where":where,"$order":":id","$limit":2000,"$offset":offset})
                if not isinstance(batch,list):
                    raise ValueError("Invalid AddressPoint response")
                for row in batch:
                    geom=row.get(fields["geom"]) or {}
                    coords=geom.get("coordinates") if isinstance(geom,dict) else None
                    if not isinstance(coords,list) or len(coords)<2:
                        continue
                    all_rows.append({"address":str(row.get(fields["house"]) or "")+" "+str(row.get(fields["street"]) or ""), "zip":str(row.get(fields["zip"]) or ""), "latitude":coords[1],"longitude":coords[0]})
                if len(batch)<2000:
                    break
                offset+=len(batch)
    return all_rows

def match_address_points(sales, rows):
    index=defaultdict(set)
    for row in rows:
        addr,xy=canonical_address(row.get("address")),point(row)
        if addr and xy:
            index[(str(row.get("zip") or ""),addr)].add(tuple(xy))
    result={}
    for s in sales:
        addr=canonical_address(s.get("address"))
        zip_code=str(s.get("zip") or "")
        if not addr or not re.fullmatch(r"\d{5}",zip_code) or s.get("property_type") not in ("CONDO","CO-OP"):
            continue
        candidates=index.get((zip_code,addr),set())
        if len(candidates)==1:
            lat,lon=next(iter(candidates))
            result[s["id"]]={"lat":lat,"lon":lon,"method":"NYC AddressPoint exact street address and ZIP"}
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
    address_meta = get_json(ADDRESS_META)
    address_revision = address_meta.get("rowsUpdatedAt")
    if not address_revision:
        raise ValueError("Missing AddressPoint revision")
    if old.get("match_version") == MATCH_VERSION and old.get("address_revision") == address_revision and old.get("sales_revision") == sales["source_revision"] and old.get("pluto_revision") == pluto_revision and old.get("record_count") == len(records):
        print("Map locations unchanged")
        return
    blocks = sorted({int(s["bbl"][1:6]) for s in records})
    lots = collect_lots(blocks)
    if get_json(META).get("rowsUpdatedAt") != pluto_revision:
        raise ValueError("PLUTO changed during collection")
    locations = match(records,lots)
    locations.update(enhanced_pluto(records,lots,locations))
    remaining=[s for s in records if s["id"] not in locations and s.get("property_type") in ("CO-OP","CONDO")]
    if remaining:
        rows=collect_addresses(remaining,address_meta)
        locations.update(match_address_points(remaining,rows))
        if get_json(ADDRESS_META).get("rowsUpdatedAt") != address_revision:
            raise ValueError("AddressPoint changed during collection")
    if not locations:
        raise ValueError("No verified locations; preserving previous file")
    result = {"source":"NYC PLUTO + NYC AddressPoint","match_version":MATCH_VERSION,"pluto_revision":pluto_revision,"address_revision":address_revision,
      "by_method":dict(Counter(p["method"] for p in locations.values())),
      "unmapped_by_type":dict(Counter(s["property_type"] for s in records if s["id"] not in locations)),
      "sales_revision":sales["source_revision"],"record_count":len(records),
      "mapped_count":len(locations),"unmapped_count":len(records)-len(locations),
      "updated_at":datetime.now(timezone.utc).isoformat(),"locations":locations}
    temp = LOC.with_suffix(".tmp")
    temp.write_text(json.dumps(result,separators=(",",":"))+"\n")
    temp.replace(LOC)
    print(f"Mapped {len(locations)} of {len(records)} records")

if __name__ == "__main__":
    main()
