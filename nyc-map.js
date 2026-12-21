/* Sitfish canvas basemap adapted for property markers. No bench locations or persistent GPS data. */
(function(root){"use strict";
let atlasPromise;
// Sitfish's local projected distance, with a north-relative cardinal direction.
function distanceInfo(from,to){
 if(!from||!to||![from.lat,from.lon,to.lat,to.lon].every(Number.isFinite))return null;
 const dx=(to.lon-from.lon)*100000*Math.cos(40.72*Math.PI/180),dy=(to.lat-from.lat)*100000;
 const meters=1.112*Math.hypot(dx,dy);
 const degrees=(Math.atan2(dx,dy)*180/Math.PI+360)%360;
 const direction=meters<1?"": ["N","NE","E","SE","S","SW","W","NW"][Math.round(degrees/45)%8];
 return {meters,direction,text:meters<304.8?Math.round(meters*3.28084)+" ft":(meters/1609.344).toFixed(1)+" mi"};
}
async function unpack(data){const bytes=Uint8Array.from(atob(data),c=>c.charCodeAt(0));return new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))).json();}
function loadShared(){
  if(!atlasPromise)atlasPromise=fetch("data/nyc-map-atlas.json").then(r=>{if(!r.ok)throw Error("Map atlas unavailable");return r.json()}).then(async a=>{const [[rings,lines],names]=await Promise.all([unpack(a.atlas),unpack(a.streetNamesPacked)]);return {rings,lines,names};}).catch(e=>{atlasPromise=null;throw e});
  return atlasPromise;
}
// Open on the dominant local street grid. No network, location tracking, or added controls.
function openingStreetGrid(projectPoint, apply) {
  let roads, anchor, settled = false;
  const halfPi = Math.PI / 2;
  const fold = (angle) => angle - Math.round(angle / halfPi) * halfPi;
  function solve(lines, [cx, cy], radius) {
    const radius2 = radius * radius, samples = [];
    let re = 0, im = 0, weight = 0, roadCount = 0;
    for (const [, line] of lines) {
      let used = false;
      let [ax, ay] = projectPoint(line[0], line[1]);
      for (let i = 2; i < line.length; i += 2) {
        const [bx, by] = projectPoint(line[i], line[i+1]);
        const dx = bx-ax, dy = by-ay, len2 = dx*dx+dy*dy;
        if (len2 >= 12*12) {
          const t = Math.max(0, Math.min(1, ((cx-ax)*dx+(cy-ay)*dy)/len2));
          const dist2 = (ax+t*dx-cx)**2+(ay+t*dy-cy)**2;
          if (dist2 < radius2) {
            const angle = Math.atan2(dy,dx);
            const w = Math.min(90, Math.sqrt(len2)) * (1-dist2/radius2)**2;
            re += w*Math.cos(4*angle); im += w*Math.sin(4*angle); weight += w;
            samples.push([angle, w]); used = true;
          }
        }
        ax=bx; ay=by;
      }
      if (used) roadCount++;
    }
    if (roadCount < 6 || weight < 160 || Math.hypot(re,im) < .62*weight) return null;
    const base = fold(Math.atan2(im,re)/4);
    let along = 0, across = 0;
    for (const [angle,w] of samples) {
      const axis = Math.round((angle-base)/halfPi);
      if (Math.abs(angle-base-axis*halfPi) > Math.PI/12) continue;
      if (axis%2===0) along+=w; else across+=w;
    }
    // Don't infer a grid from one avenue, a ramp, or a group of parallel lines.
    return Math.min(along,across) >= .13*weight ? -base : null;
  }
  function finish() {
    if (settled || !roads || !anchor) return;
    const bearing = solve(roads,anchor,180) ?? solve(roads,anchor,280) ?? solve(roads,anchor,360);
    settled=true; roads=anchor=undefined;
    if (bearing) apply(bearing);
  }
  return {
    load(lines) { if (!settled) { roads=lines; finish(); } },
    select(point) { if (!settled && !anchor) { anchor=[...point]; finish(); } },
    lock() { settled=true; roads=anchor=undefined; },
  };
}

