"""Guarded, single-day public ACRIS deed search. No automated access by default."""
import argparse
import json
import os
import re
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

HOME = "https://a836-acris.nyc.gov/CP/"
HOST = "a836-acris.nyc.gov"
MAX_PAGES = 12

def compact(s):
    return re.sub(r"\s+", " ", str(s)).strip()

def key(s):
    return re.sub(r"[^a-z0-9]", "", compact(s).lower())

def parse_table(table, target):
    """Parse actual HTML cells; omit party names entirely."""
    aliases = {"borough": ("borough","boroughcounty"), "block": ("block",),
        "lot": ("lot",), "crfn": ("crfn",), "doc_date": ("docdate","documentdate"),
        "recorded": ("recordedfiled","recorded"), "amount": ("docamount","documentamount"),
        "partial": ("partial",), "remarks": ("correctedremarks","remarks")}
    for i, row in enumerate(table):
        normalized = [key(x) for x in row]
        columns = {k: next((j for j,x in enumerate(normalized) if x in v), None) for k,v in aliases.items()}
        if all(columns[k] is not None for k in ("borough","block","lot","crfn","doc_date","recorded","amount")):
            break
    else:
        raise ValueError("Expected ACRIS results columns not found")
    result = []
    for row in table[i+1:]:
        if not any(compact(x) for x in row):
            continue
        def cell(name):
            j=columns[name]
            return compact(row[j]) if j is not None and j<len(row) else ""
        if cell("borough").upper() != "QUEENS":
            raise ValueError("Unexpected borough or malformed result row")
        crfn=cell("crfn")
        if not re.fullmatch(r"\d{13}",crfn):
            raise ValueError("Invalid/missing CRFN")
        block,lot=int(cell("block")),int(cell("lot"))
        if not (0<block<=99999 and 0<lot<=9999):
            raise ValueError("Invalid parcel")
        doc=datetime.strptime(cell("doc_date"),"%m/%d/%Y").date().isoformat()
        stamp=datetime.strptime(cell("recorded"),"%m/%d/%Y %I:%M:%S %p")
        if stamp.date()!=target:
            raise ValueError("Recorded date outside requested day")
        amount=cell("amount").replace(",","").replace("$","")
        try:
            n=Decimal(amount) if amount else None
            if n is not None and (not n.is_finite() or n<0):
                raise ValueError("Invalid amount")
        except InvalidOperation as e:
            raise ValueError("Invalid amount") from e
        result.append({"crfn":crfn,"bbl":f"4{block:05d}{lot:04d}","document_date":doc,
            "recorded_at_et":stamp.isoformat(),"document_amount":str(n) if n is not None else None,
            "partial":cell("partial"),"remarks":cell("remarks")})
    return result

def deduplicate(rows):
    docs={}
    for row in rows:
        crfn=row["crfn"]
        d=docs.setdefault(crfn,{"crfn":crfn,"document_date":row["document_date"],
            "recorded_at_et":row["recorded_at_et"],"document_amount":row["document_amount"],"lots":{}})
        if any(d[k]!=row[k] for k in ("document_date","recorded_at_et","document_amount")):
            raise ValueError("Conflicting document metadata for "+crfn)
        lot={k:row[k] for k in ("bbl","partial","remarks")}
        if row["bbl"] in d["lots"] and d["lots"][row["bbl"]]!=lot:
            raise ValueError("Conflicting lot metadata")
        d["lots"][row["bbl"]]=lot
    return sorted(({**d,"lots":list(d["lots"].values())} for d in docs.values()),key=lambda d:(d["recorded_at_et"],d["crfn"]),reverse=True)

def match_documents(docs, parcels):
    """Only exact parcel matches. Never infer an area from a nearby lot."""
    matched=[]
    unmatched=0
    for d in docs:
        lots=[]
        for lot in d["lots"]:
            parcel=parcels.get(lot["bbl"])
            if parcel is None:
                unmatched+=1
                continue
            if parcel["neighborhood"] not in ("FOREST HILLS","REGO PARK","KEW GARDENS"):
                raise ValueError("Unexpected directory neighborhood")
            lots.append({**lot,**{k:parcel[k] for k in ("neighborhood","address","lat","lon") if k in parcel}})
        if lots:
            matched.append({**d,"lots":lots,"total_document_lots":len(d["lots"])})
    return matched,unmatched

def validate_range(text, row_count, expected_start):
    m=re.search(r"Records\s+(\d+)\s*[-–]\s*(\d+)",text,re.I)
    if not m:
        raise ValueError("Result pagination range not found")
    start,end=map(int,m.groups())
    if start!=expected_start or end<start or end-start+1!=row_count:
        raise ValueError("Incomplete or inconsistent result page")
    return end

def guard(page):
    if urlparse(page.url).hostname!=HOST or urlparse(page.url).scheme!="https":
        raise RuntimeError("Unexpected ACRIS destination")
    body=page.locator("body").inner_text(timeout=15000)
    if re.search(r"access denied|verify you are human|captcha|request blocked|too many requests|bandwidth limit exceeded",body,re.I):
        raise RuntimeError("ACRIS access restriction encountered; stopping")
    return body

def select_matching(page, pattern, required=True):
    matches=[]
    for select in page.locator("select:visible").all():
        for opt in select.locator("option").all():
            label=compact(opt.inner_text())
            if re.fullmatch(pattern,label,re.I):
                matches.append((select,label))
    if len(matches)!=1:
        if not required and not matches:return False
        raise RuntimeError("Could not identify unique ACRIS dropdown option: "+pattern)
    select,label=matches[0]
    select.select_option(label=label)
    return True

