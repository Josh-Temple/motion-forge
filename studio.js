"use strict";

const el = id => document.getElementById(id);
const library = [...studies, {id:"sequence", name:"拾う → 運ぶ → 止まる"}];
const config = new URLSearchParams(location.hash.slice(1));
const clamp = (x, min, max) => Math.max(min, Math.min(max, x));
const precision = n => Number(n.toFixed(3)).toString();
const defaults = n => ({first:0, last:n-1, speed:1, mirror:false, reverse:false});
const pose = el("pose"), chart = el("chart");
const colors = ["#182738", "#008377", "#485a78"];
const views = [0,90,45,"top"];
let clip, id, edits, points, graph, camera, frame, yaw = 45, topView = false;
let player = null, loader = null, undo = [], redo = [];
let local = null;

function scaled(canvas) {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const ratio = Math.min(3, window.devicePixelRatio || 1);
  const width = Math.round(w*ratio), height = Math.round(h*ratio);
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0,0,w,h);
  return {ctx,w,h};
}

// A single scale and centre for the full clip at a given angle. Tracking subtracts
// root travel on XZ only, so height changes remain visible.
function fitCamera() {
  const rad = yaw * Math.PI/180, c = Math.cos(rad), s = Math.sin(rad);
  const follow = el("follow").checked;
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const row of points) {
    const cx = follow ? row[0] : 0, cz = follow ? row[2] : 0;
    for (let j = 0; j < row.length; j += 3) {
      const x = row[j]-cx, z = row[j+2]-cz;
      const u = topView ? z : x*c+z*s, v = topView ? -x : -row[j+1];
      x0 = Math.min(x0,u); x1 = Math.max(x1,u);
      y0 = Math.min(y0,v); y1 = Math.max(y1,v);
    }
  }
  camera = {x:(x0+x1)/2, y:(y0+y1)/2, width:x1-x0, height:y1-y0, c, s, follow};
}

function drawPose() {
  const {ctx,w,h} = scaled(pose);
  const row = points[frame];
  const {x,y,width,height,c,s,follow} = camera;
  const scale = .88*Math.min(w/Math.max(width,1e-8), h/Math.max(height,1e-8));
  const radius = clamp(h/107,2.5,4.5);
  const dots = clip.joints.map((j,i) => {
    const a = row[3*i] - (follow ? row[0] : 0);
    const b = row[3*i+1];
    const d = row[3*i+2] - (follow ? row[2] : 0);
    return {
      x:w/2 + scale*((topView ? d : a*c+d*s)-x),
      y:h/2 + scale*((topView ? -a : -b)-y),
      z:topView ? b : d*c-a*s,
      color:colors[j.name.startsWith("Left") ? 1 : j.name.startsWith("Right") ? 2 : 0],
      parent:j.parent
    };
  });
  ctx.lineWidth = radius*1.12;
  ctx.lineCap = "round";
  for (const p of [...dots].sort((a,b) => a.z-b.z)) {
    const parent = dots[p.parent];
    if (parent) {
      ctx.strokeStyle = p.color;
      ctx.beginPath(); ctx.moveTo(parent.x,parent.y); ctx.lineTo(p.x,p.y); ctx.stroke();
    }
    ctx.fillStyle = p.color;
    ctx.beginPath(); ctx.arc(p.x,p.y,radius,0,2*Math.PI); ctx.fill();
  }
}

function measure() {
  const j = 3 * Number(el("joint").value);
  const height = el("metric").value === "height";
  const values = points.map((row, i) => {
    if (height) return row[j+1];
    if (points.length === 1) return 0;
    const a = points[Math.max(0,i-1)], b = points[Math.min(i+1,points.length-1)];
    const intervals = (i > 0 && i < points.length-1) ? 2 : 1;
    return Math.hypot(b[j]-a[j],b[j+2]-a[j+2])*edits.speed/(clip.dt*intervals);
  });
  const unit = (id ? "m" : "素材単位") + (height ? "" : "/s");
  const lo = Math.min(0,...values), hi = Math.max(0,...values);
  graph = {values, unit, lo, hi};
  el("measure").textContent = (height ? "Y 座標。床は推定していません。" :
    "XZ 平面の速度を全区間の前後のコマから差分で概算。速さの設定を反映します。") +
    "　縦軸 " + precision(lo) + " 〜 " + precision(hi) + " " + unit;
}

