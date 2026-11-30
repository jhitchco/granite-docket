// Alerts page: pick a town and tick topic groups, get the matching feed link.
(function () {
  const A = window.ALERTS, $ = (s) => document.querySelector(s);
  const BASE = "https://granitedocket.starcube.tech/alerts/feeds/";
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  A.towns.forEach((t) => $("#at").insertAdjacentHTML("beforeend", `<option value="${esc(t)}">${esc(t)}</option>`));
  const boxes = [...document.querySelectorAll("#ag input")], nuc = boxes.find((b) => b.value === "nuclear");
  // Energy includes nuclear, so a mix with energy never names nuclear separately (alerts.py writes one feed per mix)
  const chosen = () => { let k = boxes.filter((b) => b.checked).map((b) => b.value); if (k.includes("energy")) k = k.filter((x) => x !== "nuclear"); return k.sort(); };
  function update() {
    const en = boxes.find((b) => b.value === "energy").checked;
    if (en) nuc.checked = true;
    nuc.disabled = en;
    const t = $("#at").value, keys = chosen();
    if (!keys.length) { $("#aout").textContent = "Tick at least one topic."; return; }
    const g = "g-" + keys.map((k) => k.replace(/_/g, "-")).join("-");
    const fid = t ? `${A.slugs[t]}--${g}` : g;
    const what = `${t || "every town"}: ${Object.keys(A.groups).filter((k) => keys.includes(k)).map((k) => A.groups[k]).join(", ")}`;
    const has = A.gcombos[t] || [];
    const quiet = t && !has.some((k) => keys.includes(k) || (k === "nuclear" && keys.includes("energy"))) ? " No matches yet; the feed fills when one appears." : "";
    const url = BASE + fid + ".xml";
    $("#aout").innerHTML = `<b>${esc(what)}</b>: <a href="feeds/${esc(fid)}.xml">${esc(url)}</a> · <a href="#" id="acopy">Copy link</a>${esc(quiet)}`;
    $("#acopy").onclick = (e) => { e.preventDefault(); copy(url, e.target); };
  }
  function copy(url, el) {
    try { navigator.clipboard.writeText(url).then(() => (el.textContent = "Copied")); } catch (_) { window.prompt("Copy this link", url); }
  }
  $("#at").onchange = update; boxes.forEach((b) => (b.onchange = update)); update();
  document.querySelectorAll("a.copy").forEach((a) => (a.onclick = (e) => { e.preventDefault(); copy(a.dataset.url, a); }));
})();
