"""Index existing annual DOF records by exact BBL, not inferred unit identity."""
import json
from pathlib import Path
from collections import defaultdict

ROOT=Path(__file__).resolve().parent/"data"/"annual"
AREAS=("FOREST HILLS","REGO PARK","KEW GARDENS")
def build(root=ROOT):
    years=sorted(root.glob("[0-9][0-9][0-9][0-9].json"))
    manifest=json.loads((root/"manifest.json").read_text())
    expected=set(range(manifest["first_year"],manifest["last_year"]+1))
    if {int(p.stem) for p in years}!=expected:
        raise ValueError("Incomplete annual archive")
    indexes={a:defaultdict(list) for a in AREAS}
    for p in years:
        for s in json.loads(p.read_text())["transactions"]:
            area=s["neighborhood"]
            if area not in indexes or not s.get("bbl"):
                continue
            indexes[area][s["bbl"]].append({k:s.get(k) for k in ("id","address","unit","sale_date","sale_price","source_occurrences","property_type","property_id")})
    for area,index in indexes.items():
        if not index:raise ValueError("Missing area")
        for records in index.values():
            records.sort(key=lambda s:(s["sale_date"],s["id"]),reverse=True)
        output=root/("parcel-"+area.lower().replace(" ","-")+".json")
        result={"first_year":min(expected),"last_year":max(expected),"scope":"EXACT TAX LOT / NOT VERIFIED UNIT IDENTITY","parcels":dict(index)}
        temp=output.with_suffix(".tmp")
        temp.write_text(json.dumps(result,separators=(",",":"),ensure_ascii=False)+"\n")
        temp.replace(output)
        print(area,len(index),"lots")
if __name__=="__main__":build()
