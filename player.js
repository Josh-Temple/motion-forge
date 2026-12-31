"use strict";
const el = id => document.getElementById(id);
const movie = el("frame").querySelector("video"), fps = 30;
const labels = ["実測", "A　初期案", "B　修正版"];
const angles = ["front","side","oblique"], tracks = ["r","a","b","all","ab"];
const views = ["正面","側面","斜め"];
const canvases = [...el("duo").querySelectorAll("canvas")].map(c => c.getContext("2d"));
const ordinary = /^https?:$/.test(location.protocol) && !window.clips;
const published = "https://josh-temple.github.io/motion-forge/";
const studio = document.querySelector('.top a[href*="studio.html"]');
const editor = studio.getAttribute("href");
const mobileTrack = () => matchMedia("(max-width:650px)").matches ? 2 : 3;
let index = 0, view = 2, track = mobileTrack(), grid = false;
let loader, objectURL, resume = false, raf, initialFrame = 0;
const number = n => String(n+1).padStart(2,"0");
const label = n => el("mask").checked ? "動作 "+number(n) : studies[n].name;
const pressed = (button,value) => button.setAttribute("aria-pressed",String(value));

const shortMenu = matchMedia("(max-height:520px) and (orientation:landscape)");
function optionLabel(i) {
  return (el("mask").checked || shortMenu.matches ? "" : number(i)+"　")+label(i);
}
shortMenu.addEventListener("change",() => {
  [...el("current").options].forEach((option,i) => option.text = optionLabel(i));
});
function names() {
  el("list").replaceChildren(); el("current").replaceChildren();
  studies.forEach((study,i) => {
    const b = document.createElement("button");
    b.innerHTML = '<span class="num">'+number(i)+'</span><span>'+label(i)+'</span><svg viewBox="0 0 24 24"><path d="m9 5 7 7-7 7"/></svg>';
    b.onclick = () => select(i);
    el("list").append(b);
    el("current").add(new Option(optionLabel(i),i));
  });
  heading();
}
function heading() {
  const item = studies[index], masked = el("mask").checked;
  el("title").textContent = label(index);
  el("count").textContent = number(index)+" / 10　 MOTION STUDY";
  el("stamp").textContent = "CMU "+item.take+"　/　"+item.seconds.toFixed(2)+" s　/　30 fps";
  el("source-label").textContent = "CMU "+item.take;
  el("current").value = index;
  [...el("list").children].forEach((b,i) => pressed(b,i===index));
  for (const id of ["observations","files","stamp","metrics","sequence","joins","elbows","swing",
                     "tripod","further","edit","share","source-label","blind"]) {
    el(id).hidden = masked;
  }
  el("bvh-row").hidden = !!window.clips;
  if (masked) {
    extras.forEach(v => v.pause());
    if (location.hash && ordinary) history.replaceState(null,"",location.pathname+location.search);
    el("address").value = "";
  }
  editorLink();
}
function editorLink() {
  const n = Number(el("seek").value);
  const suffix = "#motion="+studies[index].id+"&frame="+(2*n+1)+"&view="+angles[view];
  const href = el("mask").checked ? editor : editor+suffix;
  studio.setAttribute("href",href);
  el("edit").setAttribute("href",href);
}
function drawPair() {
  if (grid || track !== 4 || movie.readyState < 2) return;
  const w = movie.videoWidth / 3, h = movie.videoHeight / 3;
  canvases.forEach((ctx,i) => ctx.drawImage(movie,(1+i)*w,view*h,w,h,0,0,400,300));
}
function layout() {
  const single = !grid && track<3, pair = !grid && track===4;
  const frame = el("frame");
  frame.toggleAttribute("data-grid",grid);
  frame.toggleAttribute("data-single",single);
  frame.toggleAttribute("data-pair",pair);
  el("duo").hidden = !pair;
  el("labels").toggleAttribute("data-pair",pair);
  movie.style.left = single ? (-track*100)+"%" : "0";
  movie.style.top = grid || pair ? "0" : (-view*100)+"%";
  const names = single ? [labels[track]] : pair ? labels.slice(1) : labels;
  el("labels").innerHTML = names.map(n => "<span>"+n+"</span>").join("");
  el("legend").textContent = grid ? "上から 正面・側面・斜め" : "頭の棒は頭部の向き";
  for (const [id,selected] of [["angles",view],["tracks",track]]) {
    [...el(id).children].forEach((b,i) => pressed(b,!grid && selected === i));
  }
  pressed(el("grid"),grid);
  drawPair(); editorLink();
}

