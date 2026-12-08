"""Import the official Queens annual sales spreadsheets, separately from the rolling feed."""
import hashlib
import io
import json
import math
import re
import time
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen
from pathlib import Path

from tracker import OUT, NEIGHBORHOODS, normalize, clean
from history import property_id

PAGE = "https://www.nyc.gov/site/finance/property/property-annualized-sales-update.page"
MIRROR = PAGE.replace("www.nyc.gov", "home4.nyc.gov")
TARGET = OUT.parent / "annual"
FIRST_YEAR = 2003
VERSION = 1

def download(url):
    for attempt in range(3):
        try:
            req = Request(url, headers={"User-Agent": "Mozilla/5.0 NYC Sales Research"})
            with urlopen(req, timeout=90) as response:
                data = response.read(40 * 1024 * 1024 + 1)
            if not data or len(data) > 40 * 1024 * 1024:
                raise ValueError("Unexpected download size")
            return data
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

def file_year(url):
    path = urlparse(url).path.lower()
    name = path.rsplit("/", 1)[-1]
    m = re.fullmatch(r"(?:sales_)?(20\d\d)_queens\.xlsx?", name)
    if m:
        return int(m.group(1))
    m = re.fullmatch(r"sales_queens_(\d{2}|20\d\d)\.xlsx?", name)
    if m:
        y = int(m.group(1))
        return y + 2000 if y < 100 else y
    return None

class Links(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.urls = {}
    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href")
        if not href:
            return
        url = urljoin(self.page, href)
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in ("www.nyc.gov","home4.nyc.gov","www1.nyc.gov"):
            return
        year = file_year(url)
        if year and year >= FIRST_YEAR:
            self.urls[year] = url

def discover(html, page=PAGE):
    p = Links(page)
    p.feed(html)
    return p.urls

def column(v):
    return re.sub(r"[^a-z0-9]+", "_", str(v or "").strip().lower()).strip("_")

REQUIRED = {"borough","neighborhood","building_class_category","block","lot","address","sale_price","sale_date"}

def cell_int(v):
    if v is None or str(v).strip() in ("","-","N/A"):
        return None
    try:
        n = Decimal(str(v).strip().replace(",","").replace("$",""))
        return int(n) if n.is_finite() and n == n.to_integral_value() else None
    except (InvalidOperation, ValueError):
        return None

def sale_date(v):
    if isinstance(v, (datetime,date)):
        return v.date().isoformat() if isinstance(v,datetime) else v.isoformat()
    for fmt in ("%Y-%m-%d","%m/%d/%Y","%m/%d/%y","%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(str(v).strip(),fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError("Invalid sale date: "+str(v))

def read_rows(raw):
    if raw[:4] == b"PK\x03\x04":
        import openpyxl
        book = openpyxl.load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
        try:
            for sheet in book.worksheets:
                yield from sheet.iter_rows(values_only=True)
                break
        finally:
            book.close()
    elif raw[:8] == bytes.fromhex("d0cf11e0a1b11ae1"):
        import xlrd
        book = xlrd.open_workbook(file_contents=raw,on_demand=True)
        try:
            sheet = book.sheet_by_index(0)
            for i in range(sheet.nrows):
                yield tuple(xlrd.xldate.xldate_as_datetime(c.value,book.datemode) if c.ctype==xlrd.XL_CELL_DATE else c.value for c in sheet.row(i))
        finally:
            book.release_resources()
    else:
        raise ValueError("Not an Excel workbook")

def parse(rows, year):
    header=None
    records={}
    errors=Counter()
    seen=Counter()
    for row in rows:
        if header is None:
            cols=[column(c) for c in row]
            if REQUIRED <= set(cols):
                header=cols
            continue
        r=dict(zip(header,row))
        area=clean(r.get("neighborhood"))
        if area not in NEIGHBORHOODS:
            continue
        seen[area]+=1
        try:
            if cell_int(r.get("borough")) != 4:
                raise ValueError("wrong borough")
            sold=sale_date(r.get("sale_date"))
            if int(sold[:4])!=year:
                raise ValueError("sale date outside file year")
            row2=dict(r, borough="4", sale_date=sold)
            for k in ("block","lot","sale_price","year_built","residential_units","commercial_units","gross_square_feet","land_square_feet","zip_code"):
                row2[k]=cell_int(r.get(k))
            if not (0 < (row2["block"] or 0) <= 99999 and 0 < (row2["lot"] or 0) <= 9999):
                raise ValueError("invalid BBL")
            row2["building_class_at_time_of"]=r.get("building_class_at_time_of_sale",r.get("building_class_at_time_of"))
            s=normalize(row2)
            s["property_id"]=property_id(s)
            s["source_year"]=year
            if s["id"] in records:
                records[s["id"]]["source_occurrences"]+=1
            else:
                s["source_occurrences"]=1
                records[s["id"]]=s
        except (ValueError,KeyError,TypeError,OverflowError) as e:
            errors[str(e).split(":")[0]]+=1
    if header is None:
        raise ValueError("Missing required spreadsheet headers")
    if set(seen)!=set(NEIGHBORHOODS) or not records:
        raise ValueError("Missing target neighborhood coverage")
    if errors and sum(errors.values()) > max(5, sum(seen.values())*.01):
        raise ValueError(f"Too many rejected rows {dict(errors)}")
    if set(s["neighborhood"] for s in records.values())!=set(NEIGHBORHOODS):
        raise ValueError("No valid records for one or more neighborhoods")
    return {"year":year,"source_rows":sum(seen.values()),"rejected_rows":sum(errors.values()),"rejection_reasons":dict(errors),"transactions":sorted(records.values(),key=lambda s:(s["sale_date"],s["id"]),reverse=True)}

def write_json(path, obj):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj,ensure_ascii=False,separators=(",",":"))+"\n")
    temp.replace(path)

