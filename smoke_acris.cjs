const A=require("./acris.js");
const sales=require("./data/sales.json");
async function main(){
  const origin="https://illmilky.github.io";
  const fetcher=async (url,options={})=>{
    const response=await fetch(url,{...options,headers:{...options.headers,Origin:origin}});
    if(response.ok){
      const cors=response.headers.get("access-control-allow-origin");
      if(cors!=="*"&&cors!==origin)throw Error("Browser CORS not confirmed for "+new URL(url).pathname);
    }
    return response;
  };
  for(const [name,id] of Object.entries(A.DATA)){
    const r=await fetcher(A.url(id,{"$select":"document_id","$limit":"1"}),{signal:AbortSignal.timeout(30000)});
    if(!r.ok)throw Error(name+" HTTP "+r.status);
    const rows=await r.json();
    if(!Array.isArray(rows)||!rows.length)throw Error(name+" missing test row");
    console.log(name+" reachable; CORS confirmed");
  }
  const candidates=sales.transactions.filter(s=>s.in_current_source&&s.property_type==="CONDO"&&s.sale_price>1000).slice(0,3);
  let matches=0;
  for(const s of candidates){
    const r=await A.lookup(s,{fetcher,signal:AbortSignal.timeout(45000)});
    if(r.partiesUnavailable)throw Error("Party lookup incomplete in smoke test");
    matches+=r.docs.length;
    console.log("Test parcel: "+r.docs.length+" recent documents; truncated="+r.truncated);
    if(matches)break;
  }
  if(!matches)throw Error("No recent deed/mortgage joins in three test parcels; investigate coverage");
  console.log("Joined documents verified: "+matches);
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