function share() {
  movie.pause(); drawTime();
  const frame = 1 + Number(el("seek").value);
  const query = new URLSearchParams({motion:studies[index].id,view:angles[view],
    track:tracks[track],frame,rate:String(Number(el("rate").value))});
  if (grid) query.set("grid","1");
  const base = ordinary ? location.origin+location.pathname : published;
  el("address").value = base+"#"+query;
  el("share-caption").textContent = label(index)+"　"+frame+" コマ目 ・ "+
    (grid ? "全視点" : views[view]+" / "+["実測","A","B","3 列","A/B"][track]);
  el("copied").textContent = ordinary ? "開くとこのコマで一時停止します。" : "共有先はオンライン版です。";
  el("native").hidden = !navigator.share;
  el("share-dialog").showModal();
}
el("share").onclick = share;
el("address").onclick = e => e.target.select();
el("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(el("address").value);
    el("copied").textContent = "リンクをコピーしました。";
  } catch {
    el("address").focus(); el("address").select();
    el("copied").textContent = "選択したリンクを手動でコピーしてください。";
  }
};
el("native").onclick = async () => {
  try {
    await navigator.share({title:"Motion Forge", url:el("address").value});
  } catch (e) {
    if (e.name !== "AbortError") el("copied").textContent = "リンクをコピーして共有できます。";
  }
};
function openLink() {
  // The action and media paths must always originate in the local catalogue.
  const params = new URLSearchParams(location.hash.slice(1));
  const i = studies.findIndex(item => item.id === params.get("motion"));
  if (i < 0 && loader) return;
  movie.pause(); resume = false; playlist(false);
  const angle = angles.indexOf(params.get("view")), choice = tracks.indexOf(params.get("track"));
  view = angle < 0 ? 2 : angle;
  track = choice < 0 ? mobileTrack() : choice;
  grid = params.get("grid")==="1";
  const rate = Number(params.get("rate"));
  el("rate").value = rate === 0.5 ? ".5" : rate === 0.25 ? ".25" : "1";
  const number = Number(params.get("frame"));
  select(Math.max(0,i), Number.isSafeInteger(number) && number>0 ? number-1 : 0);
}
function showEvents(item){
  const body=el("events");
  body.replaceChildren();
  item.events.forEach((row,k)=>{
    const tr=document.createElement("tr");
    const heading=document.createElement("th");
    heading.textContent=k?"足滑り":"角速度";
    heading.scope="row";
    tr.append(heading);
    row.forEach((event,j)=>{
      const cell=tr.insertCell();
      if(!event){cell.textContent="−";return}
      const button=document.createElement("button");
      button.disabled=true;
      const when=document.createElement("span");
      when.textContent=event.seconds.toFixed(2)+"s";
      button.append(event.joint,when);
      const speed=k?(event.value*100).toFixed(1)+" cm/s":Math.round(event.value)+" °/s";
      button.title=labels[j]+" "+event.joint+" "+speed;
      button.setAttribute("aria-label",button.title+"　"+when.textContent+" 付近に移動");
      button.onclick=()=>{
        if(el("seek").disabled)return;
        if(track<3 || (track===4 && !j))track=j;
        layout();seek(event.frame);
        el("frame").scrollIntoView({block:"center"});
        el("play").focus({preventScroll:true});
      };
      cell.append(button);
    });
    body.append(tr);
  });
}
function drawTime() {
  const s = studies[index].seconds;
  const now = Math.min(s,movie.currentTime||0);
  const max = Number(el("seek").max), n = Math.min(max,Math.floor(now*fps+.0001));
  el("clock").textContent = now.toFixed(2)+" / "+s.toFixed(2);
  el("seek").value = n;
  el("counter").textContent = (n+1)+" / "+(max+1)+" f";
  el("seek").setAttribute("aria-valuetext",(n+1)+" コマ目、全 "+(max+1)+" コマ");
  drawPair(); editorLink();
}
function pump() {
  cancelAnimationFrame(raf);
  drawTime();
  if (!movie.paused) raf = requestAnimationFrame(pump);
}
function playback() {
  el("play").setAttribute("aria-label",movie.paused?"再生":"一時停止");
  el("play").innerHTML = '<svg viewBox="0 0 24 24">'+(movie.paused?
    '<path fill="currentColor" d="M7 4v16l12-8z"/>' : '<path stroke-width="4" d="M8 5v14M16 5v14"/>')+'</svg>';
}
function failed() {
  el("error").hidden = false;
  el("loading").hidden = true;
  resume = false;
}
function start() {
  const request = loader;
  movie.play().catch(e => { if (e.name !== "AbortError" && request === loader) failed(); });
}
function playlist(enabled) {
  el("playlist").checked = enabled;
  if (enabled) {
    movie.loop = false;
    pressed(el("repeat"),false);
  }
}
// Use a seekable Blob over HTTP, including simple servers without Range responses.
async function select(i, position=0) {
  resume = resume || !movie.paused;
  loader?.abort();
  const request = loader = new AbortController();
  index = (i+studies.length)%studies.length;
  const item = studies[index];
  movie.pause();
  movie.removeAttribute("src");
  movie.load();
  el("error").hidden = true;
  el("loading").hidden = false;
  const file = "media/"+item.id+".mp4";
  let src = window.clips?.[item.id] || file;
  el("movie").href = src;
  el("play").disabled = el("share").disabled = el("seek").disabled = true;
  el("back").disabled = el("forward").disabled = true;
  if (objectURL) { URL.revokeObjectURL(objectURL); objectURL = null; }
  el("movie").download = item.id+".mp4";
  el("bvh").href = document.body.dataset.assets+item.id+".bvh";
  el("bvh").download = item.id+".bvh";
  el("seek").max = Math.round(item.seconds*fps)-1;
  initialFrame = Math.min(position, Number(el("seek").max));
  el("notes").innerHTML = "<strong>"+item.notes[0]+"</strong><p>"+item.notes[1]+"</p><div class='stamp'>CMU "+item.take+"　/　frames "+item.first+"–"+item.last+"</div>";
  const metrics = ["ルートの水平距離 (m)","ルートの上下幅 (cm)","最大膝屈曲 (°)","最大角速度 (°/s)","推定足滑り (cm/s)"];
  el("values").innerHTML = metrics.map((m,j) => "<tr><th>"+m+"</th>"+item.stats.map(row =>
    "<td>"+(row[j]*[1,100,1,1,100][j]).toFixed([2,1,1,0,2][j])+"</td>").join("")+"</tr>").join("");
  showEvents(item); heading(); layout(); drawTime(); playback();
  if (ordinary) {
    try {
      const response = await fetch(file,{signal:request.signal});
      if (!response.ok) throw new Error("missing media");
      const blob = await response.blob();
      if (request.signal.aborted) return;
      src = objectURL = URL.createObjectURL(blob);
    } catch {
      if (request.signal.aborted) return;
      // Allow direct media playback where fetch is unavailable.
    }
  }
  movie.src = src;
  movie.load();
  movie.playbackRate = Number(el("rate").value);
  el("play").disabled = false;
  if (resume) start();
  resume = false;
}
function seek(n) {
  if (el("seek").disabled) return;
  movie.pause();
  const k = Math.min(Number(el("seek").max), Math.max(0,n));
  movie.currentTime = (k+.001)/fps;
  drawTime();
}
const step = by => seek(Number(el("seek").value)+by);
el("play").onclick = () => movie.paused ? start() : movie.pause();
el("frame").onclick = () => el("play").click();
el("next").onclick = () => select(index+1);
el("previous").onclick = () => select(index-1);
el("current").onchange = e => select(Number(e.target.value));
el("mask").onchange = names;
el("angles").querySelectorAll("button").forEach((b,i) => b.onclick = () => { grid=false; view=i; layout(); });
el("tracks").querySelectorAll("button").forEach((b,i) => b.onclick = () => { grid=false; track=i; layout(); });
el("grid").onclick = () => { grid=!grid; layout(); };
el("forward").onclick = () => step(1);
el("back").onclick = () => step(-1);
el("repeat").onclick = () => {
  playlist(false);
  movie.loop = !movie.loop;
  pressed(el("repeat"),movie.loop);
};
el("playlist").onchange = e => {
  playlist(e.target.checked);
  if (e.target.checked) {
    if (el("play").disabled) resume = true;
    else start();
  }
};
el("rate").onchange = e => movie.playbackRate = Number(e.target.value);
el("seek").oninput = e => seek(Number(e.target.value));
el("retry").onclick = () => select(index, Number(el("seek").value));
document.addEventListener("keydown", e => {
  if (e.ctrlKey || e.metaKey || e.altKey || el("share-dialog").open ||
      e.target.closest("input,select,textarea,summary,a,dialog,video,[contenteditable],details")) return;
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    const by = e.key === "ArrowLeft" ? -1 : 1;
    if (e.shiftKey) select(index+by);
    else step(by);
  } else if (e.code === "Space" && !e.target.closest("button")) {
    if (!e.repeat) el("play").click();
  } else if (/^[1-5]$/.test(e.key)) {
    el("tracks").children[Number(e.key)-1].click();
  } else return;
  e.preventDefault();
});
const extras = [el("sample"),el("arms"),el("legs"),el("stitched"),el("knees")];
movie.onplay=()=>{extras.forEach(v=>v.pause());playback();pump()};
function comparison(id, video) {
  const section=el(id);
  const retry = document.createElement("button");
  retry.hidden = true;
  retry.className = "primary";
  retry.textContent = "読み込めませんでした。再試行";
  retry.onclick = () => {
    retry.hidden = true;
    video.removeAttribute("src");
    delete video.dataset.loading;
    section.ontoggle();
  };
  video.after(retry);
  video.onerror = () => {
    if (video.hasAttribute("src")) retry.hidden = false;
  };
  video.onplay=()=>{
    resume=false;
    movie.pause();
    extras.forEach(v=>{if(v!==video)v.pause()});
  };
  section.ontoggle=async ()=>{
    if(!section.open){video.pause();return}
    resume=false;
    movie.pause();
    if(video.hasAttribute("src")||video.dataset.loading)return;
    video.dataset.loading="true";
    const file="media/"+id+".mp4";
    let src=window.clips?.[id]||file;
    if(!window.clips && /^https?:$/.test(location.protocol)){
      try{
        const response=await fetch(file);
        if(response.ok)src=URL.createObjectURL(await response.blob());
      }catch(e){ /* fall back to direct source */ }
    }
    video.src=src;
    el("download-"+video.id).href=src;
    video.load();
  };
}
comparison("sequence",el("sample"));
comparison("elbows",el("arms"));
comparison("tripod",el("legs"));
comparison("joins",el("stitched"));
const knees=el("knees");
comparison("swing",knees);
const cases=studies.filter(item=>item.swing);
const peaks=[...el("peaks").children];
function kneeDetail(index) {
  peaks.forEach((b,i)=>pressed(b,i===index));
  el("closeup").hidden=index<0;
  if(index<0)return;
  const item=cases[index],d=item.swing,left=d.joint==="LeftLeg";
  el("knee-offset").textContent=(left?"左":"右")+"膝の位置差　"+d.offset_mm.toFixed(2)+" mm（3次元）";
  el("closeup").querySelectorAll("svg").forEach((svg,i)=>{
    const points=d.side_mm[i],circle=svg.querySelector("circle");
    svg.style.color=left?"#008377":"#485a78";
    svg.querySelector("polyline").setAttribute("points",points.map(p=>p.join(",")).join(" "));
    circle.setAttribute("cx",points[1][0]);
    circle.setAttribute("cy",points[1][1]);
  });
}
peaks.forEach((button,i)=>button.onclick=()=>{
  knees.pause();
  knees.currentTime=cases[i].swing.frame/60;
  kneeDetail(i);
});
let kneeRaf;
function kneeTime(){
  cancelAnimationFrame(kneeRaf);
  const n=Math.min(119,Math.floor(knees.currentTime*60+.0001));
  el("knee-seek").value=n;
  el("knee-frame").textContent=String(n+1).padStart(3,"0")+" / 120";
  if(!knees.paused)kneeRaf=requestAnimationFrame(kneeTime);
}
function kneePause(){
  el("knee-play").textContent="再生";
  kneeTime();
  const n=Number(el("knee-seek").value);
  kneeDetail(knees.paused?cases.findIndex(c=>c.swing.frame===n):-1);
}
knees.onloadedmetadata=()=>{
  knees.controls=false;
  el("knee-controls").hidden=false;
  peaks.forEach(b=>b.disabled=false);
};
el("knee-play").onclick=()=>{
  if(!knees.paused){knees.pause();return}
  knees.play().catch(e=>{if(e.name!=="AbortError")knees.controls=true});
};
el("knee-seek").oninput=e=>{
  knees.pause();
  knees.currentTime=Number(e.target.value)/60;
};
knees.addEventListener("play",()=>{
  el("knee-play").textContent="一時停止";
  kneeDetail(-1);
  kneeTime();
});
knees.onpause=kneePause;
knees.onseeked=()=>{if(knees.paused)kneePause()};
movie.onpause = () => { playback(); drawTime(); };
movie.onseeked = drawTime;
movie.onerror = () => { if (movie.hasAttribute("src")) failed(); };
movie.onended = () => {
  if (!el("playlist").checked) return;
  if (index+1 === studies.length) { playlist(false); return; }
  resume = true;
  select(index+1);
};
movie.onloadedmetadata = () => {
  if (initialFrame) movie.currentTime = (initialFrame+.001)/fps;
  initialFrame = 0;
};
movie.onloadeddata = () => {
  el("loading").hidden = true;
  el("events").querySelectorAll("button").forEach(b => b.disabled=false);
  el("seek").disabled = el("share").disabled = el("back").disabled = el("forward").disabled = false;
  movie.playbackRate = Number(el("rate").value);
  drawTime();
};
if (document.body.hasAttribute("data-published")) {
  document.querySelectorAll(".published").forEach(node => node.hidden = false);
}
el("edit-sequence").setAttribute("href",editor+"#motion=sequence");
function openExample() {
  const section = document.querySelectorAll("details");
  const target = [...section].find(s => s.id && "#"+s.id === location.hash);
  if (target && !target.hidden) {
    target.open = true;
    target.scrollIntoView({block:"start"});
  }
}
window.addEventListener("hashchange", () => { openLink(); openExample(); });
names(); openLink(); openExample();
