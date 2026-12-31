"use strict";
const byId = id => document.getElementById(id);
const source = byId("source");
const form = byId("answer");
const views = ["front", "side", "oblique"];
const panels = Array.from(document.querySelectorAll("canvas"), c => c.getContext("2d"));
let trials, answers, trial, angle, watched, frameRequest, frameKind, savedURL;

function shuffle(items) {
  const result = [...items];
  for (let i = result.length-1; i > 0; i--) {
    const j = Math.floor(Math.random()*(i+1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}

function schedule() {
  // Counterbalance the side of the revised clip. Keep identical controls apart.
  const items = shuffle(studies);
  const list = items.map((item,i) => ({item, pair:i < 5 ? "AB" : "BA"}));
  list.push({item:items[0],pair:"AA"}, {item:items[5],pair:"BB"});
  for (let attempt=0; attempt<48; attempt++) {
    const order = shuffle(list);
    if (order.every((x,i) => !i || x.item !== order[i-1].item)) return order;
  }
  return list;
}

function draw() {
  if (!trial || source.readyState < 2 || !source.videoWidth) return;
  const w = source.videoWidth/3, h = source.videoHeight/3;
  panels.forEach((ctx,n) => {
    // One decoder and one callback for both candidates. Column 0 is never shown.
    const x = trial.pair[n] === "A" ? w : 2*w;
    ctx.drawImage(source,x,angle*h,w,h,0,0,ctx.canvas.width,ctx.canvas.height);
  });
  byId("cursor").style.width = (100*source.currentTime/trial.item.seconds)+"%";
}

function cancelFrame() {
  if (frameKind === "video") source.cancelVideoFrameCallback(frameRequest);
  if (frameKind === "animation") cancelAnimationFrame(frameRequest);
  frameKind = null;
}

function tick() {
  draw();
  if (source.paused || !trial) return;
  if (source.requestVideoFrameCallback) {
    frameKind = "video";
    frameRequest = source.requestVideoFrameCallback(tick);
  } else {
    frameKind = "animation";
    frameRequest = requestAnimationFrame(tick);
  }
}

function setAngle(i) {
  if (source.readyState >= 1 && i !== angle && !source.ended && source.currentTime > 0) {
    source.currentTime = 0;
    byId("watch").textContent = "再生する";
  }
  angle = i;
  [...byId("angle").children].forEach((btn,j) => btn.setAttribute("aria-pressed",String(i===j)));
  draw();
}

function closeTrial() {
  cancelFrame();
  trial = null;
  source.pause();
  source.removeAttribute("src");
  source.load();
  form.hidden = byId("answer-link").hidden = true;
  form.reset();
  byId("submit").disabled = false;
  byId("description").setCustomValidity("");
  byId("cursor").style.width = "0";
  [...byId("angle").children].forEach(btn=>btn.disabled=false);
  panels.forEach(ctx => ctx.clearRect(0,0,ctx.canvas.width,ctx.canvas.height));
}

function next() {
  closeTrial();
  window.scrollTo(0,0);
  byId("progress").value = answers.length;
  if (answers.length === trials.length) {
    finish();
    return;
  }
  checkpoint();
  trial = trials[answers.length];
  watched = [];
  const n = answers.length+1;
  byId("step").textContent = n+" / "+trials.length;
  byId("issue").hidden = true;
  byId("watch").disabled = false;
  byId("watch").textContent = "再生する";
  byId("status").textContent = "読み込み中";
  byId("submit").textContent = n === trials.length ? "記録を完了" : "次の組へ";
  setAngle(2);
  source.src = window.clips?.[trial.item.id] || "media/"+trial.item.id+".mp4";
  source.playbackRate = 1;
  source.load();
}

function finish() {
  clearCheckpoint();
  byId("step").hidden = true;
  document.body.classList.remove("testing");
  const counts = {A:0,B:0,unsure:0};
  for (const row of answers) {
    if (row.pair[0] === row.pair[1]) continue;
    const selected = row.preference === "unsure" ? "unsure" : row.pair[Number(row.preference)-1];
    counts[selected]++;
  }
  byId("totals").textContent = "異なる 10 組の選択　A "+counts.A+" ／ B "+counts.B+
    " ／ 差は不明 "+counts.unsure+"。同じ動きの 2 組は集計から除きます。";
  byId("trial").hidden = true;
  byId("finish").hidden = false;
  byId("step").textContent = "記録完了";
  byId("reveal").replaceChildren();
  for (const row of answers) {
    const li = document.createElement("li");
    const name = studies.find(item=>item.id===row.action).name;
    const choice = row.preference === "unsure" ? "差は不明" : row.pair[Number(row.preference)-1];
    li.textContent = name+"　"+row.pair.split("").join(" / ")+"　選択 "+choice+"　「"+row.description+"」";
    byId("reveal").append(li);
  }
  const result = {protocol:"motion-forge-review/1",stimuli:"phase01-ab-1",fps:30,speed:1,answers};
  const output = new Blob([JSON.stringify(result,null,2)+"\n"], {type:"application/json"});
  if (savedURL) URL.revokeObjectURL(savedURL);
  byId("export").href = savedURL = URL.createObjectURL(output);
}

// The default is memory-only. When the user opts in, commit completed trials
// only to this tab. A reload repeats the interrupted trial from the beginning.
const key = "motion-forge:review:phase01-ab-1";
let remember = false, pending = null;
function warn(message) {
  byId("private").textContent = message;
  byId("private").hidden = false;
}
function clearCheckpoint() {
  if (!remember && !pending) return;
  try { sessionStorage.removeItem(key); }
  catch { warn("このタブの一時保存を削除できません。タブを閉じてください。"); }
  remember = false; pending = null;
}
function checkpoint() {
  if (!remember || !answers.length) return;
  try {
    const order = trials.map(t => [t.item.id,t.pair]);
    sessionStorage.setItem(key,JSON.stringify({order,answers}));
  } catch {
    clearCheckpoint();
    warn("一時保存を利用できません。再読み込みせずに最後までお進みください。");
  }
}
function restore(raw) {
  if (raw.length > 60000) return null;
  const {order,answers:rows} = JSON.parse(raw);
  if (!Array.isArray(order) || order.length !== 12 ||
      !Array.isArray(rows) || !rows.length || rows.length >= 12) return null;
  const groups = {AB:5,BA:5,AA:1,BB:1}, primary = new Set(), controls = new Set(), list = [];
  for (const [action,pair] of order) {
    const item = studies.find(x => x.id === action);
    if (!item || typeof pair !== "string" || !Object.hasOwn(groups,pair) || !groups[pair] || list.at(-1)?.item === item) return null;
    groups[pair]--;
    (pair[0]===pair[1] ? controls : primary).add(action);
    list.push({item,pair});
  }
  if (primary.size !== 10 || controls.size !== 2) return null;
  const responses = [];
  for (const [i,r] of rows.entries()) {
    const {action,pair,views:played,description,preference,confidence} = r;
    if (action !== order[i][0] || pair !== order[i][1] ||
        !Array.isArray(played) || !played.length || !played.every(v => views.includes(v)) ||
        typeof description !== "string" || !description.trim() || description.length>180 ||
        !["1","2","unsure"].includes(preference) || !["low","medium","high"].includes(confidence)) return null;
    responses.push({action,pair,views:played,description,preference,confidence});
  }
  return {list,responses};
}
function prepare() {
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return;
    try { pending = restore(raw); }
    catch { pending = null; }
    if (!pending) {
      sessionStorage.removeItem(key);
      warn("前回の一時保存を読み込めません。新しく開始できます。");
      return;
    }
    byId("fresh").hidden = true;
    byId("pending").hidden = false;
    byId("resume-info").textContent = "このタブに "+pending.responses.length+" / 12 組の回答があります。";
  } catch {
    byId("save-choice").hidden = true;
    byId("privacy").textContent = "このブラウザでは一時保存が使えません。再読み込みで回答は消えます。";
  }
}
function begin(saved) {
  remember = !!saved || byId("remember").checked;
  answers = saved ? saved.responses : [];
  trials = saved ? saved.list : schedule();
  pending = null;
  byId("private").hidden = byId("intro").hidden = true;
  byId("trial").hidden = byId("progress").hidden = byId("step").hidden = false;
  document.body.classList.add("testing");
  next();
}
byId("begin").onclick = () => begin(null);
byId("resume").onclick = () => begin(pending);
byId("discard").onclick = () => {
  if (!confirm("このタブに保存した回答を消しますか")) return;
  clearCheckpoint();
  byId("pending").hidden = true;
  byId("fresh").hidden = false;
};
byId("end").onclick = () => {
  if (!confirm("ここまでの回答を消して中止しますか")) return;
  closeTrial(); clearCheckpoint();
  answers = trials = null;
  byId("step").textContent = "視認テスト";
  byId("trial").hidden = byId("progress").hidden = byId("step").hidden = true;
  byId("intro").hidden = byId("fresh").hidden = false;
  byId("pending").hidden = true;
  document.body.classList.remove("testing");
  window.scrollTo(0,0);
};
byId("retry").onclick = () => {
  if (!trial) return;
  source.pause();
  byId("issue").hidden = true;
  byId("status").textContent = "読み込み中";
  byId("watch").textContent = "再生する";
  byId("watch").disabled = false;
  source.load();
};
byId("unknown").onclick = () => {
  byId("description").value = "不明";
  byId("description").setCustomValidity("");
};
byId("answer-link").onclick = () => {
  form.scrollIntoView({block:"start"});
  byId("description").focus({preventScroll:true});
};
document.addEventListener("visibilitychange",() => { if (document.hidden) source.pause(); });
prepare();
[...byId("angle").children].forEach((btn,i)=>btn.onclick=()=>setAngle(i));
byId("watch").onclick = async () => {
  if (!trial) return;
  if (!source.paused) { source.pause(); return; }
  byId("issue").hidden = true;
  try {
    if (source.ended) source.currentTime = 0;
    await source.play();
  } catch(e) {
    if (e.name !== "AbortError") byId("issue").hidden = false;
  }
};
source.onloadeddata = () => {
  if (!trial) return;
  draw();
  if (!source.paused) return;
  byId("watch").disabled = false;
  byId("status").textContent = "等速　/　30 fps";
  byId("watch").focus({preventScroll:true});
};
source.onerror = () => {
  if (!trial || !source.hasAttribute("src")) return;
  byId("issue").hidden = false;
  byId("watch").disabled = true;
  byId("status").textContent = "";
};
source.onseeked = draw;
source.onplay = () => {
  if (!trial) return;
  byId("watch").disabled = false;
  byId("watch").textContent = "一時停止";
  byId("submit").disabled = true;
  byId("answer-link").hidden = true;
  byId("status").textContent = "等速　/　30 fps";
  [...byId("angle").children].forEach(btn=>btn.disabled=true);
  cancelFrame();
  tick();
};
source.onpause = () => {
  byId("submit").disabled = false;
  cancelFrame();
  [...byId("angle").children].forEach(btn=>btn.disabled=false);
  if (trial && !source.ended) {
    byId("watch").disabled = false;
    byId("watch").textContent = "続きから";
    byId("answer-link").hidden = form.hidden;
  }
};
source.onended = () => {
  if (!trial) return;
  draw();
  watched.push(views[angle]);
  byId("watch").textContent = "もう一度";
  byId("watch").disabled = false;
  byId("status").textContent = "再生済み　"+watched.length+" 回";
  form.hidden = byId("answer-link").hidden = false;
};
byId("description").oninput = e => e.target.setCustomValidity("");
form.onsubmit = e => {
  e.preventDefault();
  if (!trial || !watched.length || !source.paused) return;
  const description = byId("description").value.trim();
  if (!description) {
    byId("description").setCustomValidity("動きの印象か「不明」を入力してください");
    byId("description").reportValidity();
    return;
  }
  const fields = new FormData(form);
  answers.push({action:trial.item.id, pair:trial.pair, views:[...watched], description,
    preference:fields.get("preference"), confidence:fields.get("confidence")});
  next();
};
