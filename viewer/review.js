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
  form.hidden = true;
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

byId("begin").onclick = () => {
  answers = [];
  trials = schedule();
  byId("intro").hidden = true;
  byId("trial").hidden = byId("progress").hidden = false;
  next();
};
byId("end").onclick = () => {
  if (!confirm("ここまでの回答を消して中止しますか")) return;
  closeTrial();
  answers = trials = null;
  byId("step").textContent = "視認テスト";
  byId("trial").hidden = byId("progress").hidden = true;
  byId("intro").hidden = false;
};
[...byId("angle").children].forEach((btn,i)=>btn.onclick=()=>setAngle(i));
byId("watch").onclick = async () => {
  if (!trial || !source.paused) return;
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
  byId("status").textContent = "";
};
source.onplay = () => {
  if (!trial) return;
  byId("watch").disabled = true;
  byId("watch").textContent = "再生中";
  byId("submit").disabled = true;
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
  }
};
source.onended = () => {
  if (!trial) return;
  draw();
  watched.push(views[angle]);
  byId("watch").textContent = "もう一度";
  byId("watch").disabled = false;
  byId("status").textContent = "再生済み　"+watched.length+" 回";
  form.hidden = false;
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
