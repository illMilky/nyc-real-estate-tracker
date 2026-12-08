const A=require("./acris.js");
const sales=require("./data/sales.json");
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));

async function main(){
  const origin="https://illmilky.github.io";
  const deadline=AbortSignal.timeout(210000);
  const fetcher=async (url,options={})=>{
    const dataset=new URL(url).pathname.split("/").pop();
    const parent=options.signal?AbortSignal.any([deadline,options.signal]):deadline;
    for(let attempt=1;attempt<=3;attempt++){
      try{
        const response=await fetch(url,{...options,signal:AbortSignal.any([parent,AbortSignal.timeout(35000)]),headers:{...options.headers,Origin:origin}});
        if(response.status===429||response.status>=500){
          await response.body?.cancel();
          throw Error("HTTP "+response.status);
        }
        if(!response.ok)throw Object.assign(Error(dataset+" HTTP "+response.status),{permanent:true});
        const cors=response.headers.get("access-control-allow-origin");
        if(cors!=="*"&&cors!==origin)throw Object.assign(Error("Browser CORS not confirmed for "+dataset),{permanent:true});
        const rows=await response.json();
        console.log(dataset+" reachable; CORS confirmed; "+rows.length+" targeted rows");
        return {ok:true,json:async()=>rows};
      }catch(e){
        if(parent.aborted||e.permanent||attempt===3)throw Error(dataset+": "+e.message);
        console.log(dataset+" attempt "+attempt+" failed: "+e.message+"; retrying");
        await sleep(1000*attempt);
      }
    }
  };
  // Avoid unfiltered scans on very large datasets. The actual parcel lookup
  // verifies Legals, Master and Parties using the same predicates as the app.
  const eligible=sales.transactions.filter(s=>s.in_current_source&&s.sale_price>1000);
  const candidates=[...eligible.filter(s=>s.property_type==="SINGLE FAMILY").slice(0,3),...eligible.filter(s=>s.property_type==="CONDO").slice(0,3)];
  let matches=0;
  for(const s of candidates){
    const r=await A.lookup(s,{fetcher,signal:deadline});
    console.log("Test parcel: "+r.legalIdCount+" legal IDs, "+r.joinedMasterCount+" master joins, "+r.docs.length+" deeds/mortgages, "+r.recentCount+" recorded in past year; truncated="+r.truncated);
    if(!r.docs.length)continue;
    if(r.partiesUnavailable)throw Error("Party lookup incomplete in targeted smoke test");
    if(!r.docs.some(d=>d.parties.length))throw Error("No joined party records returned for matched documents");
    matches+=r.docs.length;
    break;
  }
  if(!matches)throw Error("No deed/mortgage joins in six test parcels; investigate coverage");
  console.log("Joined documents and party records verified: "+matches);
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