function drawChart() {
  const {ctx,w,h} = scaled(chart);
  const {values,unit,lo,hi} = graph;
  const x = n => 5 + (w-10)*n/Math.max(1,values.length-1);
  const y = n => h-7 - (values[n]-lo)*(h-14)/Math.max(1e-9,hi-lo);
  ctx.fillStyle = "#f2f5f4"; ctx.fillRect(0,0,w,h);
  ctx.fillStyle = "#d9f2e9";
  ctx.fillRect(x(edits.first),0,Math.max(1,x(edits.last)-x(edits.first)),h);
  ctx.strokeStyle = "#007568"; ctx.lineWidth = 2; ctx.beginPath();
  for (let n = 0; n < values.length; n++) ctx.lineTo(x(n),y(n));
  ctx.stroke();
  ctx.strokeStyle = "#152e2d"; ctx.lineWidth = 1; ctx.beginPath();
  ctx.moveTo(x(frame),0); ctx.lineTo(x(frame),h); ctx.stroke();
  ctx.fillStyle = "#152e2d"; ctx.beginPath();
  ctx.arc(x(frame),y(frame),4,0,2*Math.PI); ctx.fill();
  el("value").textContent = (frame+1)+" コマ　"+precision(values[frame])+" "+unit;
}

function display(n) {
  frame = clamp(n,0,clip.rows.length-1);
  el("seek").value = frame+1;
  el("position").textContent = (frame+1)+" / "+clip.rows.length;
  el("seek").setAttribute("aria-valuetext", (frame+1)+" コマ目");
  if (id) updateLink();
  el("in").disabled = frame > edits.last || frame === edits.first;
  el("out").disabled = frame < edits.first || frame === edits.last;
  drawPose(); drawChart();
}

function angle(value) {
  topView = value === "top";
  if (!topView) yaw = value;
  el("yaw").value = yaw;
  el("yaw").disabled = topView;
  el("degrees").textContent = topView ? "真上" : yaw+"°";
  [...el("views").children].forEach((b,i) => b.setAttribute("aria-pressed", String(views[i]===value)));
  fitCamera(); drawPose();
  if (id) updateLink();
}

function pause() {
  if (player === null) return;
  cancelAnimationFrame(player); player = null;
  el("play").setAttribute("aria-label","再生");
  el("play").querySelector("path").setAttribute("d","M7 4v16l12-8z");
}
function play() {
  if (player !== null) { pause(); return; }
  const {first,last,reverse,speed} = edits;
  const start = reverse ? last : first, end = reverse ? first : last;
  if (frame === end || frame < first || frame > last) display(start);
  if (start === end) return;
  const direction = reverse ? -1 : 1;
  const begin = performance.now(), offset = (frame-start)*direction;
  el("play").setAttribute("aria-label","一時停止");
  el("play").querySelector("path").setAttribute("d","M6 5h4v14H6zM14 5h4v14h-4z");
  function advance(now) {
    const n = Math.floor(Math.max(0,now-begin)*speed/(1000*clip.dt)) + offset;
    if (!el("repeat").checked && n >= last-first) { display(end); pause(); return; }
    const k = start+direction*(n%(last-first+1));
    if (frame !== k) display(k);
    player = requestAnimationFrame(advance);
  }
  player = requestAnimationFrame(advance);
}
function seek(n) {
  pause(); display(n);
}
function refresh(next, rebuild = false) {
  pause();
  const {first,last,speed,mirror,reverse} = next;
  const n = clip.rows.length;
  if (rebuild || mirror !== edits.mirror) {
    points = clip.rows.map(row => BVH.fk(clip.joints, mirror ? BVH.reflect(clip,row) : row));
    fitCamera();
  }
  edits = next;
  el("first").value = first+1; el("last").value = last+1;
  el("first").max = last+1; el("last").min = first+1;
  el("speed").value = speed*100;
  el("factor").textContent = speed.toFixed(2)+"×";
  el("mirror").checked = mirror; el("reverse").checked = reverse;
  el("selection").style.left = 100*first/Math.max(1,n-1)+"%";
  el("selection").style.width = 100*(last-first)/Math.max(1,n-1)+"%";
  el("summary").textContent = (last-first+1)+" コマ　"+precision(speed/clip.dt)+" fps　"+
    ((last-first)*clip.dt/speed).toFixed(3)+" 秒";
  el("undo").disabled = !undo.length; el("redo").disabled = !redo.length;
  el("reset").disabled = first === 0 && last === n-1 && speed === 1 && !mirror && !reverse;
  measure();
  display(clamp(frame, first,last));
}
function edit(changes) {
  const next = {...edits,...changes};
  if (Object.keys(changes).some(key => edits[key] !== next[key])) {
    undo.push(edits);
    if (undo.length > 80) undo.shift();
    redo = [];
  }
  refresh(next);
}
function restore(from,to) {
  if (from.length) { to.push(edits); refresh(from.pop()); }
}
function error(message, retry = false) {
  el("error").hidden = false;
  el("error").querySelector("span").textContent = message;
  el("retry").hidden = !retry;
  el("status").hidden = true;
}

