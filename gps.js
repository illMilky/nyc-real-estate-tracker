/* Foreground-only device location. No network requests or persistent storage. */
(function(root){"use strict";
function create(geo,onChange){
 let watch=null,active=false,generation=0;
 function start(){
   if(active)return;
   active=true;
   const token=++generation;
   const emit=(state,position=null)=>{if(active&&token===generation)onChange({state,position});};
   if(!geo||typeof geo.watchPosition!=="function"){emit("unavailable");return;}
   emit("locating");
   try{
     watch=geo.watchPosition(({coords})=>{
       const lat=coords.latitude,lon=coords.longitude;
       if(!Number.isFinite(lat)||!Number.isFinite(lon)){emit("unavailable");return;}
       emit("ready",{lat,lon,accuracy:coords.accuracy});
     },error=>emit(error.code===1?"denied":"unavailable"),{enableHighAccuracy:true,maximumAge:2000,timeout:25000});
   }catch(e){emit("unavailable");}
 }
 function stop(){
   if(!active)return;
   active=false;++generation;
   if(watch!==null){geo.clearWatch(watch);watch=null;}
   onChange({state:"paused",position:null});
 }
 function restart(){stop();start();}
 return {start,stop,restart};
}
const api={create};
if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.NYCGPS=api;
})(globalThis);
