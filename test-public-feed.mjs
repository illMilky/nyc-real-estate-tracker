import test from 'node:test';
import assert from 'node:assert/strict';
import worker from './public-feed-worker.mjs';
const url='https://acris-public-feed.example/transactions.json';
test('only the read-only feed is reachable',async()=>{
 let calls=0;const env={ACRIS_FEED:{read:async()=>{calls++;return {version:1,updated_at:null,records:[],secret:'not public'};}}};
 const r=await worker.fetch(new Request(url),env);
 assert.equal(r.status,200);assert.equal(r.headers.get('access-control-allow-origin'),'*');
 assert.deepEqual(await r.json(),{version:1,updated_at:null,records:[]});
 for(const method of ['POST','PUT','DELETE'])assert.equal((await worker.fetch(new Request(url,{method}),env)).status,405);
 assert.equal((await worker.fetch(new Request('https://acris-public-feed.example/api/google/session'),env)).status,404);
 assert.equal(calls,1);
});
test('upstream failure does not reveal credentials or pretend success',async()=>{
 const r=await worker.fetch(new Request(url),{ACRIS_FEED:{read:async()=>{throw Error('secret');}}});
 assert.equal(r.status,503);assert.doesNotMatch(await r.text(),/secret/);
});
