const test=require("node:test"),assert=require("node:assert/strict"),a=require("./acris-import.js");
const directory={parcels:Object.fromEntries(Array.from({length:1000},(_,i)=>["4"+String(i+1).padStart(5,"0")+"0001",{neighborhood:"FOREST HILLS",address:"TEST",lat:40.72,lon:-73.84}]))};
const r={borough:"QUEENS",block:"1",lot:"1",crfn:"2026000000001",documentDate:"11/17/2026",recordedDate:"12/4/2026 3:15:04 PM",amount:"735,000"};
const input=(...deeds)=>({count:deeds.length,deeds});
test("exact match and repeated CRFN on different lots",()=>{const x=a.parse(input(r,{...r,block:"2"},{...r,block:"5000"}),directory);assert.equal(x.local.length,2);assert.equal(x.local_documents,1);assert.equal(x.document_count,1);assert.equal(x.unmatched_lots,1);assert.equal(x.local[0].document_amount,735000);assert.equal(x.day,"2026-12-04");});
test("duplicate import and conflict",()=>{const x=a.parse(input(r),directory);const m=a.merge([],x);assert.equal(m.added,1);assert.equal(a.merge(m.records,x).added,0);const c=a.merge(m.records,a.parse(input({...r,amount:"1"}),directory));assert.deepEqual(c.conflicts,[r.crfn]);assert.deepEqual(c.records,m.records);});
test("weekly reset preserves archive",()=>{const x=a.parse(input(r),directory);assert.equal(a.weekly(x.local,{start:"2026-12-07",today:"2026-12-07"}).length,0);assert.equal(x.local.length,1);});
test("reject bad counts and dates",()=>{assert.throws(()=>a.parse({count:89,deeds:[r]},directory));assert.throws(()=>a.parse(input({...r,recordedDate:"2/30/2026"}),directory));assert.throws(()=>a.parse(input({...r,recordedDate:"invalid"}),directory));});
test("zero amount and local storage",()=>{const x=a.parse(input({...r,amount:"0"}),directory);assert.equal(x.local[0].document_amount,0);const m=new Map(),s={getItem:k=>m.get(k),setItem:(k,v)=>m.set(k,v)};a.save(s,x.local);assert.deepEqual(a.read(s),x.local);});

function link(rows,count=rows.length){return "#acris-v1="+Buffer.from(JSON.stringify({v:1,count,rows})).toString("base64url");}
const tuple=[r.block,r.lot,r.crfn,r.documentDate,r.recordedDate,r.amount];
test("direct link round trip: 89 rows",()=>{const rows=Array.from({length:89},(_,i)=>[String(i+1),"1",String(2026000000001+i),r.documentDate,r.recordedDate,r.amount]);const h=link(rows);assert.ok(h.length<16000);const x=a.decodeLink(h);assert.equal(x.count,89);assert.equal(a.parse(x,directory).local_documents,89);});
test("direct link rejects malformed or oversized pages",()=>{assert.throws(()=>a.decodeLink(link([tuple],89)));assert.throws(()=>a.decodeLink(link(Array(100).fill(tuple))));assert.throws(()=>a.decodeLink("#acris-v1="+ "a".repeat(32001)));assert.throws(()=>a.decodeLink(link([["1"]])));assert.throws(()=>a.decodeLink("#wrong=123"));});

test("clipboard recovery accepts original JSON or full direct URL",()=>{
 const hash=link([tuple]);
 assert.deepEqual(a.decodeHandoff("https://illmilky.github.io/nyc-real-estate-tracker/import.html"+hash),a.decodeLink(hash));
 assert.deepEqual(a.decodeHandoff(JSON.stringify(input(r))),input(r));
 assert.throws(()=>a.decodeHandoff("https://example.com/import.html"+hash));
 assert.throws(()=>a.decodeHandoff("https://illmilky.github.io/nyc-real-estate-tracker/import.html"));
});

