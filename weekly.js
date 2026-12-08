/* Current-week feed policy. All date boundaries use New York civil time. */
(function(root){
"use strict";
const formatter=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",year:"numeric",month:"2-digit",day:"2-digit"});
function nyDate(now=new Date()){
  const p=Object.fromEntries(formatter.formatToParts(now).map(x=>[x.type,x.value]));
  return p.year+"-"+p.month+"-"+p.day;
}
function addDays(day,n){const d=new Date(day+"T00:00:00Z");d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10);}
function week(now=new Date()){
  const today=nyDate(now),weekday=new Date(today+"T00:00:00Z").getUTCDay(),start=addDays(today,-((weekday+6)%7));
  return {start,end:addDays(start,6),today};
}
function detected(s){return s.first_detected_et||s.first_detected||"";}
function weeklyRows(transactions,now=new Date()){
  const w=week(now);
  return transactions.filter(s=>s.in_current_source===true&&s.baseline===false&&!s.possible_correction_of&&detected(s)>=w.start&&detected(s)<=w.today).sort((a,b)=>detected(b).localeCompare(detected(a))||b.sale_date.localeCompare(a.sale_date)||a.address.localeCompare(b.address));
}
function formatDate(value){
  const m=String(value||"").match(/^(\d{4})-(\d{2})-(\d{2})(?:$|T| )/);
  return m?m[2]+"/"+m[3]+"/"+m[1]:"UNKNOWN";
}
function dayLabel(day){const date=formatDate(day);if(date==="UNKNOWN")return date;return new Intl.DateTimeFormat("en-US",{timeZone:"UTC",weekday:"long"}).format(new Date(day+"T00:00:00Z")).toUpperCase()+", "+date;}
const api={nyDate,week,detected,weeklyRows,dayLabel,formatDate};
if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.WeeklySales=api;
})(typeof globalThis!=="undefined"?globalThis:this);
