/* Local-only importer for the user-initiated Safari ACRIS shortcut. */
(function(root){
"use strict";
const KEY="nyc-acris-local-v1", AREAS=new Set(["FOREST HILLS","REGO PARK","KEW GARDENS"]);
function day(value){
  const m=String(value).match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})\b/);
  if(!m)throw Error("Invalid ACRIS date");
  const s=m[3]+"-"+m[1].padStart(2,"0")+"-"+m[2].padStart(2,"0");
  const d=new Date(s+"T00:00:00Z");
  if(!Number.isFinite(+d)||d.toISOString().slice(0,10)!==s)throw Error("Invalid calendar date");
  return s;
}
function propertyType(buildingClass){
  const prefix=String(buildingClass||"").trim().toUpperCase()[0];
  return ({A:"SINGLE FAMILY",B:"TWO FAMILY",C:"WALK-UP / RESIDENTIAL",D:"ELEVATOR APARTMENT",R:"CONDO TAX LOT"})[prefix]||"OTHER / UNCLASSIFIED";
}
function parse(text,directory){
  const input=typeof text==="string"?JSON.parse(text):text;
  if(!input||!Array.isArray(input.deeds)||!Number.isInteger(input.count)||input.count!==input.deeds.length||input.count<1||input.count>10000)throw Error("Invalid or empty shortcut results");
  if(!directory||!directory.parcels||Object.keys(directory.parcels).length<1000)throw Error("Parcel directory unavailable");
  const docs=new Map(),dates=new Set(),seen=new Set(),local=[];
  for(const r of input.deeds){
    if(!r||r.borough!=="QUEENS"||!/^\d{1,5}$/.test(r.block)||!/^\d{1,4}$/.test(r.lot)||!/^\d{13}$/.test(r.crfn)||+r.block===0||+r.lot===0)throw Error("Invalid Queens parcel or CRFN");
    const bbl="4"+String(r.block).padStart(5,"0")+String(r.lot).padStart(4,"0"),id="acris:"+r.crfn+":"+bbl;
    const recorded=day(r.recordedDate),doc=day(r.documentDate);
    dates.add(recorded);
    const amount=String(r.amount??"").trim().replace(/[$,]/g,"");
    if(!/^\d+(?:\.\d{1,2})?$/.test(amount)||!Number.isFinite(+amount)||+amount>Number.MAX_SAFE_INTEGER)throw Error("Invalid document amount");
    const metadata=[recorded,doc,Number(amount)].join("|");
    if(docs.has(r.crfn)&&docs.get(r.crfn)!==metadata)throw Error("Conflicting CRFN metadata");
    docs.set(r.crfn,metadata);
    if(seen.has(id))continue;
    seen.add(id);
    const p=directory.parcels[bbl];
    if(!p||!AREAS.has(p.neighborhood))continue;
    local.push({id,bbl,crfn:r.crfn,address:p.address||bbl,neighborhood:p.neighborhood,property_type:propertyType(p.building_class),building_class:p.building_class||"",sale_date:doc,recorded_date:recorded,first_detected_et:recorded,document_amount:Number(amount),source:"ACRIS DEED",price_flag:+amount<=1000?"NOMINAL / REVIEW":"",lat:p.lat,lon:p.lon});
  }
  if(dates.size!==1)throw Error("Import one recording day at a time");
  return {day:[...dates][0],row_count:input.count,document_count:docs.size,local,matched_lots:local.length,local_documents:new Set(local.map(x=>x.crfn)).size,unmatched_lots:seen.size-local.length};
}
function merge(existing,incoming){
  const m=new Map(existing.map(x=>[x.id,x]));
  let added=0;
  for(const x of incoming.local){
    const old=m.get(x.id);
    if(old&&(old.document_amount!==x.document_amount||old.recorded_date!==x.recorded_date||old.sale_date!==x.sale_date))throw Error("Existing deed differs; review before import");
    if(!old)added++;
    m.set(x.id,x);
  }
  return {records:[...m.values()],added};
}
function read(storage){const x=JSON.parse(storage.getItem(KEY)||"[]");if(!Array.isArray(x))throw Error("Invalid saved deed archive");return x;}
function save(storage,records){storage.setItem(KEY,JSON.stringify(records));}
function weekly(records,w){return records.filter(x=>x.recorded_date>=w.start&&x.recorded_date<=w.today).sort((a,b)=>b.recorded_date.localeCompare(a.recorded_date)||a.address.localeCompare(b.address));}
// Presentation only: keep all imported CRFN/BBL rows in the archive.
function transactions(records){
  const groups=new Map();
  for(const row of records){
    if(!row||!/^\d{13}$/.test(row.crfn))continue;
    if(!groups.has(row.crfn))groups.set(row.crfn,new Map());
    const lots=groups.get(row.crfn);
    if(!lots.has(row.bbl))lots.set(row.bbl,row);
  }
  const result=[];
  for(const lots of groups.values()){
    const items=[...lots.values()].sort((a,b)=>String(a.address).localeCompare(String(b.address))||a.bbl.localeCompare(b.bbl));
    const first=items[0],amount=first.document_amount;
    if(!Number.isFinite(amount)||amount<=1000)continue;
    // Conflicting document-level metadata must not produce an arbitrary price.
    if(items.some(x=>x.document_amount!==amount||x.recorded_date!==first.recorded_date||x.sale_date!==first.sale_date))continue;
    result.push({...first,lots:items});
  }
  return result.sort((a,b)=>b.recorded_date.localeCompare(a.recorded_date)||a.address.localeCompare(b.address)||a.crfn.localeCompare(b.crfn));
}
function decodeLink(hash){
  const prefix="#acris-v1=";
  if(!hash.startsWith(prefix))throw Error("No ACRIS import data in link");
  const encoded=hash.slice(prefix.length);
  if(!/^[A-Za-z0-9_-]+$/.test(encoded)||encoded.length>32000)throw Error("Invalid or oversized import link");
  let x;
  try{
    const raw=atob(encoded.replace(/-/g,"+").replace(/_/g,"/"));
    x=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(Uint8Array.from(raw,c=>c.charCodeAt(0))));
  }catch(e){throw Error("Invalid ACRIS import link");}
  if(!x||x.v!==1||!Number.isInteger(x.count)||x.count<1||x.count>99||!Array.isArray(x.rows)||x.rows.length!==x.count)throw Error("Invalid ACRIS page count");
  return {count:x.count,deeds:x.rows.map(r=>{
    if(!Array.isArray(r)||r.length!==6||r.some(v=>typeof v!=="string"))throw Error("Invalid ACRIS row");
    const [block,lot,crfn,documentDate,recordedDate,amount]=r;
    return {borough:"QUEENS",block,lot,crfn,documentDate,recordedDate,amount};
  })};
}
function decodeHandoff(text){
  const value=String(text||"").trim();
  if(value.startsWith("{"))return JSON.parse(value);
  if(value.startsWith("#"))return decodeLink(value);
  let url;
  try{url=new URL(value)}catch(e){throw Error("Paste the ACRIS shortcut result or complete import link");}
  if(url.protocol!=="https:"||url.hostname!=="illmilky.github.io"||url.pathname!=="/nyc-real-estate-tracker/import.html")throw Error("Unexpected import link");
  return decodeLink(url.hash);
}
const api={parse,merge,read,save,weekly,decodeLink,decodeHandoff,propertyType,transactions};
if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.AcrisImport=api;
})(typeof globalThis!=="undefined"?globalThis:this);
