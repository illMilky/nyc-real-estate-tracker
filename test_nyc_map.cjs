const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),zlib=require('node:zlib'),vm=require('node:vm');
test('bundled NYC street and label atlases correspond',()=>{
 const a=JSON.parse(fs.readFileSync('data/nyc-map-atlas.json','utf8'));
 const [rings,lines]=JSON.parse(zlib.gunzipSync(Buffer.from(a.atlas,'base64')));
 const labels=JSON.parse(zlib.gunzipSync(Buffer.from(a.streetNamesPacked,'base64')));
 assert.ok(rings.length>0);assert.ok(lines.length>1000);assert.equal(labels.length,lines.length);assert.ok(labels.some(Boolean));
});
test('map renderer exports interface and is free of bench coordinates and tile services',()=>{
 const s=fs.readFileSync('nyc-map.js','utf8');const ctx={};vm.runInNewContext(s,ctx);
 assert.equal(typeof ctx.NYCMap.create,'function');assert.doesNotMatch(s,/benches\.geojson|tile\.openstreetmap|navigator\.geolocation/);
 const html=fs.readFileSync('index.html','utf8');assert.match(html,/src="nyc-map\.js(?:\?[^"]*)?"/);assert.doesNotMatch(html,/leaflet\.js|L\.tileLayer/);assert.match(html,/AcrisImport\.transactions\(rows\.filter/);assert.match(html,/fetch\(PUBLIC_FEED,/);assert.doesNotMatch(html,/AcrisImport\.read\(localStorage\)/);
});

test('foreground GPS watch, pause, retry and stale callback protection',()=>{
 const gps=require('./gps.js'),events=[],cleared=[],callbacks=[];
 const g={watchPosition(ok,fail,options){callbacks.push({ok,fail,options});return callbacks.length-1;},clearWatch(id){cleared.push(id);}};
 const watcher=gps.create(g,s=>events.push(s));
 watcher.start();watcher.start();
 assert.equal(callbacks.length,1);
 assert.equal(events.at(-1).state,'locating');
 assert.equal(callbacks[0].options.enableHighAccuracy,true);
 callbacks[0].ok({coords:{latitude:40.72,longitude:-73.85,accuracy:12}});
 assert.deepEqual(events.at(-1),{state:'ready',position:{lat:40.72,lon:-73.85,accuracy:12}});
 watcher.stop();assert.deepEqual(cleared,[0]);
 callbacks[0].ok({coords:{latitude:40.74,longitude:-73.86}});
 assert.equal(events.at(-1).state,'paused');
 watcher.start();callbacks[1].fail({code:1});assert.equal(events.at(-1).state,'denied');
 watcher.restart();assert.deepEqual(cleared,[0,1]);assert.equal(events.at(-1).state,'locating');
});
test('GPS renderer keeps location independent of transaction points and supports recenter',()=>{
 const s=fs.readFileSync('nyc-map.js','utf8');
 const elements=[],frames=[];
 const canvas={clientWidth:400,clientHeight:500,style:{},setAttribute(){},getContext(){return new Proxy({},{get:(o,k)=>o[k]||(()=>{})});},getBoundingClientRect(){return {left:0,top:0};},setPointerCapture(){}};
 const container={replaceChildren(){},append(x){elements.push(x);}};
 const ctx={document:{createElement(tag){return tag==='canvas'?canvas:{style:{},setAttribute(){}};}},ResizeObserver:class{observe(){}},devicePixelRatio:1,requestAnimationFrame:f=>frames.push(f),fetch:()=>new Promise(()=>{})};
 vm.runInNewContext(s,ctx);
 const m=ctx.NYCMap.create(container);
 m.setPoints([{key:'deed',lat:40.71,lon:-73.85,count:1}],{fitView:true});
 assert.equal(m.setLocation({lat:40.73,lon:-73.86}),true);
 assert.equal(m.recenter(),true);
 while(frames.length)frames.shift()();
 assert.equal(elements[0].hidden,false);
 assert.equal(elements[0].style.transform,'translate(183px,233px)');
 canvas.onpointerdown({button:0,pointerId:1,clientX:100,clientY:100});
 canvas.onpointermove({pointerId:1,clientX:150,clientY:100});
 m.setLocation({lat:40.73,lon:-73.86});
 while(frames.length)frames.shift()();
 assert.notEqual(elements[0].style.transform,'translate(183px,233px)');
 assert.equal(m.setLocation({lat:42,lon:-73.86}),false);
 while(frames.length)frames.shift()();
 assert.equal(elements[0].hidden,true);
 assert.equal(m.recenter(),false);
});

