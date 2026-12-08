/* NYC ACRIS lookup, loaded on demand. No server, credentials or persistent storage. */
(function(root){
"use strict";
const BASE="https://data.cityofnewyork.us/resource/";
const DATA={legals:"8h5j-fqxa",master:"bnx9-e6tj",parties:"636b-3b5g"};
const SCOPE=new Set(["FOREST HILLS","REGO PARK","KEW GARDENS"]);
const TYPES={DEED:"DEED",MTGE:"MORTGAGE"};
const quote=v=>"'"+String(v).replace(/'/g,"''")+"'";
const normalizeUnit=v=>String(v||"").trim().toUpperCase().replace(/^(?:APT\.?\s+|UNIT\s+|#\s*)/,"").trim();
const validUnit=v=>/^[A-Z]*[0-9]+[A-Z0-9-]*$/.test(v);
function parcel(s){
  if(!SCOPE.has(s.neighborhood)||!/^4\d{9}$/.test(s.bbl||""))throw Error("Property outside supported scope or missing BBL.");
  const where="borough = 4 AND block = "+Number(s.bbl.slice(1,6))+" AND lot = "+Number(s.bbl.slice(6));
  if(s.property_type!=="CO-OP")return {where,label:"EXACT TAX LOT / PROPERTY DOCUMENTS"};
  const unit=normalizeUnit(s.unit), parts=String(s.address||"").split(",");
  const suffix=parts.length>1?normalizeUnit(parts.at(-1)):"";
  if(unit&&validUnit(suffix)&&unit!==suffix)throw Error("Conflicting co-op apartment identifiers.");
  const chosen=unit||suffix;
  if(!validUnit(chosen))throw Error("No reliable co-op unit; building records are not treated as apartment records.");
  return {where:where+" AND upper(unit) in ("+quote(chosen)+","+quote("#"+chosen)+","+quote("APT "+chosen)+","+quote("UNIT "+chosen)+")",label:"EXACT TAX LOT AND CO-OP UNIT / REAL PROPERTY RECORDS ONLY"};
}
function url(dataset,params){return BASE+dataset+".json?"+new URLSearchParams(params);}
async function query(dataset,params,fetcher,signal){
  const response=await fetcher(url(dataset,params),{signal,headers:{Accept:"application/json"}});
  if(!response.ok)throw Error("NYC Open Data returned HTTP "+response.status);
  const data=await response.json();
  if(!Array.isArray(data))throw Error("Unexpected city API response");
  return data;
}
function chunks(items,size){const result=[];for(let i=0;i<items.length;i+=size)result.push(items.slice(i,i+size));return result;}
function validId(s){return typeof s==="string"&&/^[A-Z0-9-]{1,40}$/i.test(s);}
function cutoffDate(now){const d=new Date(now);d.setUTCFullYear(d.getUTCFullYear()-1);return d.toISOString().slice(0,10)+"T00:00:00";}
async function lookup(s,{fetcher=globalThis.fetch,signal,now=new Date()}={}){
  const p=parcel(s);
  const legal=await query(DATA.legals,{"$select":"distinct document_id","$where":p.where,"$order":"document_id DESC","$limit":"1001"},fetcher,signal);
  const ids=[...new Set(legal.map(x=>x.document_id).filter(validId))];
  const truncated=legal.length>1000;
  const master=[];
  let joinedMasterCount=0;
  for(const batch of chunks(ids.slice(0,1000),100)){
    const where="document_id in ("+batch.map(quote).join(",")+")";
    const result=await query(DATA.master,{"$select":"document_id,crfn,doc_type,document_date,recorded_datetime,document_amt,percent_trans,good_through_date","$where":where,"$limit":"1000"},fetcher,signal);
    joinedMasterCount+=result.filter(x=>batch.includes(x.document_id)).length;
    master.push(...result.filter(x=>batch.includes(x.document_id)&&Object.hasOwn(TYPES,x.doc_type)));
  }
  const all=[...new Map(master.map(x=>[x.document_id,x])).values()].sort((a,b)=>String(b.recorded_datetime||"").localeCompare(String(a.recorded_datetime||""))||a.document_id.localeCompare(b.document_id));
  const docs=all.slice(0,20).map(x=>({...x,document_label:TYPES[x.doc_type],parties:[]}));
  let partiesUnavailable=false;
  if(docs.length){
    try{
      const result=await query(DATA.parties,{"$select":"document_id,party_type,name","$where":"document_id in ("+docs.map(x=>quote(x.document_id)).join(",")+")","$limit":"2000"},fetcher,signal);
      const byId=new Map(docs.map(x=>[x.document_id,x]));
      for(const party of result){const doc=byId.get(party.document_id);if(!doc||!party.name)continue;const value={party_type:String(party.party_type||""),name:String(party.name)};if(!doc.parties.some(x=>x.name===value.name&&x.party_type===value.party_type))doc.parties.push(value);}
      partiesUnavailable=result.length>=2000;
    }catch(e){if(signal?.aborted)throw e;partiesUnavailable=true;}
  }
  return {scope:p.label,docs,matchingCount:all.length,truncated,partiesUnavailable,legalIdCount:ids.length,joinedMasterCount,recentCount:all.filter(d=>String(d.recorded_datetime||"")>=cutoffDate(now)).length};
}
const api={parcel,url,lookup,cutoffDate,DATA};
if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.Acris=api;
})(typeof globalThis!=="undefined"?globalThis:this);
