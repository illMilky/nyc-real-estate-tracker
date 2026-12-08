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
 const html=fs.readFileSync('index.html','utf8');assert.match(html,/src="nyc-map\.js"/);assert.doesNotMatch(html,/leaflet\.js|L\.tileLayer/);assert.match(html,/AcrisImport\.parse/);
});