test("single feed and property detail access",()=>{
 const fs=require("node:fs"),html=fs.readFileSync("index.html","utf8");
 assert.doesNotMatch(html,/id="salesMode"|id="deedsMode"|sourceMode/);
 assert.match(html,/https:\/\/acris-public-feed\.kavishb96\.workers\.dev\/transactions\.json/);
 assert.doesNotMatch(html,/id="importOpen"|AcrisImport\.read\(localStorage\)/);
 assert.match(html,/LAST 30 DAYS/);
 assert.match(html,/AcrisImport\.weekly\(localDeeds/);
 assert.match(html,/archive\.parcels\?\.\[s\.bbl\]/);
 assert.doesNotMatch(html,/r\.append\(historyPanel\(lot\),acrisPanel\(lot\)\)/); // The compact title deed intentionally omits these panels.
 assert.match(html,/visible=AcrisImport\.transactions\(/);
});
test("property filters use building class rather than document type",()=>{
 assert.equal(a.propertyType("A5"),"SINGLE FAMILY");
 assert.equal(a.propertyType("B2"),"TWO FAMILY");
 assert.equal(a.propertyType("R4"),"CONDO TAX LOT");
 assert.equal(a.propertyType(""),"OTHER / UNCLASSIFIED");
});

test("weekly display excludes nominal deeds and groups multiple lots without adding amounts",()=>{
 const x=a.parse(input(r,{...r,block:"2"},{...r,crfn:"2026000000002",amount:"0"},{...r,crfn:"2026000000003",amount:"1,000"},{...r,crfn:"2026000000004",amount:"1,001"}),directory);
 const archive=a.merge([],x).records;
 const view=a.transactions(archive);
 assert.equal(archive.length,5);
 assert.equal(view.length,2);
 assert.equal(view.find(x=>x.crfn===r.crfn).lots.length,2);
 assert.equal(view.find(x=>x.crfn===r.crfn).document_amount,735000);
 assert.equal(view.find(x=>x.crfn==="2026000000004").document_amount,1001);
 assert.equal(a.merge(archive,x).added,0);
});
test("same address with different CRFNs remains separate; repeated lot collapses",()=>{
 const x=a.parse(input(r,{...r,crfn:"2026000000002"}),directory);
 assert.equal(a.transactions([...x.local,x.local[0]]).length,2);
});
test("inconsistent amount on different lots is not displayed as a confirmed amount",()=>{
 const x=a.parse(input(r,{...r,block:"2"}),directory);
 assert.equal(a.transactions([x.local[0],{...x.local[1],document_amount:1}]).length,0);
});

test("multi-day old plus new, repeat, and missing rows never delete",()=>{
 const old=a.parse(input(r),directory);
 const initial=a.merge([],old).records;
 const newer={...r,crfn:"2026000000002",recordedDate:"12/5/2026"};
 const batch=a.parse(input(r,newer,newer),directory);
 assert.deepEqual(batch.days,["2026-12-04","2026-12-05"]);
 assert.equal(batch.day,"2026-12-05");
 const m=a.merge(initial,batch);
 assert.equal(m.addedDeeds,1);assert.equal(m.existingDeeds,1);assert.equal(a.transactions(m.records).length,2);
 assert.equal(a.merge(m.records,batch).added,0);
 assert.equal(a.merge(m.records,old).records.length,2);
});
test("conflicting deed does not block other new deeds",()=>{
 const old=a.merge([],a.parse(input(r),directory)).records;
 const bad={...r,block:"2",amount:"123"};
 const good={...r,crfn:"2026000000003",recordedDate:"12/6/2026"};
 const m=a.merge(old,a.parse(input(bad,good),directory));
 assert.deepEqual(m.conflicts,[r.crfn]);assert.equal(m.addedDeeds,1);assert.equal(m.records.length,2);
 assert.equal(m.records[0].document_amount,735000);
 const c=a.merge(old,a.parse(input(r,bad,good),directory));
 assert.deepEqual(c.conflicts,[r.crfn]);assert.equal(c.addedDeeds,1);assert.equal(c.records.length,2);
});
test("new lot on existing deed is retained without incrementing deed count",()=>{
 const old=a.merge([],a.parse(input(r),directory)).records;
 const m=a.merge(old,a.parse(input({...r,block:"2"}),directory));
 assert.equal(m.added,1);assert.equal(m.addedDeeds,0);assert.equal(m.existingDeeds,1);
 assert.equal(a.transactions(m.records).length,1);assert.equal(a.transactions(m.records)[0].lots.length,2);
});
test("rolling archive keeps exactly 30 calendar dates including today",()=>{
 const records=[{recorded_date:"2026-11-08"},{recorded_date:"2026-11-09"},{recorded_date:"2026-12-08"},{recorded_date:"2026-12-09"}];
 assert.deepEqual(a.retain(records,"2026-12-08"),records.slice(1,3));
});

test("deed card colors are shared by standalone and embedded views",()=>{
 const html=require("node:fs").readFileSync("index.html","utf8");
 const fn=html.match(/^function deedBandColor\(neighborhood\)\{[^\n]+\}$/m);
 assert.ok(fn,"Shared color function must exist");
 const color=require("node:vm").runInNewContext("("+fn[0]+")");
 for(const [name,expected] of [["FOREST HILLS","#b7d3a8"],["REGO PARK","#ade0f2"],["KEW GARDENS","#f2f0e7"],[" forest hills ","#b7d3a8"],["rego park","#ade0f2"],["", "#f2f0e7"],[null,"#f2f0e7"]])assert.equal(color(name),expected,name);
 assert.match(html,/band\.style\.setProperty\("--deed-band-color",deedBandColor\(item\.neighborhood\)\)/);
 assert.match(html,/\$\("embeddedPropertyBackHead"\)\.style\.setProperty\("--deed-band-color",deedBandColor\(item\.neighborhood\)\)/);
 assert.match(html,/detail\(\[item\],false\)/);
 assert.match(html,/\.deed-band\{[^}]*background:var\(--deed-band-color,#f2f0e7\)/);
});

test("standalone feed opens the shared flipping card, not the full map",()=>{
 const html=require("node:fs").readFileSync("index.html","utf8");
 const script=html.match(/<script>\n([\s\S]*?)<\/script>/)[1];
 const section=(start,end)=>script.slice(script.indexOf(start),script.indexOf(end));
 const row=section("function saleRow(s)","function renderFeed");
 assert.match(row,/openPropertyCard\(\[s\]\)/);
 assert.doesNotMatch(row,/openFullMap\(/);
 assert.match(html,/#embeddedPropertyFaces\[data-flipped="true"\] #detailBody\{transform:rotateY\(180deg\);pointer-events:none/);
 assert.match(html,/#embeddedPropertyFaces\[data-flipped="true"\] #embeddedPropertyBack\{transform:rotateY\(0deg\);pointer-events:auto/);
 assert.match(script,/preparePropertyCard\(item\);/);
 assert.match(script,/panel\.addEventListener\("close",\(\)=>\{resetTap\(\);resetPropertyCard\(\)\}\)/);
 const calls=[],els=new Map();
 const $=id=>{if(!els.has(id))els.set(id,{dataset:{},setAttribute(){},focus(){},replaceChildren(){}});return els.get(id)};
 const card=section("function resetPropertyCard()","function updateEmbeddedGPS()");
 const ctx={$,embeddedRendered:false,embeddedFlipped:false,embeddedMap:{resetOpeningGrid(){calls.push(['reset grid'])},alignOpeningGrid({fitView}){calls.push(['align grid',fitView])},cancelFollow(){},setPoints(){},resize(){},focus(lat,lon){calls.push(["focus",lat,lon])}},embeddedPoints:[],embeddedFocus:{lat:40.72,lon:-73.84},embeddedMode:false,embeddedSelected:null,document:{hidden:false},gps:{start(){},stop(){calls.push(["stopGPS"])}},detail(items){calls.push(["detail",items[0].address])},preparePropertyCard(){ctx.embeddedRendered=true},updateEmbeddedGPS(){}};
 require("node:vm").createContext(ctx);
 require("node:vm").runInContext(card,ctx);
 ctx.openPropertyCard([{address:"TEST"}]);
 assert.equal($("embeddedPropertyFaces").dataset.flipped,"false");
 ctx.flipEmbedded(true);
 assert.equal($("embeddedPropertyFaces").dataset.flipped,"true");
 assert.equal($("detailBody").inert,true);
 ctx.flipEmbedded(false);
 assert.equal($("embeddedPropertyFaces").dataset.flipped,"false");
 assert.equal($("detailBody").inert,false);
 assert.equal($("embeddedPropertyBack").inert,true);
 assert.deepEqual(calls,[["detail","TEST"],["reset grid"],["focus",40.72,-73.84],["align grid",false]]);
 ctx.flipEmbedded(true);ctx.resetPropertyCard();
 assert.equal($("embeddedPropertyFaces").dataset.flipped,"false");
 assert.equal(ctx.embeddedRendered,false);
});

test("shared card returns from map taps without click-through, but preserves map gestures",()=>{
 const html=require("node:fs").readFileSync("index.html","utf8");
 const start=html.indexOf(" let tap=null, suppressFrontClick=false;");
 const end=html.indexOf("\n}\nfunction resetPropertyCard",start);
 assert.ok(start>=0&&end>start);
 const canvas={};
 function el(){const handlers={};return {addEventListener:(k,fn)=>handlers[k]=fn,fire:(k,e={})=>handlers[k]?.({detail:1,button:0,clientX:0,clientY:0,pointerId:1,target:canvas,stopPropagation(){},preventDefault(){},...e})}}
 for(const embeddedMode of [true,false]){
  const stage=el(),front=el(),back=el(),panel=el(),target=el();target.contains=x=>x===canvas;
  const ctx={stage,front,back,panel,target,embeddedMode,embeddedFlipped:false,flipEmbedded(toBack){ctx.embeddedFlipped=toBack},resetPropertyCard(){ctx.embeddedFlipped=false}};
  require("node:vm").runInNewContext(html.slice(start,end),ctx);
  for(let i=0;i<5;i++){
   stage.fire("pointerdown");front.fire("click");assert.equal(ctx.embeddedFlipped,true);
   back.fire("pointerdown");back.fire("pointerup",{clientX:6});assert.equal(ctx.embeddedFlipped,false);
   front.fire("click");assert.equal(ctx.embeddedFlipped,false);
  }
  stage.fire("pointerdown");front.fire("click");
  back.fire("pointerdown");back.fire("pointermove",{clientX:30});back.fire("pointerup",{clientX:30});back.fire("click");assert.equal(ctx.embeddedFlipped,true);
  back.fire("pointerdown");back.fire("pointerdown",{pointerId:2});back.fire("pointerup",{pointerId:2});back.fire("pointerup");assert.equal(ctx.embeddedFlipped,true);
  back.fire("pointerdown");back.fire("pointercancel");back.fire("pointerup");assert.equal(ctx.embeddedFlipped,true);
  back.fire("click",{target:back});assert.equal(ctx.embeddedFlipped,false);
  front.fire("keydown",{key:"Enter"});assert.equal(ctx.embeddedFlipped,true);
  back.fire("click",{target:{},detail:0});assert.equal(ctx.embeddedFlipped,false);
 }
});