const labels = {Hips:"腰",Spine:"背骨",Chest:"胸",Neck:"首",Head:"頭",
  UpLeg:"股関節",Leg:"膝",Foot:"足首",ToeBase:"足先",Heel:"かかと",
  Arm:"肩",ForeArm:"肘",Hand:"手首"};
function jointLabel(name) {
  const side = name.startsWith("Left") ? "左" : name.startsWith("Right") ? "右" : "";
  const key = name.replace(/^(Left|Right)/,"");
  return Object.hasOwn(labels,key) ? side+labels[key] : name;
}

async function load(item, file = null, initial = false) {
  pause();
  loader?.abort();
  const request = loader = new AbortController();
  el("workspace").inert = true;
  el("status").hidden = false;
  el("error").hidden = true;
  try {
    let text;
    if (file) {
      if (file.size > BVH.maxBytes) throw new Error("4 MiB 以下の BVH を選んでください。");
      text = await file.text();
    } else if (window.libraryBVH) {
      text = window.libraryBVH[item.id];
    } else {
      try {
        const path = document.body.dataset.assets + item.id + ".bvh";
        const response = await fetch(path, {signal:request.signal});
        if (!response.ok) throw new Error();
        text = await response.text();
      } catch {
        if (request.signal.aborted) return;
        el("retry").onclick = () => load(item,null,initial);
        error(location.protocol === "file:" ?
          "ファイルから開いた場合は「BVHを開く」で assets 内の BVH を選んでください。" :
          "素材を読み込めません。接続を確認して再試行してください。",location.protocol !== "file:");
        return;
      }
    }
    if (request.signal.aborted) return;
    const decoded = BVH.decode(text);
    clip = decoded;
    id = item?.id || "";
    if (file) local = file;
    const menu = el("motion");
    if (local) menu.options[library.length] = new Option(local.name,"");
    menu.value = id;
    const n = clip.rows.length;
    undo = []; redo = [];
    frame = initial && /^\d+$/.test(config.get("frame")) ?
      clamp(Number(config.get("frame"))-1,0,n-1) : 0;
    const joint = el("joint");
    joint.replaceChildren();
    for (const [i,j] of clip.joints.entries()) {
      joint.add(new Option(id ? jointLabel(j.name) : j.name, i));
    }
    joint.value = Math.max(0,clip.joints.findIndex(j => j.name === "LeftToeBase"));
    el("mirror").disabled = !clip.reflection;
    el("unsupported").hidden = !!clip.reflection;
    el("seek").max = el("last").max = n;
    el("source").textContent = (id ? "自作素材" : file.name) + "　" +
      clip.joints.length+" 点（末端込み） / "+precision(1/clip.dt)+" fps";
    el("compare").hidden = !id;
    if (!id) {
      const back = document.querySelector('.top a[href*="index.html"]');
      back.href = back.getAttribute("href").split("#")[0];
      el("compare").removeAttribute("href");
    }
    el("workspace").hidden = false;
    el("status").hidden = true;
    refresh(defaults(n), true);
    const startView = initial ? ["front","side","oblique"].indexOf(config.get("view")) : -1;
    angle(startView < 0 ? (topView ? "top" : yaw) : views[startView]);
  } catch (e) {
    if (!request.signal.aborted) error(e.message);
  } finally {
    if (!request.signal.aborted) {
      el("workspace").inert = false;
      el("motion").value = id ?? item?.id ?? library[0].id;
    }
  }
}

