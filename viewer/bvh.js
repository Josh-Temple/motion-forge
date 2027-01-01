"use strict";

// BVH for the small, offline web editor. Preserve the original channel order and hierarchy.
// No clip names, joint names, or sample data are ever interpreted as HTML or as URLs.
const BVH = (() => {
  const maxBytes = 4 * 1024 * 1024;
  function requireValid(ok, message = "BVH の階層やチャンネルを確認してください。") {
    if (!ok) throw new Error(message);
  }
  function scalar(token) {
    const x = Number(token);
    requireValid(/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(token) &&
      Number.isFinite(x) && Math.abs(x) <= 1e9, "BVH の数値に欠損または範囲外の値があります。");
    return x;
  }

  function decode(text) {
    requireValid(text.length <= maxBytes, "4 MiB 以下の BVH を選んでください。");
    const marker = /^[ \t]*MOTION\s+Frames\s*:\s*(\d+)\s+Frame\s+Time\s*:\s*(\S+)[ \t]*\r?\n/m.exec(text);
    requireValid(marker, "BVH の MOTION、Frames、Frame Time を確認してください。");
    const count = Number(marker[1]), dt = scalar(marker[2]);
    requireValid(count >= 1 && count <= 24000 && dt >= 1e-5 && dt <= 60,
      "1〜24,000 コマ、コマ間隔 0.00001〜60 秒の BVH に対応しています。");
    const header = text.slice(0, marker.index).trim();
    const tokens = header.match(/[^\s{}]+|[{}]/g) || [];
    const joints = [], names = new Map();
    let width = 0, index = 0;
    function next(expected) {
      const token = tokens[index++];
      requireValid(token && (!expected || token === expected));
      return token;
    }
    function joint(parent, end = false) {
      const i = joints.length;
      requireValid(i < 256, "末端を含めて 256 関節まで読み込めます。");
      const words = [];
      if (!end) while (tokens[index] !== "{") words.push(next());
      const name = end ? null : words.join(" ");
      requireValid(end || (name && name.length <= 256 && !names.has(name)),
        "関節の名前に重複、欠落、または長すぎる名前があります。");
      if (!end) names.set(name, i);
      next("{");
      next("OFFSET");
      const offset = [scalar(next()), scalar(next()), scalar(next())];
      const channels = [];
      joints.push({name, parent, offset, channels, base: width, end});
      if (end) { next("}"); return; }
      next("CHANNELS");
      const n = scalar(next());
      requireValid(Number.isInteger(n) && n >= 0 && n <= 6);
      for (let k = 0; k < n; k++) {
        const channel = next();
        requireValid(/^[XYZ](position|rotation)$/.test(channel) && !channels.includes(channel));
        channels.push(channel);
      }
      width += n;
      while (tokens[index] !== "}") {
        const kind = next();
        requireValid(kind === "End" || kind === "JOINT");
        if (kind === "End") next("Site");
        joint(i, kind === "End");
      }
      next("}");
    }
    next("HIERARCHY");
    next("ROOT");
    joint(-1);
    requireValid(index === tokens.length && width > 0);
    requireValid(count * joints.length <= 180000 && count * width <= 900000,
      "関節数とコマ数が多すぎます。短い区間に切り出してから開いてください。");
    for (const [i, j] of joints.entries()) {
      if (!j.end) continue;
      j.name = joints[j.parent].name + "__end";
      while (names.has(j.name)) j.name += "_";
      names.set(j.name, i);
    }
    const lines = text.slice(marker.index + marker[0].length).trim().split(/\r?\n/);
    requireValid(lines.length === count, "Frames と実際のコマ数が一致しません。");
    const rows = lines.map((line, i) => {
      const fields = line.trim().split(/\s+/);
      requireValid(fields.length === width, (i+1) + " コマ目の値の数がチャンネル数と異なります。");
      return Float64Array.from(fields, scalar);
    });
    const reflection = mirrorChannels(joints, names);
    return {header, joints, rows, dt, reflection};
  }

  // The joint map must preserve topology, bind offsets and channel order. An axial
  // rotation around Y/Z changes sign under x -> -x. Positions transform as vectors.
  function pair(name) {
    return name.replace(/^(Left|Right)/, s => s === "Left" ? "Right" : "Left");
  }
  function mirrorMap(joints, names) {
    const map = joints.map(j => names.get(pair(j.name)));
    if (map[0] !== 0 || !map.some((k, i) => k !== i)) return null;
    for (const [i, j] of joints.entries()) {
      const src = joints[map[i]];
      if (!src || map[map[i]] !== i || src.end !== j.end ||
          (i && map[j.parent] !== src.parent) ||
          j.offset.some((x, k) => Math.abs(x - src.offset[k] * (k ? 1 : -1)) > 1e-9)) return null;
    }
    return map;
  }
  function mirrorChannels(joints, names) {
    const map = mirrorMap(joints, names);
    if (!map) return null;
    const channels = [];
    for (const [i, j] of joints.entries()) {
      const src = joints[map[i]];
      if (src.channels.join() !== j.channels.join()) return null;
      j.channels.forEach((c, k) => channels.push({
        from: src.base + k, sign: ["Xposition", "Yrotation", "Zrotation"].includes(c) ? -1 : 1
      }));
    }
    return channels;
  }

  function reflect(clip, row) {
    requireValid(clip.reflection, "左右対称の Left / Right 骨格が必要です。");
    return Float64Array.from(clip.reflection, ch => row[ch.from] * ch.sign);
  }

  // World axes are stored by column. Post-multiply them in the declared intrinsic
  // order. This also handles a local translation following a rotation channel.
  function fk(joints, row, guide) {
    const rotations = [], points = new Float64Array(3 * joints.length);
    for (let i = 0; i < joints.length; i++) {
      const {parent, offset, base, channels} = joints[i];
      const m = i ? rotations[parent].slice() : [1,0,0, 0,1,0, 0,0,1];
      rotations.push(m);
      for (let k = 0; k < 3; k++) {
        points[3*i+k] = (i ? points[3*parent+k] : 0) +
          m[k]*offset[0] + m[3+k]*offset[1] + m[6+k]*offset[2];
      }
      for (let j = 0; j < channels.length; j++) {
        const channel = channels[j], a = "XYZ".indexOf(channel[0]), value = row[base+j];
        if (channel.endsWith("position")) {
          for (let k = 0; k < 3; k++) points[3*i+k] += value * m[3*a+k];
        } else {
          const u = 3*((a+1)%3), v = 3*((a+2)%3), rad = value * Math.PI / 180;
          const c = Math.cos(rad), s = Math.sin(rad);
          for (let k = 0; k < 3; k++) {
            const x = m[u+k], y = m[v+k];
            m[u+k] = x*c + y*s;
            m[v+k] = y*c - x*s;
          }
        }
      }
    }
    if (guide) {
      const [head,tip]=guide;
      const face=[0,1,2].map(d=>.41*points[3*head+d]+.59*points[3*tip+d]);
      const length=.65*Math.hypot(...joints[tip].offset);
      points.front=[face,face.map((x,d)=>x+length*rotations[head][6+d])];
    }
    return points;
  }

  // Range limits are inclusive source indices. No interpolation or axis conversion.
  function interval(clip, {first, last, speed, mirror}) {
    requireValid(Number.isInteger(first) && Number.isInteger(last) && first >= 0 &&
      first <= last && last < clip.rows.length && Number.isFinite(speed) && speed > 0,
      "書き出す範囲と速度を確認してください。");
    const dt = clip.dt / speed;
    requireValid(dt >= 1e-5 && dt <= 60, "コマ間隔が範囲外です。速度を調整してください。");
    requireValid(!mirror || clip.reflection, "左右対称の Left / Right 骨格が必要です。");
    return dt;
  }
  function encode(clip, edits) {
    const {first, last, mirror, reverse} = edits;
    const dt = interval(clip, edits);
    const out = [clip.header, "MOTION", "Frames: " + (last-first+1), "Frame Time: " + dt];
    for (let k = 0; k <= last-first; k++) {
      const row = clip.rows[reverse ? last-k : first+k];
      out.push((mirror ? reflect(clip, row) : row).join(" "));
    }
    return out.join("\n") + "\n";
  }

  return Object.freeze({maxBytes, decode, fk, reflect, pair, mirrorMap, interval, encode});
})();
