"""Collect NYC DOF rolling sales; no external Python dependencies."""
import hashlib
import json
import time
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from collections import Counter
from history import enrich, SCHEMA_VERSION

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "sales.json"
API = "https://data.cityofnewyork.us/resource/usep-8jbt.json"
META = "https://data.cityofnewyork.us/api/views/usep-8jbt.json"
NEIGHBORHOODS = ("FOREST HILLS", "REGO PARK", "KEW GARDENS")
WHERE = "borough = '4' AND upper(neighborhood) in (" + ",".join(repr(n) for n in NEIGHBORHOODS) + ")"
FIELDS = "borough,neighborhood,building_class_category,block,lot,address,apartment_number,zip_code,sale_price,sale_date,year_built,residential_units,commercial_units,gross_square_feet,land_square_feet,building_class_at_time_of"
PAGE = 1000

def get_json(url, params=None):
    if params:
        url += "?" + urlencode(params)
    for attempt in range(3):
        try:
            req = Request(url, headers={"Accept": "application/json", "User-Agent": "NYC-Real-Estate-Tracker/1.0"})
            with urlopen(req, timeout=45) as response:
                return json.load(response)
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

def source_version():
    meta = get_json(META)
    version = meta.get("rowsUpdatedAt")
    if not version:
        raise ValueError("Missing dataset revision timestamp")
    return int(version)

def collect():
    version = source_version()
    total = int(get_json(API, {"$select": "count(*) as count", "$where": WHERE})[0]["count"])
    if not 0 < total < 100000:
        raise ValueError(f"Unexpected pilot record count: {total}")
    rows = []
    for offset in range(0, total, PAGE):
        page = get_json(API, {"$select": FIELDS, "$where": WHERE, "$order": ":id", "$limit": PAGE, "$offset": offset})
        if not isinstance(page, list) or len(page) != min(PAGE, total-offset):
            raise ValueError("Incomplete API page; retaining previous snapshot")
        rows.extend(page)
    if version != source_version():
        raise ValueError("Source changed during fetch; retry next run")
    observed = {clean(row["neighborhood"]) for row in rows}
    if observed != set(NEIGHBORHOODS):
        raise ValueError(f"Incomplete neighborhood coverage: {observed}")
    return version, rows

def clean(value):
    return " ".join(str(value or "").upper().split())

def number(value):
    if value is None or str(value).strip() in ("", "-"):
        return None
    return int(str(value).replace(",", "").strip())

def classify(category):
    if "COOP" in category or "CO-OP" in category:
        return "CO-OP"
    if "CONDO" in category:
        return "CONDO"
    if "ONE FAMILY" in category:
        return "SINGLE FAMILY"
    if "TWO FAMILY" in category or "THREE FAMILY" in category:
        return "2–3 FAMILY"
    if "MIXED USE" in category or "PRIMARILY" in category:
        return "MIXED USE"
    if "WALKUP" in category or "ELEVATOR APARTMENT" in category or "APARTMENTS" in category:
        return "MULTIFAMILY"
    if "VACANT LAND" in category:
        return "VACANT LAND"
    return "OTHER / COMMERCIAL"

def normalize(row):
    area = clean(row["neighborhood"])
    if area not in NEIGHBORHOODS or str(row["borough"]) != "4":
        raise ValueError("Unexpected neighborhood or borough")
    address, unit = clean(row["address"]), clean(row.get("apartment_number"))
    if not address:
        raise ValueError("Missing address")
    block, lot = number(row["block"]), number(row["lot"])
    if block is None or lot is None:
        raise ValueError("Missing block/lot")
    sold = date.fromisoformat(row["sale_date"][:10]).isoformat()
    price = number(row["sale_price"])
    if price is None or price < 0:
        raise ValueError("Invalid sale price")
    category = clean(row.get("building_class_category"))
    bbl = f"4{block:05d}{lot:04d}"
    key = [bbl, address, unit, sold, price]
    sale_id = hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()[:24]
    return {"id": sale_id, "bbl": bbl, "address": address, "unit": unit,
            "neighborhood": area, "zip": clean(row.get("zip_code")),
            "sale_date": sold, "sale_price": price, "category": category,
            "property_type": classify(category),
            "building_class": clean(row.get("building_class_at_time_of")),
            "year_built": number(row.get("year_built")),
            "residential_units": number(row.get("residential_units")),
            "commercial_units": number(row.get("commercial_units")),
            "gross_sqft": number(row.get("gross_square_feet")),
            "land_sqft": number(row.get("land_square_feet")),
            "price_flag": "NOMINAL / REVIEW" if price <= 1000 else "UNVERIFIED MARKET STATUS"}

