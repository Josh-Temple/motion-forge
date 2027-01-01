"use strict";

// Sample-based diagnostics share definitions with motion_forge.metrics. Indices
// refer to the actual output order. A missing measurement is null, including on
// one-frame selections. No support labels are inferred from the motion.
const MotionCheck = (() => {
  function angle(a,b) {
    // Opposite quaternions represent the same rotation. Use chord lengths to
    // retain precision for small changes as well as near half-turns.
    let minus=0, plus=0;
    for (let i=0; i<4; i++) {
      minus+=(a[i]-b[i])**2;
      plus+=(a[i]+b[i])**2;
    }
    return (720/Math.PI)*Math.atan2(Math.sqrt(Math.min(minus,plus)),Math.sqrt(Math.max(minus,plus)));
  }
  function measure(doc,floor=null) {
    if (floor!==null && (!Number.isFinite(floor) || Math.abs(floor)>1e9)) {
      throw new Error("床の高さを m 単位で入力してください。");
    }
    const {local,rig,translations,contacts,fps}=doc;
    const names=rig.names, frames=local.length;
    const markers=Object.entries(contacts).map(([name,mask])=>({name,mask,index:names.indexOf(name)}));
    const bind=rig.offsets.map(v=>Math.hypot(...v));
    const peaks={angle_step_max_deg:null,velocity_change_max_m_s:null,
      rest_length_error_max_m:null,root_speed_peak_m_s:null,root_accel_peak_m_s2:null,
      slide_peak_m_s:null,float_max_m:null,penetration_max_m:null};
    const hit=(field,value,k,j)=>{
      if (!peaks[field] || value>peaks[field].value) peaks[field]={value,frame:k,joint:names[j]};
    };
    let last, earlier, slide=0, steps=0, stances=0, supported=0, path=0;
    for (let k=0; k<frames; k++) {
      const p=Forge.fk(rig,{q:local[k],t:translations[k]});
      for (let j=0; j<names.length; j++) {
        const a=3*j, b=3*rig.parents[j];
        if (j) {
          const length=Math.hypot(p[a]-p[b],p[a+1]-p[b+1],p[a+2]-p[b+2]);
          hit("rest_length_error_max_m",Math.abs(length-bind[j]),k,j);
        }
        if (last) hit("angle_step_max_deg",angle(local[k-1][j],local[k][j]),k,j);
        if (earlier) {
          const delta=Math.hypot(...[a,a+1,a+2].map(i=>(p[i]-last[i])-(last[i]-earlier[i])));
          hit("velocity_change_max_m_s",delta*fps,k-1,j);
          if (!j) hit("root_accel_peak_m_s2",delta*fps**2,k-1,j);
        }
      }
      if (last) {
        const step=Math.hypot(p[0]-last[0],p[2]-last[2]);
        path+=step;
        hit("root_speed_peak_m_s",step*fps,k,0);
      }
      for (const {index:j,mask} of markers) {
        const i=3*j;
        if (floor!==null) hit("penetration_max_m",Math.max(0,floor-p[i+1]),k,j);
        if (!mask[k]) continue;
        supported++;
        if (floor!==null) hit("float_max_m",Math.max(0,p[i+1]-floor),k,j);
        if (!k || !mask[k-1]) continue;
        if (k===1 || !mask[k-2]) stances++;
        const speed=Math.hypot(p[i]-last[i],p[i+2]-last[i+2])*fps;
        hit("slide_peak_m_s",speed,k,j);
        slide+=speed;
        steps++;
      }
      earlier=last;
      last=p;
    }
    const metrics=Object.fromEntries(Object.entries(peaks).map(([key,p])=>[key,p?.value ?? null]));
    return {
      version:"motion-forge-check/1",frames,fps,duration_s:(frames-1)/fps,floor_m:floor,
      support_markers:markers.map(m=>m.name),support_samples:supported,support_pairs:steps,stances,
      metrics:{...metrics,slide_mean_m_s:steps ? slide/steps : null,root_planar_path_m:path},
      peaks
    };
  }
  return Object.freeze({measure});
})();
