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
const defaults = n => ({first:0, last:n-1, speed:1, mirror:false, reverse:false,rotations:[]});
const pose = el("pose"), chart = el("chart"), mini = el("mini");
const colors = ["#182738", "#008377", "#485a78"];
const views = [0,90,45,"top"];
const viewNames = ["front","side","oblique","top"];
const back = document.querySelector('.top a[href*="index.html"]');
const comparison = back.getAttribute("href");
const sessions = new Map();
let clip, id, edits, points, graph, camera, inset, frame, yaw = 45, topView = false;
let pair = null, otherPoints = [];
let duo = null, home = null;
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
function projection(follow,customTracks,angle=topView ? "top" : yaw) {
  const top=angle==="top";
  const rad = top ? 0 : angle * Math.PI/180, c = Math.cos(rad), s = Math.sin(rad);
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  const tracks = customTracks ?? (duo ? duo.shots.map(rows=>rows.slice(duo.first,duo.last+1)) : [points,otherPoints]);
  for (const rows of tracks) for (const row of rows) {
    const cx = follow ? row[0] : 0, cz = follow ? row[2] : 0;
    function include(a,b,d) {
      const x = a-cx, z = d-cz;
      const u = top ? z : x*c+z*s, v = top ? -x : -b;
      x0 = Math.min(x0,u); x1 = Math.max(x1,u);
      y0 = Math.min(y0,v); y1 = Math.max(y1,v);
    }
    for (let j = 0; j < row.length; j += 3) include(row[j],row[j+1],row[j+2]);
    if (row.front) include(...row.front[1]);
  }
  return {x:(x0+x1)/2, y:(y0+y1)/2, width:x1-x0, height:y1-y0, c, s, follow,top};
}
function fitCamera() {
  inset = projection(true);
  camera = el("follow").checked ? inset : projection(false);
}

