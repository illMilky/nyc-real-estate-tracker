const test=require("node:test"),assert=require("node:assert/strict"),W=require("./weekly.js");
const sale=(id,day,extra={})=>({id,first_detected_et:day,first_detected:day,in_current_source:true,baseline:false,sale_date:"2026-10-20",address:"TEST "+id,...extra});
test("week resets at Monday midnight New York, not midnight UTC",()=>{assert.equal(W.week(new Date("2026-12-07T04:59:59Z")).start,"2026-11-30");assert.equal(W.week(new Date("2026-12-07T05:00:00Z")).start,"2026-12-07");assert.equal(W.week(new Date("2026-07-06T04:00:00Z")).start,"2026-07-06");});
test("weekly discovery feed excludes baseline, older, future, absent and correction records",()=>{const rows=[sale("old","2026-12-06"),sale("a","2026-12-07"),sale("b","2026-12-08"),sale("base","2026-12-07",{baseline:true}),sale("future","2026-12-09"),sale("absent","2026-12-07",{in_current_source:false}),sale("corrected","2026-12-08",{possible_correction_of:"x"})];assert.deepEqual(W.weeklyRows(rows,new Date("2026-12-08T18:00:00Z")).map(s=>s.id),["b","a"]);assert.equal(W.weeklyRows(rows,new Date("2026-12-14T05:00:00Z")).length,0);});
test("New York detection date takes precedence over UTC date",()=>{const s=sale("a","2026-12-06",{first_detected:"2026-12-07"});assert.equal(W.weeklyRows([s],new Date("2026-12-07T06:00:00Z")).length,0);});

test("display dates are zero-padded MM/DD/YYYY without timezone shifts",()=>{
 assert.equal(W.formatDate("2026-12-04"),"12/04/2026");
 assert.equal(W.formatDate("2026-01-02T00:00:00.000"),"01/02/2026");
 assert.equal(W.formatDate(null),"UNKNOWN");
 assert.equal(W.dayLabel("2026-12-04"),"FRIDAY, 12/04/2026");
});