def prior_scope(old):
    return set(old.get("neighborhood_scope", [])) or {s["neighborhood"] for s in old.get("transactions", [])}

def reconcile(rows, old, today, detection_et=None):
    previous = {r["id"]: r for r in old.get("transactions", [])}
    incoming = {}
    for row in rows:
        sale = normalize(row)
        ident = sale["id"]
        if ident in incoming:
            incoming[ident]["source_occurrences"] += 1
            continue
        prev = previous.get(ident, {})
        sale.update(first_detected=prev.get("first_detected", today),
                    first_detected_et=prev.get("first_detected_et", prev.get("first_detected", detection_et or today)),
                    baseline=prev.get("baseline", sale["neighborhood"] not in prior_scope(old)),
                    in_current_source=True, source_occurrences=1)
        incoming[ident] = sale
    for ident, sale in previous.items():
        if ident not in incoming:
            incoming[ident] = {**sale, "in_current_source": False}
    return sorted(incoming.values(), key=lambda r: (r["sale_date"], r["id"]), reverse=True)

def main():
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    today = datetime.now(timezone.utc).date().isoformat()
    # Migrate an existing valid snapshot without depending on the city's API.
    # Its source timestamps and original first-detection dates stay unchanged.
    if old.get("transactions") and old.get("schema_version") == 1:
        sales = [dict(s) for s in old["transactions"]]
        result = dict(old)
        result.update(enrich(sales, old, today, old["source_revision"]))
        result["transactions"] = sales
        result["schema_migrated_at"] = datetime.now(timezone.utc).isoformat()
        write_snapshot(result)
        print(f"Migrated {len(sales)} saved transaction records to schema {SCHEMA_VERSION}")
        return
    if (prior_scope(old) == set(NEIGHBORHOODS) and old.get("schema_version") == SCHEMA_VERSION
            and old.get("source_revision") == source_version()):
        print("Dataset unchanged")
        return
    version, rows = collect()
    sales = reconcile(rows, old, today, datetime.now(ZoneInfo("America/New_York")).date().isoformat())
    active = [s for s in sales if s["in_current_source"]]
    result = {"schema_version": 1, "source": "NYC DOF Rolling Calendar Sales", "dataset_id": "usep-8jbt",
              "neighborhood_scope": list(NEIGHBORHOODS), "source_revision": version, "updated_at": datetime.now(timezone.utc).isoformat(),
              "initial_import_date": old.get("initial_import_date", today), "source_row_count": len(rows),
              "current_unique_records": len(active), "archived_records": len(sales)-len(active),
              "new_since_previous_snapshot": len({s["id"] for s in active if not s["baseline"]} - {s["id"] for s in old.get("transactions", [])}) if old else 0,
              "current_by_neighborhood": dict(Counter(s["neighborhood"] for s in active)),
              "transactions": sales}
    result.update(enrich(sales, old, today, version))
    if old.get("source_revision") == version:
        result["new_since_previous_snapshot"] = old.get("new_since_previous_snapshot", 0)
    write_snapshot(result)
    print(f"Collected {len(rows)} rows; {len(active)} unique current records")

def write_snapshot(result):
    OUT.parent.mkdir(exist_ok=True)
    temp = OUT.with_suffix(".tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    temp.replace(OUT)

if __name__ == "__main__":
    main()
