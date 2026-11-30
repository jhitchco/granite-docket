// Energy topic page (energy.py): shade towns by records in the chosen window and subtopics, filter the town list.
(function () {
  const { T, D30, D90 } = window.ENERGY;
  const geo = window.NH_GEO, svg = document.getElementById("map"), list = document.getElementById("tlist");
  const on = new Set();
  let w = 0, sel = null, band = {};
  // T[town][subtopic] = [all time, last 90 days, last 30 days]; w indexes it
  const count = (t) => Object.entries(T[t] || {}).reduce((a, [s, v]) => a + (!on.size || on.has(s) ? v[w] : 0), 0);

  function bands() {
    // five shades by rank among towns that have records in this view, so the scale fits 30 days and all time alike
    const v = Object.keys(T).map(count).filter((x) => x > 0).sort((a, b) => a - b);
    const q = [0.2, 0.4, 0.6, 0.8].map((p) => v[Math.floor(p * (v.length - 1))] || 1);
    band = {};
    for (const t in T) { const c = count(t); band[t] = c ? 1 + q.filter((x) => c > x).length : 0; }
    const lo = [1, ...q.map((x) => x + 1)], hi = [...q, v[v.length - 1] || 1];
    document.getElementById("elegend").innerHTML = v.length
      ? lo.map((l, i) => (l <= hi[i] ? `<span><i class="e${i + 1}"></i>${l === hi[i] ? l : l + "–" + hi[i]}</span>` : "")).join("") + " records"
      : "No records in this view";
  }

  let m;
  m = NHMap(svg, geo, {
    views: { "Southern tier": geo.views.south, Seacoast: geo.views.sea, "Lakes & Concord": geo.views.lakes, "Upper Valley": geo.views.uv },
    controls: document.getElementById("mctl"),
    labelTowns: () => new Set(Object.keys(T).filter((t) => band[t])),
    onDraw() {
      for (const t in geo.towns) {
        const p = m && m.townEl(t);
        if (p) p.setAttribute("class", "t" + (band[t] ? " e e" + band[t] : "") + (sel === t ? " on" : ""));
      }
    },
  });
  for (const t in T) { const p = m.townEl(t); if (p) { p.style.cursor = "pointer"; p.addEventListener("click", () => pick(t, true)); } }

  function pick(t, scroll) {
    sel = t; m.redraw();
    list.querySelectorAll(".tcardx.on").forEach((x) => x.classList.remove("on"));
    const c = list.querySelector(`[data-town="${CSS.escape(t)}"]`);
    if (c) { c.classList.add("on"); if (scroll) c.scrollIntoView({ behavior: "smooth", block: "start" }); }
  }
  list.querySelectorAll(".tcardx").forEach((c) => c.addEventListener("click", (ev) => {
    if (ev.target.closest("a,summary")) return;
    pick(c.dataset.town, false); m.focusTown(c.dataset.town, 120);
  }));

  function apply() {
    bands();
    const q = document.getElementById("q").value.trim().toLowerCase(), cut = w === 2 ? D30 : w === 1 ? D90 : "";
    let nt = 0, nr = 0;
    list.querySelectorAll(".tcardx").forEach((c) => {
      const t = c.dataset.town, n = count(t);
      c.hidden = !(n && (!q || t.toLowerCase().includes(q)));
      c.dataset.n = n; c.querySelector(".vn").textContent = n;
      if (n) { nt++; nr += n; }
      c.querySelectorAll(".echips .echip").forEach((x) => {
        const v = (T[t][x.dataset.s] || [0, 0, 0])[w];
        x.querySelector("b").textContent = v;
        x.hidden = !v || (on.size > 0 && !on.has(x.dataset.s));
      });
      c.querySelectorAll("li[data-s]").forEach((li) => (li.hidden = (on.size > 0 && !on.has(li.dataset.s)) || (cut && li.dataset.d < cut)));
    });
    document.querySelectorAll("#schips .fchip").forEach((b) => {
      const s = b.dataset.s;
      b.querySelector("b").textContent = Object.values(T).reduce((a, v) => a + (v[s] ? v[s][w] : 0), 0);
    });
    document.getElementById("wnote").textContent = `${nt} town${nt === 1 ? "" : "s"}, ${nr.toLocaleString()} record${nr === 1 ? "" : "s"} in this view.`;
    m.redraw();
  }

  document.querySelectorAll("#schips .fchip").forEach((b) => b.addEventListener("click", () => {
    const s = b.dataset.s; on.has(s) ? on.delete(s) : on.add(s);
    b.setAttribute("aria-pressed", on.has(s)); apply();
  }));
  document.querySelectorAll("#wins .mchip").forEach((b) => b.addEventListener("click", () => {
    w = +b.dataset.w;
    document.querySelectorAll("#wins .mchip").forEach((x) => x.setAttribute("aria-pressed", x === b)); apply();
  }));
  document.getElementById("q").addEventListener("input", apply);
  document.getElementById("sort").addEventListener("change", (ev) => {
    const k = ev.target.value, cs = [...list.querySelectorAll(".tcardx")];
    cs.sort((a, b) => (k === "az" ? a.dataset.town.localeCompare(b.dataset.town) : k === "recent" ? b.dataset.last.localeCompare(a.dataset.last) : b.dataset.n - a.dataset.n));
    cs.forEach((c) => list.appendChild(c));
  });
  apply();
  const h = decodeURIComponent(location.hash.slice(1));
  if (h) { const c = document.getElementById(h); if (c) pick(c.dataset.town, true); }
})();