function updateLink() {
  const link = el("compare");
  const back = document.querySelector('.top a[href*="index.html"]');
  const base = back.getAttribute("href").split("#")[0];
  const view = topView ? "oblique" : yaw === 90 ? "side" : yaw === 0 ? "front" : "oblique";
  const ref = studies.find(x => x.id === id);
  back.href = link.href = base + (ref ? "#motion="+id+"&view="+view+"&track=b&frame="+
    Math.min(Math.round(ref.seconds*30),1+Math.round(frame*clip.dt*30)) : "#sequence");
}
function save() {
  try {
    const content = BVH.encode(clip, edits);
    const url = URL.createObjectURL(new Blob([content],{type:"text/plain;charset=utf-8"}));
    const a = document.createElement("a");
    a.download = (id || "local")+"-"+(edits.first+1)+"-"+(edits.last+1)+"-edit.bvh";
    a.href = url;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (e) { error(e.message); }
}

function drag(canvas, start, move) {
  let pointer;
  canvas.onpointerdown = e => {
    if (e.button !== 0 || !e.isPrimary) return;
    pointer = e.pointerId;
    canvas.setPointerCapture(pointer);
    start(e);
  };
  canvas.onpointermove = e => { if (e.pointerId === pointer) move(e); };
  canvas.onlostpointercapture = () => { pointer = null; };
}

let origin;
drag(pose,e => { origin = {x:e.clientX,yaw:topView ? 90 : yaw}; },e => {
  const change = Math.round((e.clientX-origin.x)*360/pose.clientWidth);
  angle(((origin.yaw+change+540)%360+360)%360-180);
});
function pick(e) {
  const rect = chart.getBoundingClientRect();
  seek(Math.round((e.clientX-rect.left-5)/(rect.width-10)*(points.length-1)));
}
drag(chart,pick,pick);

for (const [i,b] of [...el("views").children].entries()) b.onclick = () => angle(views[i]);
el("yaw").oninput = e => angle(Number(e.target.value));
el("follow").onchange = () => { fitCamera(); drawPose(); };
el("joint").onchange = el("metric").onchange = () => { measure(); drawChart(); };
el("seek").oninput = e => seek(Number(e.target.value)-1);
el("play").onclick = play;
el("back").onclick = () => seek(frame-1);
el("forward").onclick = () => seek(frame+1);
el("in").onclick = () => edit({first:frame});
el("out").onclick = () => edit({last:frame});
for (const key of ["first","last"]) {
  el(key).onchange = e => {
    const input = e.target;
    edit({[key]:input.validity.valid && input.value ? input.valueAsNumber-1 : edits[key]});
  };
}
el("speed").oninput = e => {
  const factor = Number(e.target.value)/100;
  el("factor").textContent = factor.toFixed(2)+"×";
  pause();
};
el("speed").onchange = e => edit({speed:Number(e.target.value)/100});
el("mirror").onchange = e => edit({mirror:e.target.checked});
el("reverse").onchange = e => edit({reverse:e.target.checked});
el("reset").onclick = () => edit(defaults(clip.rows.length));
el("undo").onclick = () => restore(undo,redo);
el("redo").onclick = () => restore(redo,undo);
el("save").onclick = save;
el("compare").onfocus = el("compare").onpointerdown = updateLink;
el("open").onclick = () => { pause(); el("file").click(); };
el("file").onchange = e => {
  const file = e.target.files[0];
  if (file) load(null,file);
  e.target.value = "";
};
el("motion").onchange = e => {
  const item = library.find(x => x.id === e.target.value);
  if (item) load(item);
  else if (local) load(null,local);
  e.target.blur();
};
document.addEventListener("visibilitychange",() => { if (document.hidden) pause(); });
document.addEventListener("keydown", e => {
  if (!clip || el("workspace").inert || e.altKey || e.ctrlKey || e.metaKey ||
      e.target.closest("select,input,summary,a,[contenteditable]")) return;
  if (e.key === "ArrowLeft") seek(frame-1);
  else if (e.key === "ArrowRight") seek(frame+1);
  else if (e.code === "Space" && !e.target.closest("button")) play();
  else return;
  e.preventDefault();
});
new ResizeObserver(() => { if (clip && camera) { drawPose(); drawChart(); } }).observe(el("canvas"));
for (const item of library) el("motion").add(new Option(item.name,item.id));
const initialItem = library.find(x => x.id === config.get("motion")) || library[0];
el("motion").value = initialItem.id;
load(initialItem,null,true);
