"""Build current parcel index from PLUTO and DCP 2020 census tract-to-NTA equivalency.

NTA boundaries are an approximation, distinct from DOF sales neighborhood labels.
No owner names. No ACRIS requests.
"""
import json
import re
from collections import Counter
from pathlib import Path
from tracker import get_json, OUT, NEIGHBORHOODS, clean
from locations import bbl, point

TRACT_ID="hm78-6dwm"
PLUTO_ID="64uk-42ks"
BASE="https://data.cityofnewyork.us/"
TARGET=OUT.parent/"parcels.json"
SCOPE=set(NEIGHBORHOODS)
VERSION=1

def tract_id(v):
    s=str(v or "").strip()
    return s if re.fullmatch(r"4\d{6}",s) else None

def tract_map(rows):
    index={}
    for r in rows:
        area=clean(r.get("ntaname"))
        if area not in SCOPE:
            continue
        t=tract_id(r.get("boroct2020"))
        if not t:
            raise ValueError("Invalid Queens census tract ID")
        if t in index and index[t]!=area:
            raise ValueError("Conflicting tract assignments")
        index[t]=area
    if set(index.values())!=SCOPE:
        raise ValueError("Incomplete NTA scope")
    return index

def index_parcels(rows, tracts):
    out={}
    for r in rows:
        parcel=bbl(r.get("bbl"))
        area=tracts.get(tract_id(r.get("bct2020")))
        if not parcel or not area:
            raise ValueError("Unexpected parcel or tract")
        entry={"neighborhood":area,"address":clean(r.get("address")),
               "zip":str(r.get("zipcode") or ""),"building_class":clean(r.get("bldgclass")),
               "nta_tract":tract_id(r.get("bct2020"))}
        xy=point(r)
        if xy:
            entry.update(lat=xy[0],lon=xy[1])
        if parcel in out and out[parcel]!=entry:
            raise ValueError("Conflicting parcel records")
        out[parcel]=entry
    if set(x["neighborhood"] for x in out.values())!=SCOPE:
        raise ValueError("Missing neighborhood parcel coverage")
    return out

def meta(dataset):
    m=get_json(BASE+"api/views/"+dataset+".json")
    if not m.get("rowsUpdatedAt"):
        raise ValueError("Missing dataset revision")
    return m

def query(dataset,params):
    return get_json(BASE+"resource/"+dataset+".json",params)

def main():
    tm,pm=meta(TRACT_ID),meta(PLUTO_ID)
    revision={"tracts":tm["rowsUpdatedAt"],"pluto":pm["rowsUpdatedAt"]}
    old=json.loads(TARGET.read_text()) if TARGET.exists() else {}
    if old.get("revisions")==revision and old.get("schema_version")==VERSION:
        print("Parcel directory unchanged")
        return
    tracts=tract_map(query(TRACT_ID,{"$select":"boroct2020,ntaname",
        "$where":"borocode = 4 AND upper(ntaname) in ('FOREST HILLS','REGO PARK','KEW GARDENS')","$limit":1000}))
    fields={c.get("fieldName"):c.get("dataTypeName") for c in pm.get("columns",[])}
    required=("bbl","bct2020","address","zipcode","bldgclass","latitude","longitude")
    if not all(k in fields for k in required):
        raise ValueError("Unexpected PLUTO schema")
    where="bct2020 in ("+",".join("'" + x + "'" if fields["bct2020"]=="text" else x for x in sorted(tracts))+")"
    total=int(query(PLUTO_ID,{"$select":"count(*) as count","$where":where})[0]["count"])
    if not 1000<total<100000:
        raise ValueError("Unexpected number of local parcels")
    rows=[]
    for offset in range(0,total,2000):
        batch=query(PLUTO_ID,{"$select":",".join(required),"$where":where,"$order":":id","$limit":2000,"$offset":offset})
        if len(batch)!=min(2000,total-offset):
            raise ValueError("Incomplete parcel page")
        rows.extend(batch)
    if {"tracts":meta(TRACT_ID)["rowsUpdatedAt"],"pluto":meta(PLUTO_ID)["rowsUpdatedAt"]}!=revision:
        raise ValueError("Source changed during collection")
    parcels=index_parcels(rows,tracts)
    result={"schema_version":VERSION,"scope":"DCP 2020 NTA boundaries (approximate neighborhood geography)",
            "sources":[PLUTO_ID,TRACT_ID],"revisions":revision,"count":len(parcels),
            "by_neighborhood":dict(Counter(x["neighborhood"] for x in parcels.values())),
            "mapped_count":sum("lat" in x for x in parcels.values()),"parcels":parcels}
    TARGET.parent.mkdir(exist_ok=True)
    temp=TARGET.with_suffix(".tmp")
    temp.write_text(json.dumps(result,separators=(",",":"))+"\n")
    temp.replace(TARGET)
    print(json.dumps({k:v for k,v in result.items() if k!="parcels"}))

if __name__=="__main__":
    main()
