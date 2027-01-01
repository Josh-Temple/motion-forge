"use strict";

// Only bundled motion IDs and visual options belong in these links.
const showLink = (() => {
  const el = id => document.getElementById(id);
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
  return (url, caption, hint) => {
    el("address").value = url;
    el("share-caption").textContent = caption;
    el("copied").textContent = hint;
    el("native").hidden = !navigator.share;
    el("share-dialog").showModal();
  };
})();
