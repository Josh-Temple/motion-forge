"use strict";

// Reconstruct a reviewed result from the two bundled source clips. No arbitrary
// filenames or local files are accepted, and the decoded source rows stay immutable.
const Stitch = (() => {
  const cache = new Map();
  const names = new Set(studies.map(item => item.id));
  const revision = document.body.dataset.revision;
  const version = revision ? "?v="+revision.slice(0,12) : "";

  async function get(path, signal, parse) {
    if (cache.has(path)) return cache.get(path);
    const response = await fetch(path+version, {signal});
    if (!response.ok) throw new Error("読み込みに失敗しました。");
    const data = parse(await response.text());
    if (!signal.aborted) cache.set(path, data);
    return data;
  }
  async function original(key, signal) {
    if (!Object.hasOwn(planned,key)) throw new Error("未収録の素材です。");
    if (window.libraryBVH) {
      if (!cache.has(key)) cache.set(key,BVH.decode(window.libraryBVH[key]));
      return cache.get(key);
    }
    return get(document.body.dataset.assets+key+".bvh",signal,BVH.decode);
  }
  function apply(a, b, data) {
    const count = data.overlap;
    if (a.header !== b.header || Math.abs(a.dt*60-1)>1e-9 || a.dt!==b.dt ||
        !Number.isInteger(count) || count<3 || count>Math.min(a.rows.length,b.rows.length)/3) {
      throw new Error("接続に必要な骨格・FPS・重複長を確認してください。");
    }
    const rows = a.rows.slice(0,-count).concat(b.rows).map(row=>row.slice());
    if (rows.length !== data.frames) throw new Error("素材の長さが一致しません。");
    for (const [channel,start,values] of data.patch) {
      if (!Number.isInteger(channel) || !Number.isInteger(start) || channel < 0 ||
          channel >= rows[0].length || start<0 || start+values.length>rows.length) {
        throw new Error("接続データの範囲が正しくありません。");
      }
      values.forEach((value,offset) => {
        if (!Number.isSafeInteger(value)) throw new Error("接続データの数値を確認してください。");
        rows[start+offset][channel] = value / 100000000;
      });
    }
    return {...a,rows};
  }
  async function assemble(first, second, method, signal) {
    if (!names.has(first) || !names.has(second) || first===second) {
      throw new Error("異なる 2 つの自作動作を選んでください。");
    }
    const [a,b,bank] = await Promise.all([
      original(first,signal),original(second,signal),
      window.pairData?.[first] || get("pairs/"+first+".json",signal,JSON.parse)
    ]);
    const {trials,variants} = bank[second];
    const chosen = variants.length===2 && method!=="fixed" ? 1 : 0;
    const data = variants[chosen];
    const clip = apply(a,b,data);
    const other = variants.length===2 ? apply(a,b,variants[1-chosen]) : null;
    return {
      first,second,trials,variants,data,clip,other,
      start:a.rows.length-data.overlap,stop:a.rows.length,
      method:method==="fixed" && other ? "fixed" : "auto",
    };
  }
  function recipe(pair) {
    return {
      version:"motion-forge-plan/1", fps:60,
      overlap_s:pair.method==="fixed" ? 0.3 : "auto",
      steps:[{action:pair.first},{action:pair.second}]
    };
  }
  function preview(pair) {
    // Always inspect unedited poses at a common absolute time. Cuts, mirror, speed
    // and reverse are specific to each exported take and cannot be mixed here.
    const clips = pair.method==="fixed" ? [pair.clip,pair.other] : [pair.other,pair.clip];
    const start = pair.stop - Math.max(...pair.variants.map(v=>v.overlap));
    return {
      first:Math.max(0,start-30),
      last:Math.min(...clips.map(c=>c.rows.length), pair.stop+30)-1,
      start,speed:1,reverse:false,
      shots:clips.map(c=>c.rows.map(row=>BVH.fk(c.joints,row))),
      markers:pair.variants.map(v=>pair.clip.joints.findIndex(j=>j.name===v.joint))
    };
  }
  return Object.freeze({original,assemble,recipe,preview});
})();