function create(container,{interactive=true,onSelect=()=>{},onError=()=>{}}={}){
const map=document.createElement("canvas");map.style.cssText="display:block;width:100%;height:100%;touch-action:"+(interactive?"none":"auto");map.setAttribute("aria-label",interactive?"Transaction map. Drag to pan, pinch to zoom or rotate. Property details are also available from the feed.":"Transaction map preview");if(interactive)map.tabIndex=0;else map.setAttribute("aria-hidden","true");container.replaceChildren(map);
const ping=document.createElement(interactive?"button":"span");
ping.className="gps-ping";ping.hidden=true;
if(interactive){ping.type="button";ping.setAttribute("aria-label","Recenter on your location");ping.onclick=()=>recenter();}else ping.setAttribute("aria-hidden","true");
container.append(ping);
const ctx=map.getContext("2d");
const aspect = Math.cos(40.72 * Math.PI / 180);
const gridPoint = (x, y) => [x * aspect, -y];
const project = ([lon, lat]) => gridPoint((lon + 74.26) * 100000, (lat - 40.49) * 100000);

const [west, south] = project([-74.263,40.492]), [east,north] = project([-73.695,40.921]);
const middle = (a,b) => (a+b)/2;
const clamp = (n,min,max) => Math.max(min, Math.min(max,n));

let center=project([-73.855,40.725]),scale=0,w=0,h=0,minScale=.01,bearing=0,land=[],streets=[],labelStreets=[],pending=false,selected=null,points=[];
let current=null,follow=false,roadLines=null,gridRefit=false;
const newGrid=()=>openingStreetGrid(gridPoint,value=>{bearing=value;if(gridRefit)fit();else{constrain();refresh();}});
let openGrid=newGrid();
function resetOpeningGrid(){openGrid.lock();openGrid=newGrid();bearing=0;if(roadLines)openGrid.load(roadLines);}
function alignOpeningGrid({fitView=false}={}){gridRefit=fitView;openGrid.select(center);}
const MAP_ROTATION=true,STREET_LABELS=true;
const rotate = ([x,y], angle) => [x*Math.cos(angle)-y*Math.sin(angle), x*Math.sin(angle)+y*Math.cos(angle)];
const screen = ([x,y]) => {
  const [a,b] = rotate([x-center[0],y-center[1]],bearing);
  return [a*scale+w/2,b*scale+h/2];
};
const world = ([x,y]) => {
  const [a,b] = rotate([(x-w/2)/scale,(y-h/2)/scale],-bearing);
  return [a+center[0],b+center[1]];
};

function constrain() {
  const c = Math.abs(Math.cos(bearing)), s = Math.abs(Math.sin(bearing));
  for (const [i,lo,hi,size] of [[0,west,east,w*c+h*s],[1,north,south,w*s+h*c]]) {
    const half = size / (2*scale);
    center[i] = hi-lo <= 2*half ? middle(lo,hi) : clamp(center[i],lo+half,hi-half);
  }
}

function refresh(){if(!pending){pending=true;requestAnimationFrame(paint)}}
function resize(){
 const oldMin=minScale;w=map.clientWidth;h=map.clientHeight;if(!w||!h)return;
 const dpr=Math.min(devicePixelRatio||1,3);map.width=Math.round(w*dpr);map.height=Math.round(h*dpr);
 minScale=.95*Math.min(w/(east-west),h/(south-north));
 scale=!scale||scale===oldMin?Math.max(minScale,.12):Math.max(minScale,scale);
 constrain();refresh();
}
function paths(rings) {
  const path = new Path2D();
  let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;
  for (const ring of rings) {
    for (let i=0;i<ring.length;i+=2) {
      const [x,y]=gridPoint(ring[i],ring[i+1]);
      if (!i) path.moveTo(x,y); else path.lineTo(x,y);
      xmin=Math.min(xmin,x);xmax=Math.max(xmax,x);ymin=Math.min(ymin,y);ymax=Math.max(ymax,y);
    }
  }
  return {path,xmin,xmax,ymin,ymax};
}

async function loadAtlas() {
  const {rings,lines,names}=await loadShared();
  roadLines=lines;openGrid.load(lines);
  land = rings.map(paths);
  streets = lines.map(([major,line]) => ({...paths([line]),major}));
  refresh();
  if (STREET_LABELS && names) {
    try {
      if (names.length !== lines.length) throw new Error('Street label atlas mismatch');
      labelStreets = lines.flatMap(([major,line],i) => {
        if (!names[i]) return [];
        const points=[];
        for(let j=0;j<line.length;j+=2) points.push(gridPoint(line[j],line[j+1]));
        let best=0, anchor, angle;
        for(let j=1;j<points.length;j++){
          const [x,y]=points[j-1], [a,b]=points[j];
          const length=Math.hypot(a-x,b-y);
          if(length>best){best=length;anchor=[(x+a)/2,(y+b)/2];angle=Math.atan2(b-y,a-x);}
        }
        if(!anchor) return [];
        const name=names[i].toUpperCase().replace(/\b(STREET|AVENUE|BOULEVARD|DRIVE|ROAD|PLACE|LANE|COURT|PARKWAY|TERRACE|HIGHWAY)\b/g, m=>({STREET:'ST',AVENUE:'AVE',BOULEVARD:'BLVD',DRIVE:'DR',ROAD:'RD',PLACE:'PL',LANE:'LN',COURT:'CT',PARKWAY:'PKWY',TERRACE:'TER',HIGHWAY:'HWY'}[m]));
        return [{major,name,anchor,angle,length:best, ...streets[i]}];
      }).sort((a,b)=>b.major-a.major||b.length-a.length);
      refresh();
    } catch(error) { console.warn('Street labels unavailable',error); }
  }
}

// Screen-space labels stay readable and do not overlap one another.
function drawStreetLabels(visible) {
  if (!STREET_LABELS || scale < .12) return;
  const occupied=[], recent=new Map();
  ctx.save();
  ctx.textAlign='center';ctx.textBaseline='middle';
  ctx.lineJoin='round';ctx.strokeStyle='#f2f0e7';ctx.lineWidth=4;
  for (const road of labelStreets) {
    if (!visible(road) || (!road.major && scale<.30)) continue;
    const [x,y]=screen(road.anchor);
    if(x<12||x>w-12||y<12||y>h-12) continue;
    const previous=recent.get(road.name)||[];
    if(previous.some(p=>Math.hypot(x-p[0],y-p[1])<180)) continue;
    ctx.font='500 '+(road.major?'13px':'12px')+' "Helvetica Medium", "Helvetica Neue", Helvetica, Arial, sans-serif';
    const width=ctx.measureText(road.name).width;
    if(road.length*scale<Math.min(width*.65,52)) continue;
    let a=Math.atan2(Math.sin(road.angle+bearing),Math.cos(road.angle+bearing));
    if(a>Math.PI/2)a-=Math.PI;else if(a< -Math.PI/2)a+=Math.PI;
    const c=Math.abs(Math.cos(a)),s=Math.abs(Math.sin(a));
    const rx=(width/2+4)*c+9*s,ry=(width/2+4)*s+9*c;
    const box=[x-rx,y-ry,x+rx,y+ry];
    if(box[0]<2||box[1]<2||box[2]>w-2||box[3]>h-2) continue;
    if(occupied.some(q=>q[0]<box[2]&&q[2]>box[0]&&q[1]<box[3]&&q[3]>box[1])) continue;
    occupied.push(box);previous.push([x,y]);recent.set(road.name,previous);
    ctx.save();ctx.translate(x,y);ctx.rotate(a);ctx.strokeText(road.name,0,0);
    ctx.fillStyle=road.major?'#41443c':'#56594f';ctx.fillText(road.name,0,0);ctx.restore();
  }
  ctx.restore();
}

function paint() {
  pending=false;
  if (!w || !h) return;
  const dx=map.width/w,dy=map.height/h;
  ctx.setTransform(dx,0,0,dy,0,0);
  ctx.fillStyle='#ccdedf';ctx.fillRect(0,0,w,h);
  const corners=[[0,0],[w,0],[w,h],[0,h]].map(world);
  const left=Math.min(...corners.map(p=>p[0])),right=Math.max(...corners.map(p=>p[0]));
  const top=Math.min(...corners.map(p=>p[1])),bottom=Math.max(...corners.map(p=>p[1]));
  const visible = s => s.xmax>=left && s.xmin<=right && s.ymax>=top && s.ymin<=bottom;
  ctx.save();ctx.translate(w/2,h/2);ctx.rotate(bearing);ctx.scale(scale,scale);ctx.translate(-center[0],-center[1]);
  ctx.fillStyle='#f2f0e7';
  for (const shape of land) if (visible(shape)) ctx.fill(shape.path,'evenodd');
  for (const major of [0,1]) {
    if (!major && scale < .047) continue;
    ctx.strokeStyle=major?'#b8b4a8':(scale>.25?'#c6c5b9':'#d3d1c6');
    ctx.lineWidth=(major?1.35:.8)/scale;
    for (const street of streets) if (street.major===major && visible(street)) ctx.stroke(street.path);
  }
  ctx.restore();
  drawStreetLabels(visible);
  if(interactive){const compass=container.parentElement?.querySelector("#recenterMap");if(compass)compass.style.transform="rotate("+bearing+"rad)";}
  const target=interactive&&current&&points.find(p=>p.key===selected);
  if(target){
    const [x,y]=screen(current),[tx,ty]=screen(target.world);
    ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(tx,ty);ctx.setLineDash([2,6]);
    ctx.strokeStyle="#4a7198";ctx.lineWidth=1.5;ctx.stroke();ctx.setLineDash([]);
  }
  for (const p of points) {
    const [x,y]=screen(p.world);
    if(x<-20||y<-20||x>w+20||y>h+20)continue;
    const radius=interactive?(p.count>1?13:7):3;
    ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);ctx.fillStyle=p.key===selected?'#fff':'#a8edb5';ctx.fill();
    ctx.lineWidth=interactive?2:1;ctx.strokeStyle=p.key===selected?'#1f9950':'#163e23';ctx.stroke();
    if(interactive&&p.count>1){ctx.fillStyle='#102117';ctx.font='bold 12px Helvetica, sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(String(p.count),x,y);}
  }
  if(current){
    const [x,y]=screen(current);
    ping.hidden=x<0||x>w||y<0||y>h;
    ping.style.transform="translate("+(x-17)+"px,"+(y-17)+"px)";
  }else ping.hidden=true;
}

function zoom(factor,anchor) {
  const before=world(anchor);
  scale=clamp(scale*factor,minScale,4);
  const after=world(anchor);
  center[0]+=before[0]-after[0];center[1]+=before[1]-after[1];
}
const fingers=new Map();
let moved=false, origin;
function gesture() {
  const [a,b]=fingers.values();
  if (!b) return {at:a,gap:0};
  return {at:[middle(a[0],b[0]),middle(a[1],b[1])],gap:Math.hypot(a[0]-b[0],a[1]-b[1]),angle:Math.atan2(b[1]-a[1],b[0]-a[0])};
}
const point = e => {const r=map.getBoundingClientRect();return [e.clientX-r.left,e.clientY-r.top];};
if(interactive){
map.onpointerdown=e=>{
  if(e.button!==0)return;
  openGrid.lock();
  if(!fingers.size){moved=false;origin=point(e)}else moved=true;
  fingers.set(e.pointerId,point(e));map.setPointerCapture(e.pointerId);
};
map.onpointermove=e=>{
  if(!fingers.has(e.pointerId))return;
  const old=gesture();fingers.set(e.pointerId,point(e));const next=gesture();
  const p=point(e);moved ||= Math.hypot(p[0]-origin[0],p[1]-origin[1])>3;
  if(!moved)return;
  follow=false;
  const before=world(old.at);
  if(old.gap>2 && next.gap>2){
    scale=clamp(scale*next.gap/old.gap,minScale,4);
    if(MAP_ROTATION){
      const delta=next.angle-old.angle;
      bearing=Math.atan2(Math.sin(bearing+delta),Math.cos(bearing+delta));
    }
  }
  const after=world(next.at);
  center[0]+=before[0]-after[0];center[1]+=before[1]-after[1];
  constrain();refresh();
};
map.onpointerup=e=>{
  if(!fingers.delete(e.pointerId))return;
  if(!moved && !fingers.size){
    let best=null,radius=19;const q=point(e);
    points.forEach(p=>{const [x,y]=screen(p.world),d=Math.hypot(x-q[0],y-q[1]);if(d<radius){radius=d;best=p}});
    selected=best&&best.key!==selected?best.key:null;refresh();onSelect(selected);
  }
};
map.onpointercancel=e=>{moved=true;fingers.delete(e.pointerId)};
map.onlostpointercapture=e=>{if(fingers.delete(e.pointerId))moved=true;};
map.onwheel=e=>{e.preventDefault();openGrid.lock();follow=false;zoom(Math.exp(-clamp(e.deltaY,-300,300)*.003),point(e));constrain();refresh()};
map.onkeydown=e=>{
  const k=e.key;
  if(k==='Escape'){selected=null;refresh();onSelect(null);return}
  if(k==='+'||k==='='||k==='-'){zoom(k==='-'?.7:1.4,[w/2,h/2]);}
  else if(k.startsWith('Arrow')){
    const d=rotate([k==='ArrowLeft'?-w/4:k==='ArrowRight'?w/4:0,k==='ArrowUp'?-h/4:k==='ArrowDown'?h/4:0],-bearing);
    center[0]+=d[0]/scale;center[1]+=d[1]/scale;
  } else return;
  openGrid.lock();follow=false;e.preventDefault();constrain();refresh();
};
}

function fit(){
 follow=false;
 if(!w||!h)return;
 const locations=points.length?points.map(p=>p.world):[project([-73.885,40.704]),project([-73.828,40.747])];
 const xs=locations.map(p=>p[0]),ys=locations.map(p=>p[1]),a=Math.min(...xs),b=Math.max(...xs),c=Math.min(...ys),d=Math.max(...ys);
 center=[middle(a,b),middle(c,d)];
 const padding=interactive?70:26;
 const rotated=locations.map(([x,y])=>rotate([x-center[0],y-center[1]],bearing));
 const dx=2*Math.max(...rotated.map(p=>Math.abs(p[0]))),dy=2*Math.max(...rotated.map(p=>Math.abs(p[1])));
 scale=clamp(Math.min(Math.max(1,w-padding)/Math.max(1,dx),Math.max(1,h-padding)/Math.max(1,dy)),minScale,interactive?.95:.45);
 constrain();refresh();
}
function setPoints(items,{fitView=false,selectedKey=null}={}){
 points=items.filter(p=>Number.isFinite(p.lat)&&Number.isFinite(p.lon)).map(p=>({...p,world:project([p.lon,p.lat])}));
 selected=selectedKey;if(fitView)fit();else refresh();
}
function focus(lat,lon){follow=false;center=project([lon,lat]);scale=Math.max(minScale,1.2);constrain();refresh()}
function setLocation(position){
 const p=position&&Number.isFinite(position.lat)&&Number.isFinite(position.lon)?project([position.lon,position.lat]):null;
 const valid=!!p&&p[0]>=west&&p[0]<=east&&p[1]>=north&&p[1]<=south;
 const firstFix=!current;
 current=valid?p:null;
 if(current&&follow){if(firstFix){scale=Math.max(scale,minScale,.42);}center=[...current];constrain();}
 refresh();return valid;
}
function recenter(){
 if(!interactive)return false;
 openGrid.lock();
 follow=true;
 if(!current)return false;
 center=[...current];constrain();refresh();return true;
}
function cancelFollow(){follow=false;}

const observer=new ResizeObserver(resize);observer.observe(container);resize();loadAtlas().catch(onError);
return {setPoints,fit,resize,focus,setLocation,recenter,cancelFollow,resetOpeningGrid,alignOpeningGrid};
}
root.NYCMap={create,distanceInfo};
})(globalThis);
