"""Conservative transaction history enrichment; never certify market status."""
import hashlib
import json
import re
from collections import defaultdict, Counter

SCHEMA_VERSION = 2
FIELDS = ("neighborhood", "zip", "category", "property_type", "building_class",
          "year_built", "residential_units", "commercial_units", "gross_sqft",
          "land_sqft", "source_occurrences", "price_flag")
# Residential categories only; do not infer condo unit identity from a shared lot.
APARTMENTS = {"09", "10", "12", "13", "15", "17"}
HOUSES = {"01", "02", "03"}
UNIT = re.compile(r"^[A-Z]*[0-9]+[A-Z0-9-]*$")

def property_key(s):
    category = s.get("category", "")[:2]
    address = s.get("address", "").strip()
    bbl = s.get("bbl")
    if not bbl or not address:
        return None
    unit = s.get("unit", "").strip().removeprefix("#").strip()
    if category in APARTMENTS:
        # A comma-delimited apartment suffix is present in many DOF co-op rows.
        base, sep, suffix = address.rpartition(",")
        suffix = re.sub(r"^(?:APT\.?|UNIT|#)\s*", "", suffix.strip())
        if sep and UNIT.fullmatch(suffix):
            if unit and suffix != unit:
                return None
            address, unit = base.strip(), suffix
        if not UNIT.fullmatch(unit):
            return None
        return (bbl, address, unit)
    if category in HOUSES and not unit and "," not in address:
        return (bbl, address, "")
    return None

def property_id(s):
    key = property_key(s)
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:24] if key else None

def enrich(sales, old, today, revision):
    previous = {s["id"]: s for s in old.get("transactions", [])}
    current = {s["id"]: s for s in sales}
    prior_events = list(old.get("change_history", []))
    events = []
    migration = old.get("source_revision") == revision
    baseline = not previous
    active = [s for s in sales if s["in_current_source"]]
    earliest = min((s["sale_date"] for s in active), default="")
    for s in sales:
        p = previous.get(s["id"], {})
        s["property_id"] = property_id(s)
        s["last_seen_revision"] = revision if s["in_current_source"] else p.get("last_seen_revision", old.get("source_revision"))
        if s["in_current_source"]:
            status = "CURRENT"
        elif p.get("in_current_source"):
            status = "OUTSIDE_OBSERVED_WINDOW" if earliest and s["sale_date"] < earliest else "ABSENT_REVIEW"
        else:
            status = p.get("record_status", "ABSENT_REVIEW")
        s["record_status"] = status
        s["possible_correction_of"] = p.get("possible_correction_of")
        s["possible_replaced_by"] = p.get("possible_replaced_by")
        s["previous_sale"] = None
        s["market_status"] = "NOMINAL_VALUE_REVIEW" if s["sale_price"] <= 1000 else "NOT_VERIFIED"
        s["first_detected"] = p.get("first_detected", s["first_detected"])
        if migration or baseline:
            continue
        if not p:
            if not s.get("baseline"):
                events.append({"type": "DISCOVERED", "id": s["id"]})
        elif p["in_current_source"] != s["in_current_source"]:
            events.append({"type": "REAPPEARED" if s["in_current_source"] else "LEFT_SOURCE",
                           "id": s["id"], "record_status": status})
        if p and s["in_current_source"] and p["in_current_source"]:
            changes = {k: {"before": p.get(k), "after": s.get(k)} for k in FIELDS if p.get(k) != s.get(k)}
            if changes:
                events.append({"type": "FIELDS_CHANGED", "id": s["id"], "changes": changes})

    # A price-changing correction alters the v1 transaction ID. Only propose
    # a link for a unique removed/new pair with exactly the same property/date.
    if not migration and not baseline:
        removed, added = defaultdict(list), defaultdict(list)
        for s in sales:
            p = previous.get(s["id"])
            if not s["property_id"]:
                continue
            key = (s["property_id"], s["sale_date"])
            if p and p["in_current_source"] and not s["in_current_source"]:
                removed[key].append(s)
            elif not p and s["in_current_source"] and not s.get("baseline"):
                added[key].append(s)
        for key in sorted(removed.keys() & added.keys()):
            if len(removed[key]) == len(added[key]) == 1:
                a, b = removed[key][0], added[key][0]
                if a["sale_price"] != b["sale_price"] and a["source_occurrences"] == b["source_occurrences"] == 1:
                    a["possible_replaced_by"], b["possible_correction_of"] = b["id"], a["id"]
                    events.append({"type": "POSSIBLE_PRICE_CORRECTION", "id": b["id"],
                                   "previous_id": a["id"], "before": a["sale_price"], "after": b["sale_price"]})
    # The latest preceding sale date must be unambiguous and both records
    # must be non-nominal; do not skip an intervening questionable transfer.
    groups = defaultdict(lambda: defaultdict(list))
    for s in sales:
        if s["property_id"]:
            groups[s["property_id"]][s["sale_date"]].append(s)
    def eligible(s):
        return (s["record_status"] in ("CURRENT", "OUTSIDE_OBSERVED_WINDOW")
                and s["sale_price"] > 1000 and s.get("source_occurrences") == 1
                and not s["possible_correction_of"] and not s["possible_replaced_by"])
    for dates in groups.values():
        last = None
        for day in sorted(dates):
            group = dates[day]
            if last and len(group) == len(last) == 1 and eligible(group[0]) and eligible(last[0]):
                s, p = group[0], last[0]
                s["previous_sale"] = {"id": p["id"], "date": p["sale_date"], "price": p["sale_price"],
                                      "price_change": s["sale_price"] - p["sale_price"],
                                      "price_change_pct": round((s["sale_price"] / p["sale_price"] - 1) * 100, 2),
                                      "basis": "EXACT PROPERTY MATCH / MARKET STATUS UNVERIFIED"}
            last = group
    for event in events:
        event.update(detected_on=today, source_revision=revision)
    return {"schema_version": SCHEMA_VERSION,
            "change_history": prior_events + events,
            "latest_change_counts": dict(Counter(e["type"] for e in events)) if not migration else old.get("latest_change_counts", {}),
            "history_summary": {"identified_properties": len(groups),
                                "transactions_with_previous_sale": sum(s["previous_sale"] is not None for s in sales),
                                "nominal_value_records": sum(s["market_status"] == "NOMINAL_VALUE_REVIEW" for s in sales),
                                "unverified_absent_records": sum(s["record_status"] == "ABSENT_REVIEW" for s in sales)}}
