// Only public transaction data can leave this Worker. No mutation route or credentials.
const cors={'Access-Control-Allow-Origin':'*','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Type':'application/json; charset=utf-8'};
export default {
  async fetch(request,env){
    const url=new URL(request.url);
    if(url.pathname!=='/transactions.json')return new Response('Not found',{status:404,headers:cors});
    if(request.method!=='GET')return new Response(JSON.stringify({error:'Read-only feed'}),{status:405,headers:{...cors,Allow:'GET'}});
    try{
      const data=await env.ACRIS_FEED.read();
      if(data?.version!==1||!Array.isArray(data.records))throw Error('Invalid feed');
      return Response.json({version:1,updated_at:data.updated_at,records:data.records},{headers:cors});
    }catch{return Response.json({error:'Transaction feed temporarily unavailable'},{status:503,headers:cors});}
  }
};
