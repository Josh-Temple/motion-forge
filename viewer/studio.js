"use strict";

const el = id => document.getElementById(id);
const library = [...studies,
  {id:"sequence",name:"拾う → 運ぶ → 止まる"},
  {id:"turn_run",name:"止まる → 振り向く → 走る"},
  {id:"quadruped",name:"四脚 ・ 対角歩行"},
  {id:"tripod",name:"六脚 ・ 交互三脚"}
];
const clamp = (x, min, max) => Math.max(min, Math.min(max, x));
const precision = n => Number(n.toFixed(3)).toString();
const defaults = n => ({first:0, last:n-1, speed:1, mirror:false, reverse:false});
const pose = el("pose"), chart = el("chart"), mini = el("mini");
const colors = ["#182738", "#008377", "#485a78"];
const views = [0,90,45,"top"];
const viewNames = ["front","side","oblique","top"];
const back = document.querySelector('.top a[href*="index.html"]');
const comparison = back.getAttribute("href");
const sessions = new Map();
let clip, id, edits, points, graph, camera, inset, frame, yaw = 45, topView = false;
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
function projection(follow) {
  const rad = yaw * Math.PI/180, c = Math.cos(rad), s = Math.sin(rad);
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
  return {x:(x0+x1)/2, y:(y0+y1)/2, width:x1-x0, height:y1-y0, c, s, follow};
}
function fitCamera() {
  inset = projection(true);
  camera = el("follow").checked ? inset : projection(false);
}