def search(target):
    # Permission must be independently established; this is not an evasion mechanism.
    if os.environ.get("ACRIS_AUTOMATION_AUTHORIZED")!="yes":
        raise RuntimeError("DOF authorization not confirmed; no ACRIS request sent")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser=p.chromium.launch()
        context=browser.new_context(accept_downloads=False)
        page=context.new_page()
        page.set_default_timeout(15000)
        denied=[]
        transferred=[0]
        def response_seen(r):
            if urlparse(r.url).hostname==HOST:
                if r.status in (401,403,429,503):
                    denied.append((r.status, urlparse(r.url).path))
                try: transferred[0]+=int(r.headers.get("content-length","0"))
                except ValueError: pass
        page.on("response",response_seen)
        # No image downloads, tracking or document printing. No proxy or stealth.
        context.route("**/*",lambda route: route.abort() if route.request.resource_type in ("image","media","font") else route.continue_())
        def check():
            if denied:
                raise RuntimeError(f"ACRIS access response(s) {denied}; stopping without retry")
            if transferred[0]>10*1024*1024:
                raise RuntimeError(f"Conservative transfer limit reached ({transferred[0]} declared bytes); stopping without retry")
            return guard(page)
        try:
            page.goto(HOME,wait_until="domcontentloaded")
            check()
            page.get_by_text("Search Property Records",exact=True).click()
            page.wait_for_load_state("domcontentloaded")
            check()
            page.get_by_text("Document Type",exact=True).click()
            page.wait_for_load_state("domcontentloaded")
            check()
            select_matching(page,r"All Document Classes",required=False)
            select_matching(page,r"DEED")
            select_matching(page,r"QUEENS")
            select_matching(page,r"Specific Date Range|Date Range|Custom Date Range|Specific Dates")
            inputs=page.locator("input:visible").evaluate_all("(xs)=>xs.filter(x=>!x.disabled&&!x.readOnly&&['text','number','tel',''].includes(x.type)).map(x=>({name:x.name,max:x.maxLength}))")
            if len(inputs)!=6 or [x["max"] for x in inputs] != [2,2,4,2,2,4]:
                raise RuntimeError("Unverified date input layout; stopping before search")
            # Use validated unique field names; do not guess hidden values.
            if len({x["name"] for x in inputs})!=6 or any(not re.fullmatch(r"[A-Za-z0-9_.-]+",x["name"]) for x in inputs):
                raise RuntimeError("Unverified date field identifiers")
            for item,value in zip(inputs,[target.strftime("%m"),target.strftime("%d"),target.strftime("%Y")]*2):
                page.locator('input[name="'+item["name"]+'"]:visible').fill(value)
            page.get_by_role("button",name="Search",exact=True).click()
            page.wait_for_load_state("domcontentloaded")
            body=check()
            if re.search(r"No (?:matching )?records (?:found|were found)|No documents found",body,re.I):
                return []
            # Existing manual test verified 99-row option. If unavailable, retain pagination.
            select_matching(page,r"99",required=False)
            page.wait_for_load_state("domcontentloaded")
            rows=[]; expected=1
            for _ in range(MAX_PAGES):
                body=check()
                if not re.search(r"QUEENS",body,re.I) or not re.search(r"\bDEED\b",body):
                    raise RuntimeError("Result criteria not confirmed")
                tables=page.locator("table").evaluate_all("(ts)=>ts.map(t=>Array.from(t.rows,r=>Array.from(r.cells,c=>c.innerText)))")
                candidates=[]
                for table in tables:
                    if any({"borough","crfn","lot"}.issubset({key(c) for c in row}) for row in table):
                        candidates.append(table)
                if len(candidates)!=1:
                    raise RuntimeError("Results table ambiguous or missing")
                batch=parse_table(candidates[0],target)
                end=validate_range(body,len(batch),expected)
                rows.extend(batch)
                next_link=page.get_by_role("link",name="next",exact=True)
                if not next_link.count() or not next_link.first.is_visible() or next_link.first.get_attribute("aria-disabled")=="true":
                    # Require explicit absence of an actionable next link.
                    return rows
                if next_link.count()!=1:
                    raise RuntimeError("Ambiguous pagination")
                next_link.click()
                page.wait_for_load_state("domcontentloaded")
                expected=end+1
            raise RuntimeError("Page limit reached; no partial results published")
        finally:
            browser.close()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--date",required=True,type=date.fromisoformat)
    parser.add_argument("--output",default="acris-test.json")
    args=parser.parse_args()
    from zoneinfo import ZoneInfo
    if args.date>=datetime.now(ZoneInfo("America/New_York")).date():
        raise SystemExit("Use a completed New York calendar day")
    # Do not access ACRIS unless our neighborhood directory is available.
    directory=json.loads((Path(__file__).resolve().parent/"data"/"parcels.json").read_text())
    parcels=directory["parcels"]
    if not parcels:
        raise ValueError("Empty parcel directory")
    rows=search(args.date)
    docs=deduplicate(rows)
    matched,unmatched=match_documents(docs,parcels)
    out={"recording_date":args.date.isoformat(),"source":"ACRIS public document type search",
         "borough":"QUEENS","document_type":"DEED","row_count":len(rows),"unique_documents":len(docs),
         "local_documents":len(matched),"unmatched_lots":unmatched,"scope":directory["scope"],"documents":matched}
    path=Path(args.output)
    path.write_text(json.dumps(out,indent=2)+"\n")
    print(f"Validated {len(rows)} parcel rows / {len(docs)} unique documents; {len(matched)} matched local deeds. Test output only; no feed publication.")

if __name__=="__main__":
    main()