def main():
    last_error=None
    for page in (PAGE,MIRROR):
        try:
            urls=discover(download(page).decode("utf-8",errors="replace"),page)
            if not urls or set(range(FIRST_YEAR,max(urls)+1))-set(urls) or max(urls)<datetime.now(timezone.utc).year-1:
                raise ValueError("Incomplete annual archive listing: "+str(sorted(urls)))
            break
        except (OSError,ValueError) as e:
            last_error=e
    else:
        raise ValueError("Could not validate official archive listing") from last_error
    TARGET.mkdir(parents=True,exist_ok=True)
    previous={}
    manifest_path=TARGET/"manifest.json"
    if manifest_path.exists():
        previous=json.loads(manifest_path.read_text())
    old_years={int(x["year"]):x for x in previous.get("years",[])}
    if old_years.keys()-urls.keys():
        raise ValueError("Previously published years missing from official listing")
    years=[]
    area_records={a:[] for a in NEIGHBORHOODS}
    for y,url in sorted(urls.items()):
        raw=download(url)
        sha=hashlib.sha256(raw).hexdigest()
        old=old_years.get(y,{})
        cache=TARGET/f"{y}.json"
        if old.get("sha256")==sha and cache.exists() and previous.get("schema_version")==VERSION:
            data=json.loads(cache.read_text())
        else:
            data=parse(read_rows(raw),y)
        data.update(source_url=url,sha256=sha)
        years.append({k:v for k,v in data.items() if k!="transactions"} | {"unique_records":len(data["transactions"])})
        for s in data["transactions"]:
            area_records[s["neighborhood"]].append(s)
        write_json(cache,data)
        print(f"{y}: {len(data['transactions'])} unique records, {data['rejected_rows']} rejected",flush=True)
    summary={"schema_version":VERSION,"source":"NYC DOF Annualized Sales / Queens","neighborhood_scope":list(NEIGHBORHOODS),"first_year":min(urls),"last_year":max(urls),"years":years,"unique_records":sum(len(a) for a in area_records.values()),"by_neighborhood":{a:len(v) for a,v in area_records.items()},"identified_records":sum(bool(s["property_id"]) for v in area_records.values() for s in v)}
    for area,sales in area_records.items():
        index={}
        for s in sales:
            if s["property_id"]:
                index.setdefault(s["property_id"],[]).append({k:s[k] for k in ("id","sale_date","sale_price","source_occurrences","source_year","price_flag")})
        for items in index.values():
            items.sort(key=lambda s:(s["sale_date"],s["id"]),reverse=True)
        write_json(TARGET/(area.lower().replace(" ","-")+".json"),{"source":summary["source"],"neighborhood":area,"first_year":summary["first_year"],"last_year":summary["last_year"],"properties":index})
    if {k:v for k,v in previous.items() if k!="updated_at"}!=summary:
        summary["updated_at"]=datetime.now(timezone.utc).isoformat()
    else:
        summary["updated_at"]=previous["updated_at"]
    write_json(manifest_path,summary)
    print(json.dumps({k:v for k,v in summary.items() if k!="years"}))

if __name__=="__main__":
    main()