function render(canvas, projection, marker = -1) {
  const {ctx,w,h} = scaled(canvas);
  const row = points[frame];
  const {x,y,width,height,c,s,follow} = projection;
  const radius = canvas === mini ? 1.7 : clamp(h/107,2.5,4.5);
  const scale = Math.min((w-14)/Math.max(width,1e-8), (h-14)/Math.max(height,1e-8)) *
    (canvas === mini ? 1 : .91);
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
  if (marker >= 0) {
    const p = dots[marker];
    ctx.beginPath(); ctx.arc(p.x,p.y,4.5,0,2*Math.PI);
    ctx.fillStyle = "#bf4607"; ctx.fill();
    ctx.lineWidth = 1.5; ctx.strokeStyle = "white"; ctx.stroke();
  }
}
function drawInset() {
  render(mini, inset, Number(el("joint").value));
}
function drawPose() {
  render(pose, camera);
  drawInset();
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

// BVH does not carry contact masks. These indexed intervals have been reproduced
// from the procedural scores and checked against the exact distributed assets.
let bands = [], boundaries = [];
function loadBands() {
  const sheet = id && planned[id];
  const n = clip.rows.length;
  bands = []; boundaries = [];
  el("bands").replaceChildren();
  el("support").hidden = !sheet || sheet.frames !== n;
  if (el("support").hidden) return;
  const changes = new Set();
  for (const name of Object.keys(sheet.tracks)) {
    const index = clip.joints.findIndex(j => j.name === name);
    if (index < 0) { el("support").hidden = true; return; }
    const side = name.startsWith("Left") ? "left" : "right";
    const source = edits.mirror ? name.replace(/^(Left|Right)/,s => s === "Left" ? "Right" : "Left") : name;
    const intervals = sheet.tracks[source];
    const button = document.createElement("button");
    button.type = "button";
    button.className = "band "+side;
    const label = document.createElement("span");
    label.textContent = jointLabel(name);
    const bar = document.createElement("span");
    bar.className = "strip";
    const flag = document.createElement("span");
    flag.className = "flag";
    for (const [first,stop] of intervals) {
      if (first > 0) changes.add(first);
      if (stop < n) changes.add(stop);
      const block = document.createElement("i");
      block.style.left = 100*first/n+"%";
      block.style.width = 100*(stop-first)/n+"%";
      bar.append(block);
    }
    button.append(label,bar,flag);
    button.onclick = e => {
      el("joint").value = index;
      measure();
      const rect = bar.getBoundingClientRect();
      const k = e.detail && e.clientX >= rect.left && e.clientX <= rect.right
        ? Math.floor(n*(e.clientX-rect.left)/rect.width) : frame;
      seek(k);
    };
    el("bands").append(button);
    bands.push({button,flag,intervals,name,index});
  }
  boundaries = [...changes].sort((a,b) => a-b);
}
function showBands() {
  if (el("support").hidden) return;
  el("bands").style.setProperty("--time",100*(frame+.5)/clip.rows.length+"%");
  for (const {button,flag,intervals,index} of bands) {
    const down = intervals.some(([a,b])=>a<=frame && frame<b);
    const status = down ? "支持" : "遊脚";
    if (flag.textContent !== status) {
      flag.textContent = status;
      flag.classList.toggle("down",down);
    }
    const selected = String(Number(el("joint").value)===index);
    if (button.getAttribute("aria-pressed") !== selected) button.setAttribute("aria-pressed",selected);
  }
  el("earlier").disabled = !boundaries.length || frame <= boundaries[0];
  el("later").disabled = !boundaries.length || frame >= boundaries.at(-1);
}
el("earlier").onclick = () => seek([...boundaries].reverse().find(i=>i<frame));
el("later").onclick = () => seek(boundaries.find(i=>i>frame));


function display(n) {
  frame = clamp(n,0,clip.rows.length-1);
  el("seek").value = frame+1;
  el("position").textContent = (frame+1)+" / "+clip.rows.length;
  el("seek").setAttribute("aria-valuetext", (frame+1)+" コマ目");
  if (id) updateLink();
  el("in").disabled = frame > edits.last || frame === edits.first;
  el("out").disabled = frame < edits.first || frame === edits.last;
  drawPose(); drawChart(); showBands();
}

function angle(value) {
  topView = value === "top";
  if (!topView) yaw = value;
  el("yaw").value = yaw;
  el("yaw").disabled = topView;
  el("orbit-note").textContent = topView ? "ドラッグで側面へ" : "横ドラッグで回転";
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
  const changedRig = rebuild || mirror !== edits.mirror;
  if (changedRig) {
    points = clip.rows.map(row => BVH.fk(clip.joints, mirror ? BVH.reflect(clip,row) : row));
    fitCamera();
  }
  edits = next;
  if (changedRig) loadBands();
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
  display(rebuild ? frame : clamp(frame, first,last));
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
  const limb = /^([012])(Base|Hinge|Hinge__end)$/.exec(key);
  if (limb) {
    const row = (id === "quadruped" ? ["前","後"] : ["前","中","後"])[limb[1]];
    return side+row+"脚"+({Base:"の付け根", Hinge:"の関節", Hinge__end:"の先"}[limb[2]]);
  }
  return Object.hasOwn(labels,key) ? side+labels[key] : name;
}

// A session contains edit parameters only. Never serialize the local File or
// include its name in a link. Discard the old session when the file is replaced.
function snapshot() {
  return {edits,undo,redo,frame,angle:topView ? "top" : yaw,follow:el("follow").checked,
    joint:Number(el("joint").value),metric:el("metric").value};
}
function settings(config, n, defaultJoint) {
  const saved = sessions.get(id);
  if (!config && saved && saved.edits.last < n && saved.joint < clip.joints.length) return saved;
  const params = config || new URLSearchParams();
  const read = (key, min, max, fallback) => {
    const text = params.get(key);
    const value = Number(text);
    return /^-?\d+$/.test(text) && Number.isSafeInteger(value) && min <= value && value <= max
      ? value : fallback;
  };
  const first = read("first",1,n,1);
  const last = read("last",first,n,n);
  const speed = read("speed",25,200,100);
  const view = viewNames.indexOf(params.get("view"));
  const manyLegs = id === "quadruped" || id === "tripod";
  const fallback = manyLegs ? "top" : 45;
  const follow = id === "turn_run" || id === "sequence" || manyLegs;
  return {
    edits:{first:first-1,last:last-1,speed:speed % 5 ? 1 : speed/100,
      mirror:!!clip.reflection && params.get("mirror")==="1",reverse:params.get("reverse")==="1"},
    frame:Math.min(n,read("frame",1,Number.MAX_SAFE_INTEGER,first))-1,
    angle:view < 0 ? read("yaw",-180,180,fallback) : views[view],
    follow:!!read("follow",0,1,Number(follow)),
    joint:read("joint",0,clip.joints.length-1,defaultJoint),
    metric:params.get("metric")==="speed" ? "speed" : "height",
    undo:[],redo:[]
  };
}
async function load(item, file = null, config = null) {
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
        el("retry").onclick = () => load(item,null,config);
        error(location.protocol === "file:" ?
          "ファイルから開いた場合は「BVHを開く」で assets 内の BVH を選んでください。" :
          "素材を読み込めません。接続を確認して再試行してください。",location.protocol !== "file:");
        return;
      }
    }
    if (request.signal.aborted) return;
    const decoded = BVH.decode(text);
    if (clip) sessions.set(id,snapshot());
    if (file && file !== local) sessions.delete("");
    clip = decoded;
    id = item?.id || "";
    if (file) local = file;
    const menu = el("motion");
    if (local) menu.options[library.length] = new Option(local.name,"");
    menu.value = id;
    const n = clip.rows.length;
    const joint = el("joint");
    joint.replaceChildren();
    for (const [i,j] of clip.joints.entries()) {
      joint.add(new Option(id ? jointLabel(j.name) : j.name, i));
    }
    const defaultJoint = Math.max(0,clip.joints.findIndex(j => j.name === "LeftToeBase" || j.name === "Left0Hinge__end"));
    const state = settings(config,n,defaultJoint);
    ({undo,redo,frame} = state);
    joint.value = state.joint;
    el("metric").value = state.metric;
    el("mirror").disabled = !clip.reflection;
    el("unsupported").hidden = !!clip.reflection;
    el("seek").max = el("last").max = n;
    el("source").textContent = (id ? "自作素材" : file.name) + "　" +
      clip.joints.length+" 点（末端込み） / "+precision(1/clip.dt)+" fps";
    el("compare").hidden = el("share").hidden = !id;
    el("compare").textContent = ["tripod","quadruped"].includes(id) ?
      "六脚の比較を見る" : "この素材の比較を見る";
    el("to-chart").textContent = id ? "関節・接地 ↓" : "関節の動き ↓";
    el("address").value = "";
    if (!id) {
      back.href = comparison;
      el("compare").removeAttribute("href");
    }
    el("workspace").hidden = false;
    el("status").hidden = true;
    el("follow").checked = state.follow;
    refresh(state.edits, true);
    angle(state.angle);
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
  if (!id) return;
  const view = topView ? "oblique" : yaw === 90 ? "side" : yaw === 0 ? "front" : "oblique";
  const ref = studies.find(x => x.id === id);
  const extra = id === "quadruped" ? "#tripod" : "#"+id;
  const href = comparison + (ref ? "#motion="+id+"&view="+view+"&track=b&frame="+
    Math.min(Math.round(ref.seconds*30),1+Math.round(frame*clip.dt*30)) : extra);
  if (back.getAttribute("href") !== href) back.href = link.href = href;
}
function share() {
  if (!id) return;
  pause();
  const state = snapshot();
  const query = new URLSearchParams({motion:id, frame:frame+1});
  if (views.includes(state.angle)) query.set("view",viewNames[views.indexOf(state.angle)]);
  else query.set("yaw",yaw);
  if (edits.first > 0) query.set("first",edits.first+1);
  if (edits.last < clip.rows.length-1) query.set("last",edits.last+1);
  if (edits.speed !== 1) query.set("speed",Math.round(100*edits.speed));
  if (edits.mirror) query.set("mirror","1");
  if (edits.reverse) query.set("reverse","1");
  query.set("follow",Number(state.follow));
  query.set("joint",state.joint);
  query.set("metric",state.metric);
  const online = /^https?:$/.test(location.protocol) && !window.libraryBVH;
  const base = online ? location.origin+location.pathname : "https://josh-temple.github.io/motion-forge/studio.html";
  const caption = el("motion").selectedOptions[0].text+"　"+(frame+1)+" コマ目";
  showLink(base+"#"+query,caption,(online ? "" : "共有先はオンライン版です。")+
    "範囲・速さ・反転・視点・選択中の関節を再現します。");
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
el("joint").onchange = el("metric").onchange = () => { measure(); drawChart(); drawInset(); showBands(); };
function focusSection(name) {
  el(name).focus({preventScroll:true});
  el(name).scrollIntoView({block:"start"});
}
el("to-stage").onclick = () => focusSection("stage");
el("to-chart").onclick = () => focusSection("plot");
el("share").onclick = share;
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
      e.target.closest("select,input,summary,a,dialog,[contenteditable]")) return;
  if (e.key === "ArrowLeft") seek(frame-1);
  else if (e.key === "ArrowRight") seek(frame+1);
  else if (e.code === "Space" && !e.target.closest("button")) play();
  else return;
  e.preventDefault();
});
new ResizeObserver(() => { if (clip && camera) { drawPose(); drawChart(); } }).observe(el("canvas"));
for (const item of library) el("motion").add(new Option(item.name,item.id));
function openLink() {
  const config = new URLSearchParams(location.hash.slice(1));
  const item = library.find(x => x.id === config.get("motion"));
  if (!item && clip) return;
  const initialItem = item || library[0];
  el("motion").value = initialItem.id;
  load(initialItem,null,item ? config : null);
}
window.addEventListener("hashchange", openLink);
openLink();
