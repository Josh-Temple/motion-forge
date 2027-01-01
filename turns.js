"use strict";

// Reproducible, source-relative turns. The two hand-authored studies in
// examples/posture.json are embedded so a portable copy needs no fetch.
const Turns = (() => {
  const presets={
    notice_turn:[
      ["Chest","Y",25,19,55,92],["Neck","Y",10,19,55,92],["Head","Y",10,19,55,92]
    ],
    sit_rise:[
      ["Spine","X",22,10,46,83],["Neck","X",-6,10,46,83],["Head","X",-6,10,46,83],
      ["Spine","X",22,110,146,183],["Neck","X",-6,110,146,183],["Head","X",-6,110,146,183],
      ["LeftArm","Z",4,38,68,99],["RightArm","Z",-4,38,68,99],
      ["LeftArm","Z",4,102,132,163],["RightArm","Z",-4,102,132,163]
    ]
  };
  const names={sit_rise:"前傾と腕の開きを試す",notice_turn:"胸から深く振り向く"};
  function preset(id) {
    if (!Object.hasOwn(presets,id)) return [];
    return presets[id].map(([joint,axis,degrees,start,peak,stop])=>
      ({joint,axis,degrees,start,peak,stop,curve:"quintic"}));
  }
  // Links use bundled names and 1-based inclusive bounds as displayed in the editor.
  function read(clip,sheet,id,params) {
    const raw=params.getAll("rot");
    const requested=params.get("pose");
    if (requested!==null) {
      if (raw.length || requested!=="1" || !preset(id).length || params.getAll("pose").length>1)
        throw new Error("この素材に対応する編集例がありません。");
      return Forge.rotationPlan(clip,preset(id),sheet);
    }
    if (raw.length>12) throw new Error("一度に扱える回転は 12 件までです。");
    const items=raw.map(value=>{
      if (!/^[a-zA-Z0-9_]{1,64}\.[XYZ]\.-?\d{1,2}\.\d{1,5}\.\d{1,5}\.\d{1,5}$/.test(value))
        throw new Error("リンクにある回転の形式を確認してください。");
      const [joint,axis,amount,first,peak,last]=value.split(".");
      return {joint,axis,degrees:Number(amount),start:Number(first)-1,peak:Number(peak)-1,stop:Number(last)};
    });
    return Forge.rotationPlan(clip,items,sheet);
  }
  function write(query,id,items) {
    if (!items.length) return;
    if (JSON.stringify(items)===JSON.stringify(preset(id))) {
      query.set("pose","1");
    } else {
      for (const {joint,axis,degrees,start,peak,stop} of items)
        query.append("rot",[joint,axis,degrees,start+1,peak+1,stop].join("."));
    }
  }
  function active(edits) {
    return edits.rotations.filter(r=>r.start<edits.last && r.stop-1>edits.first);
  }
  function controls({get,label,commit,draw,compare,go}) {
    const el=id=>document.getElementById(id);
    const turns=el("turns"), form=el("turn-form"), list=el("turn-list");
    const start=el("turn-start"), peak=el("turn-peak"), stop=el("turn-end");
    const joint=el("turn-joint"), axis=el("turn-axis"), amount=el("turn-value");
    const slider=el("turn-degrees"), camera=el("turn-view"), add=el("turn-add");
    const error=el("turn-error"), status=el("turn-status");
    let index=-1;
    function message(text="",warning=false) {
      status.textContent=text;
      status.hidden=!text;
      status.toggleAttribute("data-warning",warning);
    }
    function loadItem(item) {
      joint.value=item.joint; axis.value=item.axis;
      amount.value=slider.value=item.degrees;
      start.value=item.start+1; peak.value=item.peak+1; stop.value=item.stop;
    }
    function centre(current) {
      const {clip,edits:{first,last},frame}=get();
      const k=current ? frame : Math.floor((first+last)/2);
      if (k<=first || k>=last) {
        message("範囲の内側のコマを選んでください。開始と終了では角度を元に戻します。",true);
        return;
      }
      const half=Math.max(1,Math.round(.4/clip.dt));
      start.value=Math.max(first,k-half)+1;
      peak.value=k+1;
      stop.value=Math.min(last,k+half)+1;
      message();
      preview();
    }
    function propose() {
      const {clip,edits,sheet}=get();
      const draft={joint:joint.value,axis:axis.value,degrees:amount.valueAsNumber,
        start:start.valueAsNumber-1,peak:peak.valueAsNumber-1,stop:stop.valueAsNumber};
      const input=edits.rotations.slice();
      if (index<0) input.push(draft);
      else input[index]=draft;
      const plan=Forge.rotationPlan(clip,input,sheet);
      if (draft.start>=edits.last || draft.stop-1<=edits.first)
        throw new Error("回転が編集範囲の外です。いずれかの範囲を変更してください。");
      return {plan,draft};
    }
    function preview() {
      if (!turns.open || !form.open || !get().clip) return;
      const {clip,edits,points,sheet}=get();
      try {
        const {plan,draft}=propose();
        const k=draft.peak;
        const [after]=Forge.preview(clip,edits.mirror,plan,sheet,k);
        const shown=edits.mirror ? BVH.pair(draft.joint) : draft.joint;
        const j=clip.joints.findIndex(item=>item.name===shown);
        el("turn-frame").textContent=(k+1)+" コマ目"+(k<edits.first || k>edits.last ? "（範囲外）" : "");
        error.hidden=true;
        draw([points[k],after],camera.value,j);
        add.disabled=false;
      } catch (e) {
        el("turn-frame").textContent="プレビュー待ち";
        error.textContent=e.message; error.hidden=false;
        add.disabled=true;
      }
    }
    function begin(i=-1) {
      const {clip,edits,frame,id}=get();
      index=i;
      form.hidden=false;
      form.open=true;
      el("turn-here").textContent=(frame+1)+" コマ目を頂点に";
      list.open=false;
      message();
      if (index>=0) loadItem(edits.rotations[index]);
      else {
        const initial=clip.joints.find(j=>j.name==="Head" && !j.end) ??
          clip.joints.find(j=>j.parent>=0 && !j.end) ?? clip.joints[0];
        joint.value=initial.name;
        axis.value=initial.name==="Head" ? "Y" : "X";
        amount.value=slider.value=15;
        centre(frame>edits.first && frame<edits.last);
      }
      camera.value=id==="sit_rise" ? "side" : "oblique";
      add.textContent=index<0 ? "この回転を追加" : "調整を反映";
      el("turn-title").textContent=index<0 ? "回転を追加" : (index+1)+" 件目を調整";
      preview();
    }
    function cancel() {
      index=-1; form.open=false;
      const {edits}=get();
      if (edits) form.hidden=edits.last-edits.first<2 || edits.rotations.length>=12;
      el("turn-title").textContent="回転を追加";
    }
    function entries() {
      const {clip,id,edits}=get();
      const rows=el("turn-rows");
      rows.replaceChildren();
      for (const [i,r] of edits.rotations.entries()) {
        const item=document.createElement("div");
        item.className="bar";
        const button=document.createElement("button"), summary=document.createElement("span");
        const name=id ? label(r.joint) : r.joint;
        const text=(i+1)+". "+name+"　"+r.axis+" "+(r.degrees>0?"+":"")+r.degrees+"°";
        button.textContent=text;
        const outside=r.start>=edits.last || r.stop-1<=edits.first;
        summary.textContent=(r.start+1)+" → "+(r.peak+1)+" → "+r.stop+(outside ? "（範囲外）" : "");
        button.append(summary);
        button.setAttribute("aria-label",text+"を調整　"+summary.textContent);
        button.onclick=()=>{
          go(r.peak); begin(i); joint.focus({preventScroll:true});
          form.scrollIntoView({block:"nearest"});
        };
        const remove=document.createElement("button");
        remove.textContent="削除";
        remove.setAttribute("aria-label",text+"を削除");
        remove.onclick=()=>{
          commit(edits.rotations.filter((_,k)=>k!==i));
          message((i+1)+" 件目の回転を外しました。");
          const next=rows.children[Math.min(i,rows.children.length-1)]?.lastElementChild;
          if (!rows.children.length) list.open=false;
          (next ?? turns.querySelector("summary")).focus({preventScroll:true});
        };
        item.append(button,remove);
        rows.append(item);
      }
      for (const field of [start,peak,stop]) field.max=clip.rows.length;
    }
    function refresh(rebuild=false,preserve=false) {
      const {id,pair,clip,edits,sheet}=get();
      const n=edits.rotations.length, enabled=edits.last-edits.first>=2;
      const example=!pair && Object.hasOwn(names,id);
      if (rebuild) {
        joint.replaceChildren();
        for (const j of clip.joints) if (!j.end)
          joint.add(new Option(id ? label(j.name) : j.name,j.name));
        list.open=false;
      }
      if (!n) list.open=false;
      const hold=preserve && form.open && enabled;
      if (!hold) cancel();
      message();
      el("turn-count").textContent=n ? n+" / 12 件" : example ? "編集例あり" : "区間と角度";
      el("turn-intro").textContent=enabled ?
        "素材の区間内で角度を足し、両端で元の動きに戻します。" :
        "新しい回転を加えるには編集範囲を 3 コマ以上にしてください。";
      el("turn-example").hidden=!example || n>0 || !enabled ||
        !active({...edits,rotations:preset(id)}).length;
      if (example) el("turn-example").textContent=names[id];
      const count=active(edits).length;
      el("turn-compare").disabled=!count;
      if (n && count<n) message((n-count)+" 件は範囲外のため保存する動きに影響しません。");
      el("turn-actions").hidden=list.hidden=!n;
      form.hidden=!enabled || (n>=12 && !hold);
      el("turn-help").textContent="反転前の素材で指定します。頂点の橙は対象の関節です。"+
        (sheet && Object.keys(sheet.tracks).length ? "支持中の子孫があると回転できません。" :
          "支持の指定がないので、足先の滑りも確認してください。")+
        (!clip.doc ? "角度を加えた BVH は ZXY 順で保存します。" : "");
      entries();
      if (rebuild && turns.open && !form.hidden && !n && !example) begin();
      else if (hold) preview();
    }
    turns.ontoggle=()=>{
      if (turns.open && get().clip) {
        if (!form.hidden && !form.open && !get().edits.rotations.length && el("turn-example").hidden) begin();
        else preview();
      }
    };
    // Initialize synchronously. A delayed toggle event could replace the first
    // joint selection after the drawer has already accepted keyboard input.
    el("turn-title").onclick=e=>{
      e.preventDefault();
      if (form.open) cancel();
      else begin();
    };
    el("turn-example").onclick=()=>{
      const {clip,id,sheet}=get();
      try {
        const items=Forge.rotationPlan(clip,preset(id),sheet);
        commit(items,id==="sit_rise" ? 146 : 55);
        if (active(get().edits).length) compare();
      } catch(e) { message(e.message,true); }
    };
    el("turn-clear").onclick=()=>{
      commit([]);
      message("追加した回転をすべて外しました。");
      turns.querySelector("summary").focus({preventScroll:true});
    };
    el("turn-compare").onclick=compare;
    el("turn-here").onclick=()=>centre(true);
    el("turn-middle").onclick=()=>centre(false);
    for (const node of [start,stop,peak,joint,axis,camera]) node.oninput=preview;
    slider.oninput=()=>{amount.value=slider.value; preview();};
    amount.oninput=()=>{if (amount.value) slider.value=amount.value; preview();};
    el("turn-cancel").onclick=()=>{cancel();message();el("turn-title").focus();};
    add.onclick=()=>{
      try {
        const {plan,draft}=propose();
        const updating=index>=0;
        commit(plan,draft.peak);
        message((updating ? "調整しました。" : "追加しました。")+"頂点は素材の "+(draft.peak+1)+" コマ目です。");
        el("turn-compare").focus();
      } catch(e) { message(e.message,true); }
    };
    new ResizeObserver(preview).observe(el("turn-draft"));
    return {refresh,message};
  }
  return Object.freeze({controls,read,write,preset,active});
})();
