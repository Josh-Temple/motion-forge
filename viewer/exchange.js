"use strict";

// Local motion-forge/1 interchange. No URLs, DOM operations or external libraries.
// Keep input JSON in its original joint order. Only BVH output needs Euler angles.
const Forge = (() => {
  const version = "motion-forge/1";
  const space = {handedness:"right",up:"+Y",forward:"+Z",length:"m",rotation:"xyzw"};
  const maxBytes = 24 * 1024 * 1024;
  const identity = () => [0,0,0,1];
  const object = x => x !== null && typeof x === "object" && !Array.isArray(x);
  const exact = (x,keys) => object(x) && Object.keys(x).length===keys.length && keys.every(k=>Object.hasOwn(x,k));
  const vector = (v,n) => Array.isArray(v) && v.length===n && v.every(x=>Number.isFinite(x) && Math.abs(x)<=1e9);
  function check(test,message) {
    if (!test) throw new Error(message);
  }
  function metadata(value,depth=0) {
    if (value===null || typeof value!=="object") {
      if (typeof value==="number") check(Number.isFinite(value) &&
        (!Number.isInteger(value) || Number.isSafeInteger(value)), "出典または履歴の数値が扱える範囲を超えています。");
      return;
    }
    check(depth<=40,"出典または履歴の入れ子が深すぎます。");
    for (const entry of Object.values(value)) metadata(entry,depth+1);
  }
  function rotation(q,end) {
    const n = vector(q,4) ? Math.hypot(...q) : 0;
    check(Math.abs(n-1)<=1e-4,"局所回転と基準回転には単位四元数 xyzw を指定してください。");
    if (end) {
      check(q.slice(0,3).every(v=>Math.abs(v)<=1e-8),"末端に回転は指定できません。");
      return identity();
    }
    return q.map(x=>x/n);
  }
  function intervals(mask) {
    const result = [];
    let start = null;
    for (let i=0; i<=mask.length; i++) {
      if (mask[i] && start===null) start=i;
      if (!mask[i] && start!==null) { result.push([start,i]); start=null; }
    }
    return result;
  }
  function decode(text) {
    check(text.length<=maxBytes,"24 MiB 以下の共通 JSON を選んでください。");
    let doc;
    try { doc=JSON.parse(text); }
    catch { throw new Error("JSON の構文を確認してください。"); }
    check(doc?.version!=="motion-forge-plan/1","制作計画だけでは再生できません。編集した動作の JSON か BVH を開いてください。");
    check(doc?.version!=="motion-forge-check/1","検査レポートには動作が入っていません。編集した動作の JSON か BVH を開いてください。");
    check(exact(doc,["version","space","rig","fps","local","translations","contacts","sources","meta"]) &&
      doc.version===version,"動作と骨格が入った motion-forge/1 の JSON を選んでください。");
    check(exact(doc.space,Object.keys(space)) && Object.keys(space).every(k=>doc.space[k]===space[k]),
      "右手系・Y 上・正面 +Z・m・xyzw の共通座標が必要です。");
    const {rig,fps,local,translations,contacts,sources,meta} = doc;
    check(exact(rig,["names","parents","offsets","rest","ends"]) && Object.values(rig).every(Array.isArray),
      "骨格の名前、親、位置、基準姿勢、末端を確認してください。");
    const {names,parents,offsets,rest,ends} = rig;
    const j = names.length, f = local?.length;
    check(j>=1 && j<=256 && Array.isArray(local) && f>=1 && f<=24000 && f*j<=180000,
      "256 関節、24,000 コマ、関節数 × コマ数 18 万までです。");
    check(Number.isFinite(fps) && 1/fps>=1e-5 && 1/fps<=60,"JSON の fps を確認してください。");
    check(names.every(n=>typeof n==="string" && n.trim() && n.length<=512) && new Set(names).size===j,
      "関節名に重複、欠落、または長すぎる名前があります。");
    const indices = new Map(names.map((n,i)=>[n,i]));
    const tips = new Set(ends);
    check(parents.length===j && parents.every((p,i)=>Number.isInteger(p) && (i ? p>=0 && p<i : p===-1)) &&
      tips.size===ends.length && ends.every(n=>indices.get(n)>0 && !parents.includes(indices.get(n))),
      "親は子の前に置き、根は 1 つ、末端は子を持たない点にしてください。");
    check(offsets.length===j && offsets.every(v=>vector(v,3)) && rest.length===j,"骨格の基準姿勢が不正です。");
    const joints = names.map((name,i)=>{
      const end = tips.has(name);
      rest[i]=rotation(rest[i],end);
      return {name,parent:parents[i],offset:offsets[i],end};
    });
    check(Array.isArray(translations) && translations.length===f,"回転と位置のコマ数が異なります。");
    for (let k=0; k<f; k++) {
      const t = translations[k], q = local[k];
      check(Array.isArray(t) && Array.isArray(q) && t.length===j && q.length===j,
        (k+1)+" コマ目の関節数が骨格と異なります。");
      for (let i=0; i<j; i++) {
        check(vector(t[i],3) && (!joints[i].end || !t[i].some(Boolean)),(k+1)+" コマ目の平行移動が不正です。");
        q[i]=rotation(q[i],joints[i].end);
      }
    }
    check(object(contacts) && Object.entries(contacts).every(([name,m])=>indices.has(name) &&
      Array.isArray(m) && m.length===f && m.every(v=>typeof v==="boolean")),
      "接地は骨格にある部位ごとに、全コマ分の true / false が必要です。");
    check(Array.isArray(sources) && sources.every(s=>object(s) && typeof s.id==="string" && s.id) &&
      object(meta) && (!Object.hasOwn(meta,"history") || Array.isArray(meta.history)),
      "出典の id、メタデータ、編集履歴の形式を確認してください。");
    metadata(sources); metadata(meta);
    const tracks = Object.fromEntries(Object.entries(contacts).map(([name,mask])=>[name,intervals(mask)]));
    return {doc,joints,rows:local,dt:1/fps,reflection:BVH.mirrorMap(joints,indices),sheet:{frames:f,tracks}};
  }
  async function read(file) {
    const json = /\.json$/i.test(file.name);
    check(file.size<=(json ? maxBytes : BVH.maxBytes),
      json ? "24 MiB 以下の共通 JSON を選んでください。" : "4 MiB 以下の BVH を選んでください。");
    const text = await file.text();
    return json ? decode(text) : BVH.decode(text);
  }

  function mul([a,b,c,d],[x,y,z,w]) {
    return [d*x+a*w+b*z-c*y,d*y-a*z+b*w+c*x,d*z+a*y-b*x+c*w,d*w-a*x-b*y-c*z];
  }
  function rotate([x,y,z,w],[a,b,c]) {
    const u=2*(y*c-z*b), v=2*(z*a-x*c), t=2*(x*b-y*a);
    return [a+w*u+y*t-z*v,b+w*v+z*u-x*t,c+w*t+x*v-y*u];
  }
  // F = diag(-1,1,1). Mirror the full parent-local transform, then factor
  // out the destination rest pose. The two rest rotations need not be equal.
  function pose(clip,k,mirror) {
    const {rig,local,translations} = clip.doc;
    if (!mirror) return {q:local[k],t:translations[k]};
    const q=[], t=[];
    for (const [i,s] of clip.reflection.entries()) {
      const v = translations[k][s];
      t.push([-v[0],v[1],v[2]]);
      const [a,b,c,d] = rig.rest[i];
      const [x,y,z,w] = mul(rig.rest[s],local[k][s]);
      q.push(rotation(mul([-a,-b,-c,d],[x,-y,-z,w]),clip.joints[i].end));
    }
    return {q,t};
  }
  function fk(rig,{q,t},guide) {
    const world=[], points=new Float64Array(3*rig.names.length);
    for (const [i,p] of rig.parents.entries()) {
      const r = mul(rig.rest[i],q[i]);
      world.push(i ? mul(world[p],r) : r);
      const v = rig.offsets[i].map((x,d)=>x+t[i][d]);
      const delta = i ? rotate(world[p],v) : v;
      for (let d=0; d<3; d++) points[3*i+d] = (i ? points[3*p+d] : 0) + delta[d];
    }
    if (guide) {
      const [head,tip]=guide;
      const face=[0,1,2].map(d=>.41*points[3*head+d]+.59*points[3*tip+d]);
      const offset=rotate(world[head],[0,0,.65*Math.hypot(...rig.offsets[tip])]);
      points.front=[face,face.map((v,d)=>v+offset[d])];
    }
    return points;
  }
  function evaluate(clip,mirror) {
    if (!clip.doc) return clip.rows.map(row=>BVH.fk(clip.joints,mirror ? BVH.reflect(clip,row) : row));
    return clip.rows.map((_,k)=>fk(clip.doc.rig,pose(clip,k,mirror)));
  }
  function fromBvh(clip,k,mirror,scale) {
    const row = mirror ? BVH.reflect(clip,clip.rows[k]) : clip.rows[k];
    const q=[],t=[];
    for (const {base,channels} of clip.joints) {
      let r=identity();
      const v=[0,0,0];
      for (const [i,ch] of channels.entries()) {
        const a="XYZ".indexOf(ch[0]), x=row[base+i];
        // A position following a rotation moves along the already rotated axis.
        if (ch.endsWith("position")) {
          const axis=[0,0,0];
          axis[a]=x*scale;
          const u=rotate(r,axis);
          for (let d=0; d<3; d++) v[d]+=u[d];
        } else {
          const half=x*Math.PI/360;
          const delta=[0,0,0,Math.cos(half)];
          delta[a]=Math.sin(half);
          r=mul(r,delta);
        }
      }
      check(vector(v,3),"JSON の平行移動が範囲外です。");
      q.push(rotation(r,false)); t.push(v);
    }
    return {q,t};
  }

  // Rotations always refer to the unmirrored input, before the time selection.
  // Protect labelled descendants, including End Sites with BVH transport names.
  function rotationPlan(clip,items=[],sheet=clip.sheet) {
    check(Array.isArray(items) && items.length<=12,"1 つの素材に加えられる回転は 12 件までです。");
    if (!items.length) return [];
    const {joints,rows}=clip;
    const index=new Map(joints.map((j,i)=>[j.name,i]));
    if (sheet) check(sheet.frames===rows.length && sheet.tracks,"支持区間の長さを確認してください。");
    return items.map(item=>{
      check(object(item),"回転の指定が不正です。");
      const {joint,axis,degrees,start,peak,stop,curve="quintic"}=item;
      const target=index.get(joint);
      check(target!==undefined && !joints[target].end,"回転する関節を確認してください。");
      check(["X","Y","Z"].includes(axis) && curve==="quintic","局所軸 X・Y・Z を指定してください。");
      check(Number.isInteger(degrees) && degrees!==0 && Math.abs(degrees)<=90,"角度は 0° を除く −90〜90° の整数で指定してください。");
      check([start,peak,stop].every(Number.isSafeInteger) && start>=0 && start<peak &&
        peak<stop-1 && stop<=rows.length,"頂点は開始と終了の間に置いてください。");
      for (const [name,intervals] of Object.entries(sheet?.tracks ?? {})) {
        const i=index.get(name);
        check(i!==undefined,"支持部位に対応する関節が見つかりません。");
        for (let p=joints[i].parent;p>=0;p=joints[p].parent) {
          if (p!==target) continue;
          const hit=intervals.find(([a,b])=>a<stop-1 && start+1<b);
          if (hit) throw new Error(name+" が "+(Math.max(start+1,hit[0])+1)+
            " コマ目に支持中です。区間を短くするか、別の関節を選んでください。");
          break;
        }
      }
      return {joint,axis,degrees,start,peak,stop,curve};
    });
  }
  function compile(clip,plan,mirror) {
    return plan.map(({joint,axis,degrees,start,peak,stop})=>{
      const i=clip.joints.findIndex(j=>j.name===(mirror ? BVH.pair(joint) : joint));
      const d="XYZ".indexOf(axis);
      // F R F for F = diag(-1,1,1) leaves X rotations alone and negates Y/Z.
      return {i,d,half:degrees*(mirror && d!==0 ? -1 : 1)*Math.PI/360,start,peak,end:stop-1};
    });
  }
  function framePose(clip,k,mirror,scale,compiled) {
    const source=clip.doc ? pose(clip,k,mirror) : fromBvh(clip,k,mirror,scale);
    if (!compiled.length) return source;
    const q=source.q.slice();
    for (const {i,d,half,start,peak,end} of compiled) {
      if (k<=start || k>=end) continue;
      const u=k<=peak ? (k-start)/(peak-start) : (end-k)/(end-peak);
      const a=half*u*u*u*(10+u*(-15+6*u));
      const delta=[0,0,0,Math.cos(a)];
      delta[d]=Math.sin(a);
      q[i]=rotation(mul(q[i],delta),false);
    }
    return {q,t:source.t};
  }
  // Render directly in the input units. This path does not require a metric
  // conversion, even for mixed position and rotation channels in a local BVH.
  function preview(clip,mirror,items=[],sheet=clip.sheet,at=null) {
    const plan=rotationPlan(clip,items,sheet);
    check(!mirror || clip.reflection,"この骨格は左右反転できません。");
    const compiled=compile(clip,plan,mirror);
    const {joints}=clip;
    const head=joints.findIndex(j=>j.name==="Head" && !j.end);
    const top=joints.findIndex(j=>j.end && j.parent===head && j.name==="Head__end");
    const guide=head>=0 && top>=0 ? [head,top] : null;
    if (!clip.doc && !compiled.length && at===null)
      return clip.rows.map(row=>BVH.fk(joints,mirror ? BVH.reflect(clip,row) : row,guide));
    if (!guide && !compiled.length && at===null) return evaluate(clip,mirror);
    const rig=clip.doc?.rig ?? {
      names:joints.map(j=>j.name),parents:joints.map(j=>j.parent),
      offsets:joints.map(j=>j.offset),rest:joints.map(identity)
    };
    const sample=k=>fk(rig,framePose(clip,k,mirror,1,compiled),guide);
    if (at!==null) {
      check(Number.isInteger(at) && at>=0 && at<clip.rows.length,"素材のコマ番号を確認してください。");
      return [sample(at)];
    }
    return clip.rows.map((_,k)=>sample(k));
  }

  // The caller supplies provenance for authored BVHs. A local filename never
  // enters the exported JSON. Masks follow frame indices, including reversed cuts.
  function edited(clip,edits,origin={}) {
    BVH.interval(clip,edits);
    const {first,last,reverse,mirror,speed} = edits;
    const {sheet,scale,assets=[],join} = origin;
    const source = clip.doc;
    check(source || [1,0.01,0.001].includes(scale),"共通 JSON への変換には元の BVH の長さの単位を指定してください。");
    const plan=rotationPlan(clip,edits.rotations,clip.sheet ?? sheet);
    const compiled=compile(clip,plan,mirror);
    const alias = name => sheet?.aliases && Object.hasOwn(sheet.aliases,name) ? sheet.aliases[name] : name;
    const rig = source?.rig ?? {
      names:clip.joints.map(j=>alias(j.name)),parents:clip.joints.map(j=>j.parent),
      offsets:clip.joints.map(j=>j.offset.map(x=>x*scale)),rest:clip.joints.map(identity),
      ends:clip.joints.filter(j=>j.end).map(j=>alias(j.name))
    };
    const sources = source?.sources ?? (assets.length ? assets.flatMap(a=>a.sources) :
      [{id:"local/bvh",kind:"unregistered"}]);
    const before = source?.fps ?? (assets.length ? 60 : 1/clip.dt);
    const record = {
      operation:"studio",input:source ? version : "bvh",input_fps:before,
      start:first,stop:last+1,mirror,reverse,speed,contacts:"index mapping only"
    };
    if (plan.length) record.rotations_before_edits=plan;
    if (!source) {
      record.metres_per_unit=scale;
      record.axes="right-handed Y-up +Z-forward";
    }
    if (assets.length) {
      check(sheet?.frames===clip.rows.length && sheet.tracks,"接地計画の長さを確認してください。");
      record.assets=assets.map(({path,sha256,revision})=>({path,sha256,revision}));
      if (join) record.join_before_edits=join;
    }
    const meta = {...(source?.meta ?? {contacts:assets.length ? "planned support" : "unknown"})};
    meta.history=[...(meta.history ?? []),record];
    const local=[], translations=[];
    const frames = Array.from({length:last-first+1},(_,i)=>reverse ? last-i : first+i);
    for (const k of frames) {
      const {q,t}=framePose(clip,k,mirror,scale,compiled);
      local.push(q); translations.push(t);
    }
    let masks = source?.contacts;
    if (!masks) {
      masks=Object.fromEntries(Object.entries(sheet?.tracks ?? {}).map(([name,ranges])=>{
        const values = new Array(clip.rows.length).fill(false);
        for (const [a,b] of ranges) values.fill(true,a,b);
        return [alias(name),values];
      }));
    }
    const contacts=Object.fromEntries(Object.entries(masks).map(([name,values])=>
      [mirror ? BVH.pair(name) : name,frames.map(k=>values[k])]));
    return {version,space,rig,fps:before*speed,local,translations,contacts,sources,meta};
  }
  function json(clip,edits,origin) {
    const data=JSON.stringify(edited(clip,edits,origin))+"\n";
    check(new Blob([data]).size<=maxBytes,"JSON が 24 MiB を超えます。範囲を短くして保存してください。");
    return data;
  }

  // For intrinsic ZXY the pairs (w+x,z+y) and (w-x,z-y) have phases
  // (Z+Y)/2 and (Z-Y)/2. At lock one pair vanishes. Keep the previous Y.
  function zxy([x,y,z,w],previous) {
    const a=Math.hypot(w+x,z+y), b=Math.hypot(w-x,z-y);
    const plus=Math.atan2(z+y,w+x), minus=Math.atan2(z-y,w-x);
    const middle=2*Math.atan2(a-b,a+b);
    let first=plus+minus, last=plus-minus;
    if (Math.min(a,b)<1e-13) {
      last=previous?.[2] ?? 0;
      first=a<b ? 2*minus+last : 2*plus-last;
    }
    const near = v=>v.map((r,i)=>r+2*Math.PI*Math.round(((previous?.[i] ?? 0)-r)/(2*Math.PI)));
    const main=near([first,middle,last]);
    if (!previous) return main;
    const other=near([first+Math.PI,Math.PI-middle,last+Math.PI]);
    const delta=v=>v.reduce((sum,x,i)=>sum+(x-previous[i])**2,0);
    return delta(main)<=delta(other) ? main : other;
  }
  function bvh(clip,edits,origin={}) {
    if (!clip.doc && (edits.rotations===undefined ||
      (Array.isArray(edits.rotations) && !edits.rotations.length))) return BVH.encode(clip,edits);
    // Re-bake arbitrary local rotations in ZXY order. Never rescale BVH-to-BVH.
    const {rig,fps,local,translations}=edited(clip,edits,{...origin,scale:1});
    const lines=["HIERARCHY"], order=[], children=rig.names.map(()=>[]);
    for (let i=1; i<rig.parents.length; i++) children[rig.parents[i]].push(i);
    function emit(i,pad) {
      const name=rig.names[i], end=clip.joints[i].end;
      check(end || (name.length<=256 && !/[{}\x00-\x1f\x7f]/.test(name) &&
        name.split(/\s+/).join(" ")===name && name.trim()===name),
        "BVH に書けない関節名があります。JSON 形式で保存してください。");
      const next=pad+"  ";
      lines.push(pad+(end ? "End Site" : (i ? "JOINT " : "ROOT ")+name),
        pad+"{",next+"OFFSET "+rig.offsets[i].join(" "));
      if (!end) {
        const moves=i===0 || translations.some(row=>row[i].some(Boolean));
        lines.push(next+"CHANNELS "+(moves ? "6 Xposition Yposition Zposition " : "3 ")+"Zrotation Xrotation Yrotation");
        order.push({i,moves});
        for (const child of children[i]) emit(child,next);
      }
      lines.push(pad+"}");
    }
    emit(0,"");
    lines.push("MOTION","Frames: "+local.length,"Frame Time: "+1/fps);
    for (const [k,q] of local.entries()) {
      const row=[];
      for (const item of order) {
        const i=item.i;
        if (item.moves) row.push(...translations[k][i]);
        item.last=zxy(mul(rig.rest[i],q[i]),item.last);
        row.push(...item.last.map(x=>x*180/Math.PI));
      }
      lines.push(row.join(" "));
    }
    return lines.join("\n")+"\n";
  }
  return Object.freeze({read,decode,evaluate,rotationPlan,preview,edited,fk,json,bvh});
})();