test('Parking Hunters compass is a bottom-right map overlay, not a header button',()=>{
 const html=fs.readFileSync('index.html','utf8'),s=fs.readFileSync('nyc-map.js','utf8');
 assert.match(html,/<div class="full-map-stage"><div id="map"><\/div><button type="button" id="recenterMap"[^>]*>N<span aria-hidden="true">▲<\/span>/);
 assert.match(html,/#recenterMap\{position:absolute;bottom:max\(16px,env\(safe-area-inset-bottom\)\);right:12px/);
 assert.match(html,/\$\("recenterMap"\)\.onclick=.*map\.recenter\(\)/);
 assert.match(s,/compass\.style\.transform="rotate\("\+bearing\+"rad\)"/);
 const recenter=s.slice(s.indexOf('function recenter(){'),s.indexOf('function cancelFollow(){'));
 assert.doesNotMatch(recenter,/bearing\s*=|scale\s*=/);
});

test('Sitfish distance units and compass direction are independent of map rotation',()=>{
 const ctx={};vm.runInNewContext(fs.readFileSync('nyc-map.js','utf8'),ctx);
 const d=ctx.NYCMap.distanceInfo,origin={lat:40.72,lon:-73.85};
 assert.equal(d(origin,{lat:40.721,lon:-73.85}).text,'365 ft');
 assert.equal(d(origin,{lat:40.721,lon:-73.85}).direction,'N');
 assert.equal(d(origin,{lat:40.72,lon:-73.84}).direction,'E');
 assert.equal(d(origin,{lat:40.71,lon:-73.86}).direction,'SW');
 assert.equal(d(origin,{lat:40.71,lon:-73.86}).text,'0.9 mi');
 assert.equal(d(null,origin),null);
 assert.equal(d(origin,origin).direction,'');
});
test('selected property shows direct distance, dashed line, and optional details',()=>{
 const html=fs.readFileSync('index.html','utf8'),s=fs.readFileSync('nyc-map.js','utf8');
 assert.match(html,/id="propertyTarget" hidden/);
 assert.match(html,/onSelect:key=>\{selected=key;updateTarget\(\);\}/);
 assert.match(html,/distanceInfo\(gpsState\.position,point\)/);
 assert.match(html,/targetDetails"\)\.onclick=.*openPropertyCard\(items,selected\)/);
 assert.match(s,/ctx\.setLineDash\(\[2,6\]\)/);
 assert.match(s,/selected=best&&best\.key!==selected\?best\.key:null/);
});

test('opening full transaction map fits data, never follows GPS automatically',()=>{
 const html=fs.readFileSync('index.html','utf8');
 const fn=html.slice(html.indexOf('function openFullMap(s)'),html.indexOf('function renderPreview()'));
 const calls=[],dialog={open:false,showModal(){this.open=true;calls.push('show')}};
 const ctx={$:()=>dialog,initMap(){},map:{resetOpeningGrid(){calls.push('reset grid')},alignOpeningGrid({fitView}){calls.push(['align grid',fitView])},cancelFollow(){calls.push('cancelFollow')},resize(){calls.push('resize')},focus(lat,lon){calls.push(['focus',lat,lon])},recenter(){throw Error('unexpected GPS recenter')}},locations:{a:{lat:40.72,lon:-73.85}},renderMap(fit){calls.push(['fit',fit])},syncGPS(){calls.push('gps marker')}};
 vm.createContext(ctx);vm.runInContext(fn,ctx);
 ctx.openFullMap();
 assert.deepEqual(calls,['show','reset grid','cancelFollow','resize',['fit',true],['align grid',true],'gps marker']);
 calls.length=0;ctx.openFullMap({id:'a'});
 assert.deepEqual(calls,['cancelFollow','resize',['fit',true],['focus',40.72,-73.85],'gps marker']);
});