function render(canvas, projection, marker = -1, row = points[frame]) {
  const {ctx,w,h} = scaled(canvas);
  const {x,y,width,height,c,s,follow,top} = projection;
  const radius = canvas === mini || canvas.id.startsWith("turn-") ? 1.7 : clamp(h/107,2.5,4.5);
  const scale = Math.min((w-14)/Math.max(width,1e-8), (h-14)/Math.max(height,1e-8)) *
    (canvas === mini ? 1 : .91);
  function dot(a,b,d,color,parent) {
    a-=follow ? row[0] : 0;
    d-=follow ? row[2] : 0;
    return {
      x:w/2 + scale*((top ? d : a*c+d*s)-x),
      y:h/2 + scale*((top ? -a : -b)-y),
      z:top ? b : d*c-a*s,color,parent
    };
  }
  const dots=clip.joints.map((j,i)=>dot(row[3*i],row[3*i+1],row[3*i+2],
    colors[j.name.startsWith("Left") ? 1 : j.name.startsWith("Right") ? 2 : 0],j.parent));
  if (row.front) {
    const start=dots.length;
    dots.push(dot(...row.front[0],colors[0],-1),dot(...row.front[1],colors[0],start));
  }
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
  if (duo) {
    for (const [i,key] of ["fixed","auto"].entries()) {
      const peak = duo.turns ? duo.at===frame : pair.variants[i].at===frame;
      el("peak-"+key).setAttribute("aria-current",String(peak));
      render(i===0 ? pose : el("peer"),camera,peak ? duo.markers[i] : -1,duo.shots[i][frame]);
    }
    return;
  }
  render(pose, camera, marked?.index ?? -1);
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
  const metric = id || clip.doc || el("unit").value;
  if (!id && !clip.doc && metric) {
    const scale = Number(el("unit").value);
    values.forEach((v,i)=>{ values[i]=v*scale; });
  }
  const unit = (metric ? "m" : "素材単位") + (height ? "" : "/s");
  // Avoid magnifying conversion noise into apparent movement of a planted foot.
  let lo = Math.min(0,...values), hi = Math.max(0,...values);
  if (metric && hi-lo<.001) {
    lo=height ? -.001 : 0;
    hi=.001;
  }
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

// A local JSON can carry masks for any subset of joints, even one side only.
// Only bundled BVHs have independently checked companion sheets.
let bands = [], boundaries = [];
function sheetForClip() {
  return clip.sheet || pair?.data || (id ? planned[id] : null);
}
function loadBands() {
  const sheet = sheetForClip();
  const n = clip.rows.length;
  bands = []; boundaries = [];
  el("bands").replaceChildren();
  el("support").hidden = !sheet || sheet.frames !== n || !Object.keys(sheet.tracks).length;
  el("to-chart").textContent = el("support").hidden ? "関節の動き ↓" : "関節・接地 ↓";
  if (el("support").hidden) return;
  el("support-title").textContent = id ? "接地の計画" : "接地の記録";
  el("support-note").textContent = id ?
    "色帯は支える予定の区間です。接触センサーの実測値ではありません。" :
    "色帯はファイルにある支持区間です。測定・推定・計画の区別は出典を確認してください。";
  const changes = new Set();
  for (const [index,{name}] of clip.joints.entries()) {
    const source = edits.mirror ? BVH.pair(name) : name;
    if (!Object.hasOwn(sheet.tracks,source)) continue;
    const side = name.startsWith("Right") ? "right" : "left";
    const intervals = sheet.tracks[source];
    const button = document.createElement("button");
    button.type = "button";
    button.className = "band "+side;
    const label = document.createElement("span");
    label.textContent = id ? jointLabel(name) : name;
    label.title = name;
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
    bands.push({button,flag,intervals,name,index,mask:clip.doc?.contacts[source]});
  }
  boundaries = [...changes].sort((a,b) => a-b);
}
function showBands() {
  if (el("support").hidden) return;
  el("bands").style.setProperty("--time",100*(frame+.5)/clip.rows.length+"%");
  for (const {button,flag,intervals,index,mask} of bands) {
    const down = mask ? mask[frame] : intervals.some(([a,b])=>a<=frame && frame<b);
    const status = down ? "支持" : id ? "遊脚" : "なし";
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
  frame = clamp(n,duo?.first ?? 0,duo?.last ?? clip.rows.length-1);
  el("seek").value = frame+1;
  el("position").textContent = (frame+1)+(duo ? " コマ目" : " / "+clip.rows.length);
  el("seek").setAttribute("aria-valuetext", (frame+1)+" コマ目");
  if (duo) { drawPose(); return; }
  if (el("turn-form").open) el("turn-here").textContent=(frame+1)+" コマ目を頂点に";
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
  const {first,last,reverse,speed} = duo || edits;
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
  el("save-error").hidden = true;
  const {first,last,speed,mirror,reverse} = next;
  const n = clip.rows.length;
  const changedRig = rebuild || mirror !== edits.mirror;
  const changedTurns=rebuild || next.rotations!==edits.rotations;
  if (changedRig || changedTurns) {
    points = Forge.preview(clip,mirror,next.rotations,sheetForClip());
    otherPoints = pair?.other ? Forge.preview(pair.other,mirror) : [];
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
  el("reset").disabled = first === 0 && last === n-1 && speed === 1 && !mirror && !reverse && !next.rotations.length;
  turnEditor.refresh(rebuild,!changedTurns);
  setFormats();
  inspectEdits();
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
  Arm:"肩",ForeArm:"肘",Hand:"手首",ToeBase__end:"足指先",Hand__end:"指先",Head__end:"頭頂"};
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
  return {edits,undo,redo,frame,floor:el("floor").value,angle:topView ? "top" : yaw,follow:el("follow").checked,
    joint:Number(el("joint").value),metric:el("metric").value};
}
function sessionKey() {
  return pair ? [id,pair.second,pair.method].join("-") : id;
}
function settings(config, n, defaultJoint) {
  const saved = sessions.get(sessionKey());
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
  const follow = !!pair || id === "turn_run" || id === "sequence" || manyLegs;
  const floor=params.get("floor");
  let rotations=[],turnError="";
  try { rotations=Turns.read(clip,sheetForClip(),pair ? "" : id,params); }
  catch (e) { turnError="リンクの回転は適用していません。"+e.message; }
  return {
    turnError,edits:{rotations,first:first-1,last:last-1,speed:speed % 5 ? 1 : speed/100,
      mirror:!!clip.reflection && params.get("mirror")==="1",reverse:params.get("reverse")==="1"},
    frame:Math.min(n,read("frame",1,Number.MAX_SAFE_INTEGER,
      rotations.length ? rotations[0].peak+1 : pair ? pair.start+1 : first))-1,
    angle:view < 0 ? read("yaw",-180,180,fallback) : views[view],
    follow:!!read("follow",0,1,Number(follow)),
    joint:read("joint",0,clip.joints.length-1,defaultJoint),
    metric:params.get("metric")==="speed" ? "speed" : "height",
    floor:floor==="none" ? "" : floor && Math.abs(Number(floor))<=1e9 ? String(Number(floor)) : undefined,
    undo:[],redo:[]
  };
}
async function load(item, file = null, config = null, sequence = null) {
  if (home) closeScope();
  pause();
  loader?.abort();
  const request = loader = new AbortController();
  el("workspace").inert = true;
  el("assembly").inert = true;
  el("status").hidden = false;
  el("error").hidden = true;
  try {
    let decoded, assembled = null;
    if (file) {
      decoded = await Forge.read(file);
    } else {
      try {
        if (sequence) {
          assembled = await Stitch.assemble(item.id,sequence.second,sequence.method,request.signal);
          decoded = assembled.clip;
        } else decoded = await Stitch.original(item.id,request.signal);
      } catch {
        if (request.signal.aborted) return;
        el("retry").onclick = () => load(item,null,config,sequence);
        error(location.protocol === "file:" ?
          "「BVH・JSONを開く」で手元の素材を選べます。つなぐ機能は単体 HTML 版か公開版を使ってください。" :
          "素材を読み込めません。接続を確認して再試行してください。",location.protocol !== "file:");
        return;
      }
    }
    if (request.signal.aborted) return;
    const previous = clip && snapshot();
    if (clip) sessions.set(sessionKey(),previous);
    if (file && file !== local) {
      sessions.delete("");
      el("unit").value = "";
    }
    clip = decoded;
    pair = assembled;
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
    if (sequence?.sameTime && previous) {
      state.frame = Math.min(n-1,previous.frame);
      state.angle = previous.angle;
      state.follow = previous.follow;
      state.joint = previous.joint;
      state.metric = previous.metric;
    }
    ({undo,redo,frame} = state);
    joint.value = state.joint;
    el("metric").value = state.metric;
    el("mirror").disabled = !clip.reflection;
    el("unsupported").hidden = !!clip.reflection;
    el("seek").max = el("last").max = n;
    el("source").textContent = (pair ? "自作 2 動作" : id ? "自作素材" : file.name) + "　" +
      clip.joints.length+" 点（末端込み） / "+precision(1/clip.dt)+" fps";
    el("compare").hidden = el("share").hidden = !id;
    el("compare").textContent = pair ? "最初の動作を比較" : ["tripod","quadruped"].includes(id) ?
      "六脚の比較を見る" : "この素材の比較を見る";
    el("floor").value = state.floor ?? (id ? "0" : "");
    if (config) el("audit").open=config.get("audit")==="1";
    el("turns").open=!!(state.edits.rotations.length || state.turnError || config?.get("turns")==="1");
    el("address").value = "";
    if (!id) {
      back.href = comparison;
      el("compare").removeAttribute("href");
    }
    el("workspace").hidden = false;
    el("status").hidden = true;
    el("follow").checked = state.follow;
    showPair();
    refresh(state.edits, true);
    angle(state.angle);
    if (state.turnError) {
      turnEditor.message(state.turnError,true);
      error(state.turnError);
    }
  } catch (e) {
    if (!request.signal.aborted) error(e.message);
  } finally {
    if (!request.signal.aborted) {
      el("workspace").inert = false;
      el("assembly").inert = false;
      el("motion").value = id ?? item?.id ?? library[0].id;
      if (pair) selectPair();
    }
  }
  if (!request.signal.aborted && config?.get("compare")==="1" && clip && el("error").hidden &&
    Turns.active(edits).length) openScope("turns");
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
  if (pair) {
    query.set("next",pair.second);
    query.set("method",pair.method);
  }
  if (views.includes(state.angle)) query.set("view",viewNames[views.indexOf(state.angle)]);
  else query.set("yaw",yaw);
  if (edits.first > 0) query.set("first",edits.first+1);
  if (edits.last < clip.rows.length-1) query.set("last",edits.last+1);
  if (edits.speed !== 1) query.set("speed",Math.round(100*edits.speed));
  if (edits.mirror) query.set("mirror","1");
  if (edits.reverse) query.set("reverse","1");
  Turns.write(query,pair ? "" : id,edits.rotations);
  if (el("turns").open) query.set("turns","1");
  query.set("follow",Number(state.follow));
  query.set("joint",state.joint);
  query.set("metric",state.metric);
  if (el("audit").open) {
    query.set("audit","1");
    if (state.floor!=="0" && el("floor").validity.valid) query.set("floor",state.floor || "none");
  }
  const online = /^https?:$/.test(location.protocol) && !window.libraryBVH;
  const base = online ? location.origin+location.pathname : "https://josh-temple.github.io/motion-forge/studio.html";
  const suffix = pair ? " → "+studies.find(x=>x.id===pair.second).name : "";
  const caption = el("motion").selectedOptions[0].text+suffix+"　"+(frame+1)+" コマ目";
  showLink(base+"#"+query,caption,(online ? "" : "共有先はオンライン版です。")+
    "範囲・速さ・反転・適用した回転・視点・選択中の関節を再現します。");
}
function download(content, name, type) {
  const url = URL.createObjectURL(new Blob([content],{type}));
  const a = document.createElement("a");
  a.download = name;
  a.href = url;
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
function setFormats() {
  el("units").hidden = !!(id || clip.doc);
  el("save-json").disabled = !id && !clip.doc && !el("unit").value;
  el("save-error").hidden = true;
  const hasTracks = Object.keys(sheetForClip()?.tracks ?? {}).length>0;
  el("format-note").textContent = id ? "JSON には接地計画、出典、編集履歴も残ります。" :
    clip.doc ? "JSON は"+(hasTracks ? "接地、" : "")+"出典欄と注釈を引き継ぎます。BVH は m 単位です。" :
    "手元の BVH には接地情報がありません。JSON では出典が未登録になります。";
  if (edits.rotations.length && !clip.doc)
    el("format-note").textContent+=" 回転を加えた BVH は元の単位のまま ZXY 順で保存します。";
}
function exportOrigin() {
  if (!id) return {scale:Number(el("unit").value)};
  const assets=(pair ? [id,pair.second] : [id]).map(key=>({
    path:"assets/"+key+".bvh",sha256:planned[key].sha256,sources:planned[key].sources,
    revision:document.body.dataset.revision
  }));
  const join=pair ? {
    plan:Stitch.recipe(pair),overlap_frames:pair.data.overlap,travel:pair.data.travel,
    heel:pair.data.heel,warnings:pair.data.warnings
  } : null;
  return {scale:1,sheet:sheetForClip(),assets,join};
}
function save(asJson) {
  el("save-error").hidden = true;
  try {
    const name=takeName();
    if (asJson) download(Forge.json(clip,edits,exportOrigin()),name+".json","application/json");
    else download(Forge.bvh(clip,edits,exportOrigin()),name+".bvh","text/plain;charset=utf-8");
  } catch (e) {
    el("save-error").textContent = e.message;
    el("save-error").hidden = false;
  }
}

// Edits are measured in output order. The timeline and contact bands stay in
// source order, so even a reversed take can be inspected in its original context.
const readouts = [
  ["angle_step_max_deg","最大回転差",1,"°"],
  ["velocity_change_max_m_s","最大速度差",1," m/s"],
  ["root_speed_peak_m_s","ルート最高速",1," m/s"],
  ["rest_length_error_max_m","骨長の最大差",1000," mm"],
  ["slide_mean_m_s","平均滑り",1000," mm/s"],
  ["slide_peak_m_s","最大滑り",1000," mm/s"],
  ["float_max_m","支持中の浮き",1000," mm"],
  ["penetration_max_m","床への侵入",1000," mm"]
];
let checkResult=null, marked=null;
function clearMark() {
  marked=null;
  el("marked").hidden=true;
}
function readout(value) {
  if (value<1e-8) return "0";
  if (value<.001) return "<0.001";
  return value>=1e5 ? value.toExponential(2) : precision(value);
}
function showMeasurement(doc,key,title,scale,unit) {
  const value=checkResult.metrics[key];
  const peak=checkResult.peaks[key];
  const active=peak && value*scale>=.001;
  const row=document.createElement(active ? "button" : "div");
  row.id="check-"+key;
  row.className="bar";
  const number=document.createElement("b");
  number.textContent=value===null ? "算出不可" : readout(value*scale)+unit;
  row.append(title,number);
  el("measurements").append(row);
  if (!active) return;
  // Names of BVH end sites may differ, but their indices are unchanged here.
  const j=doc.rig.names.indexOf(peak.joint);
  const name=id ? jointLabel(clip.joints[j].name) : peak.joint;
  const at=name+"・素材 "+(peak.source_frame+1)+" コマ目";
  const label=title+" "+number.textContent+"　"+at;
  row.setAttribute("aria-label",label+"へ移動");
  row.onclick=()=>{
    el("joint").value=j;
    el("metric").value=key.includes("speed") || key.includes("slide") ? "speed" : "height";
    marked={index:j,row};
    el("spot").replaceChildren(title+" "+number.textContent,document.createElement("wbr"),"　"+at);
    el("marked").hidden=false;
    measure();
    seek(peak.source_frame);
    focusSection("stage");
  };
}
function inspectEdits() {
  clearMark();
  checkResult=null;
  if (!el("audit").open) return;
  const message=el("audit-note");
  el("measurements").replaceChildren();
  el("save-report").hidden=el("audit-help").hidden=true;
  const tracks=Object.keys(sheetForClip()?.tracks ?? {}).length;
  el("floor-setting").hidden=!tracks;
  if (el("save-json").disabled) {
    message.textContent="検査には元の BVH の単位を選んでください。";
    return;
  }
  const input=el("floor");
  if (tracks && !input.validity.valid) {
    message.textContent="床の高さを m 単位で入力するか、空欄にしてください。";
    return;
  }
  try {
    const doc=Forge.edited(clip,edits,exportOrigin());
    const floor=tracks && input.value!=="" ? input.valueAsNumber : null;
    checkResult=MotionCheck.measure(doc,floor);
    checkResult.edit=doc.meta.history.at(-1);
    for (const peak of Object.values(checkResult.peaks)) {
      if (peak) peak.source_frame=edits.reverse ? edits.last-peak.frame : edits.first+peak.frame;
    }
    const n=checkResult.frames;
    message.textContent=n+" コマ・"+precision(doc.fps)+" fps。"+
      (!tracks ? "接地の指定がないため、滑りや床との距離は不明です。" :
        tracks+" 部位、連続支持 "+checkResult.support_pairs+" 組。"+
        (floor===null ? "床未指定のため浮きと侵入は不明です。" : ""))+
      (n<3 ? "速度差の計算には 3 コマ以上必要です。" : "");
    for (const args of readouts) showMeasurement(doc,...args);
    el("save-report").hidden=el("audit-help").hidden=false;
  } catch (e) {
    message.textContent=e.message;
  }
}
el("audit").ontoggle=()=>{ inspectEdits(); if (clip) drawPose(); };
el("floor").oninput=()=>{ inspectEdits(); drawPose(); };
el("return-check").onclick=()=>{
  const row=marked?.row;
  clearMark();
  drawPose();
  if (row?.isConnected) {
    row.focus({preventScroll:true});
    row.scrollIntoView({block:"center"});
  }
};
el("save-report").onclick=()=>{
  if (checkResult) download(JSON.stringify(checkResult,null,2)+"\n",takeName()+".check.json","application/json");
};
function takeName() {
  return (sessionKey() || "local")+"-"+(edits.first+1)+"-"+(edits.last+1)+"-edit";
}

function selectPair() {
  el("left-motion").value = pair.first;
  el("right-motion").value = pair.second;
  el("left-motion").title = studies.find(x=>x.id===pair.first).name;
  el("right-motion").title = studies.find(x=>x.id===pair.second).name;
  for (const o of el("left-motion").options) o.disabled = o.value === pair.second;
  for (const o of el("right-motion").options) o.disabled = o.value === pair.first;
}
function cautions(data) {
  const warnings = [];
  if (data.warnings.some(w=>w.startsWith("source_limit."))) warnings.push("接続で急変あり");
  if (data.warnings.includes("support_float")) warnings.push("足先の浮きあり");
  if (data.warnings.includes("no_prop_constraint_across_actions")) warnings.push("持ち物の保持は未設定");
  return warnings.length ? warnings.join(" ・ ") : "接続部の計測で警告なし";
}
function markRange(start, stop, first, last) {
  const marks = el("join-area");
  marks.style.left = 100*(start-first)/(last-first)+"%";
  marks.style.width = 100*(stop-start-1)/(last-first)+"%";
}
function showPair() {
  document.body.toggleAttribute("data-paired",!!pair);
  el("single-sources").hidden = !!pair;
  el(pair ? "combine" : "individual").setAttribute("aria-current","page");
  el(pair ? "individual" : "combine").removeAttribute("aria-current");
  const startId = studies.some(x=>x.id===id) ? id : "walk_stop";
  const nextId = pair?.second || (startId==="run_brake" ? "walk_stop" : "run_brake");
  el("combine").setAttribute("href","#motion="+startId+"&next="+nextId);
  el("individual").setAttribute("href",id ? "#motion="+id : "#single-sources");
  el("studio-title").textContent = pair ? "動作をつなぐ" : "モーション編集";
  for (const key of ["pair-sources","assembly","join-area","to-join"]) el(key).hidden = !pair;
  if (!pair) return;
  selectPair();
  const {variants,data,other,method,start,stop,trials} = pair;
  const best = variants.at(-1), base = variants[0];
  markRange(start,stop,0,clip.rows.length-1);
  el("auto-join").setAttribute("aria-pressed",String(method==="auto"));
  el("auto-join").textContent = "自動 "+(best.overlap/60).toFixed(2)+" 秒";
  el("fixed-join").setAttribute("aria-pressed",String(method==="fixed"));
  el("fixed-join").disabled = !other;
  el("fixed-join").textContent = other ? "固定 0.30 秒" : "固定と同じ";
  el("duet").hidden = !other;
  el("difference").textContent = other ?
    "速度差 "+base.peak.toFixed(2)+" → "+best.peak.toFixed(2)+" m/s" :
    "速度差 "+base.peak.toFixed(2)+" m/s";
  el("caution").textContent = cautions(data);
  el("caution").classList.toggle("clear",!data.warnings.length);
  el("spacer").textContent = cautions(data===base ? best : base);
  el("warnings").hidden = variants.every(v=>!v.warnings.length);
  const blend = data.travel==="position" ? "位置補間" : "水平速度の補間";
  const note = other ? "上の数値は固定案から自動案への変化です。" :
    "自動選択では初期案を維持しました。";
  el("join-stats").textContent = note+" "+trials+" 候補を検査。表示中は "+
    (start+1)+"〜"+stop+" コマで"+blend+(data.heel ? "と足首の調整" : "")+
    "。最大速度差 "+data.peak.toFixed(2)+" m/s（"+(data.at+1)+" コマ目・"+
    jointLabel(data.joint)+"）、最大回転差 "+data.angle.toFixed(2)+"°。"+
    (data.floating>0.1 ? "支持中の浮き "+data.floating.toFixed(3)+" mm。" : "");
}
function choosePair(first, second, method="auto", sameTime=false) {
  const item = studies.find(x=>x.id===first);
  if (!item || !studies.some(x=>x.id===second) || first===second) return;
  load(item,null,null,{second,method,sameTime});
}
for (const name of ["left-motion","right-motion"]) {
  for (const item of studies) el(name).add(new Option(item.name,item.id));
  el(name).onchange = () => {
    choosePair(el("left-motion").value,el("right-motion").value);
    el(name).blur();
  };
}
const narrowNames = matchMedia("(max-width:445px), (min-width:786px) and (max-width:830px)");
function namePairs() {
  const short = {run_brake:"走る・減速",jump_land:"跳ぶ・着地",notice_turn:"振り向く",
    sit_rise:"座る・立つ",pickup:"物を拾う",sidestep:"横移動・転換",stumble:"つまずき"};
  for (const menu of [el("left-motion"),el("right-motion")]) {
    for (const [i,item] of studies.entries()) {
      menu.options[i].text = (narrowNames.matches && short[item.id]) || item.name;
    }
  }
}
narrowNames.addEventListener("change",namePairs);
namePairs();
el("combine").onclick = e => {
  if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  if (pair) { el("left-motion").focus(); return; }
  const query = new URLSearchParams(el("combine").hash.slice(1));
  choosePair(query.get("motion"),query.get("next"));
};
el("individual").onclick = e => {
  if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  if (pair) el("unpair").click();
  else el("motion").focus();
};
el("unpair").onclick = () => load(studies.find(x=>x.id===id));
el("swap").onclick = () => choosePair(pair.second,pair.first);
el("auto-join").onclick = () => {
  if (pair.method!=="auto") choosePair(id,pair.second,"auto",true);
};
el("fixed-join").onclick = () => {
  if (pair.method!=="fixed") choosePair(id,pair.second,"fixed",true);
};
el("to-join").onclick = () => seek(pair.start);
el("join-peak").onclick = () => {
  let name = pair.data.joint;
  if (edits.mirror) name = name.replace(/^(Left|Right)/,s => s==="Left" ? "Right" : "Left");
  el("joint").value = clip.joints.findIndex(j=>j.name===name);
  measure();
  seek(pair.data.at);
  focusSection("plot");
};
el("save-plan").onclick = () => {
  download(JSON.stringify(Stitch.recipe(pair),null,2)+"\n",sessionKey()+".plan.json","application/json");
};

// Reuse the stage and its one playback clock. Leave a placeholder to keep the
// surrounding document in place while a native dialog owns focus and input.
function openScope(compare) {
  const turns=compare==="turns";
  if (home || !clip || (compare && !turns && !pair?.other) || (turns && !Turns.active(edits).length)) return;
  pause();
  const dialog = el("scope"), stage = el("stage");
  const slot = document.createElement("div");
  slot.style.height = stage.getBoundingClientRect().height+"px";
  slot.style.width = "100%";
  home = {slot,trigger:turns ? "turn-compare" : compare ? "duet" : "expand",repeat:el("repeat").checked};
  stage.replaceWith(slot);
  dialog.append(stage);
  dialog.toggleAttribute("data-dual",!!compare);
  dialog.toggleAttribute("data-turns",turns);
  const title = el("motion").selectedOptions[0].text;
  el("scope-title").textContent = turns ? "関節の回転 ・ "+edits.speed.toFixed(2)+"×"+(edits.reverse ? " 逆再生" : "") :
    compare ? "接続の比較 ・ 編集前 1×" :
    title+(pair ? " → "+el("right-motion").title : "");
  if (compare) {
    if (turns) {
      const changes=Turns.active(edits);
      const focus=changes.reduce((best,r)=>Math.abs(r.peak-frame)<Math.abs(best.peak-frame) ? r : best);
      const at=clamp(focus.peak,edits.first,edits.last);
      const name=edits.mirror ? BVH.pair(focus.joint) : focus.joint;
      const j=clip.joints.findIndex(j=>j.name===name);
      duo={...edits,turns:true,at,markers:[j,j],shots:[
        Forge.preview(clip,edits.mirror,[],sheetForClip()),points
      ]};
    } else duo = Stitch.preview(pair);
    el("peak-fixed").hidden = el("second-screen").hidden = false;
    el("peer").setAttribute("aria-label",turns ? "回転を加えた骨格を同じ時刻と縮尺で表示" :
      "自動案の骨格を固定案と同じ時刻と縮尺で表示");
    for (const [i,key] of ["fixed","auto"].entries()) {
      const v = turns ? {at:duo.at} : pair.variants[i];
      const label = turns ? (i===0 ? "回転を加える前" : "回転を加えた後") :
        (i===0 ? "固定" : "自動")+"　"+v.peak.toFixed(2)+" m/s";
      const button = el("peak-"+key);
      const value = document.createElement("strong"), joint = document.createElement("span");
      value.textContent = label;
      joint.textContent = (turns ? (v.at+1)+" コマ目" : jointLabel(v.joint))+" ›";
      button.replaceChildren(value,joint);
      button.setAttribute("aria-label",label+"　"+(turns ? (v.at+1)+" コマ目" :
        "最大速度差の "+(v.at+1)+" コマ目・"+jointLabel(v.joint))+"へ移動");
      button.onclick = () => seek(v.at);
    }
    el("duet-hint").hidden = false;
    el("duet-hint").textContent=turns ? "上の番号で調整箇所へ" : "上の数値でピークへ";
    el("repeat").checked = true;
    el("seek").min = duo.first+1;
    el("seek").max = duo.last+1;
    if (!turns) markRange(duo.start,pair.stop,duo.first,duo.last);
    fitCamera();
  }
  dialog.showModal();
  stage.focus({preventScroll:true});
  display(duo && !turns ? duo.first : frame);
}
function closeScope() {
  if (!home) return;
  pause();
  const {slot,trigger,repeat} = home;
  el("scope").close();
  slot.replaceWith(el("stage"));
  home = null;
  if (duo) {
    duo = null;
    el("repeat").checked = repeat;
    el("peak-fixed").hidden = el("second-screen").hidden = el("duet-hint").hidden = true;
    el("seek").min = 1;
    el("seek").max = clip.rows.length;
    if (pair) markRange(pair.start,pair.stop,0,clip.rows.length-1);
    fitCamera();
  }
  display(frame);
  el(trigger).focus({preventScroll:trigger!=="turn-compare"});
}
const turnEditor=Turns.controls({
  get:()=>({clip,id,pair,edits,frame,points,sheet:clip ? sheetForClip() : null}),
  label:jointLabel,
  commit:(rotations,peak)=>{
    if (peak!==undefined) frame=peak;
    if (el("error").textContent.includes("リンクの回転")) el("error").hidden=true;
    edit({rotations});
  },
  draw:(rows,view,joint)=>{
    const viewCamera=projection(false,[rows],views[viewNames.indexOf(view)]);
    render(el("turn-from"),viewCamera,joint,rows[0]);
    render(el("turn-to"),viewCamera,joint,rows[1]);
  },
  compare:()=>openScope("turns"),
  go:seek
});
el("expand").onclick = () => openScope(false);
el("duet").onclick = () => openScope(true);
el("shrink").onclick = closeScope;
el("scope").oncancel = e => { e.preventDefault(); closeScope(); };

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

for (const canvas of [pose,el("peer")]) {
  let origin;
  drag(canvas,e => { origin = {x:e.clientX,yaw:topView ? 90 : yaw}; },e => {
    const change = Math.round((e.clientX-origin.x)*360/canvas.clientWidth);
    angle(((origin.yaw+change+540)%360+360)%360-180);
  });
}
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
el("save").onclick = () => save(false);
el("save-json").onclick = () => save(true);
el("unit").onchange = () => { setFormats(); inspectEdits(); measure(); drawChart(); drawPose(); };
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
      e.target.closest("select,input,summary,a,#share-dialog,[contenteditable]")) return;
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
  const second = studies.find(x => x.id === config.get("next"));
  const sequence = second && second!==item && studies.includes(item)
    ? {second:second.id,method:config.get("method")} : null;
  load(initialItem,null,item ? config : null,sequence);
}
window.addEventListener("hashchange", openLink);
openLink();
