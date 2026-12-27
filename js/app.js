import {
  filterClaims, formatSample, timingText, readyText, replaceText,
  claimSentence, antiStratPicks, heatBucket, siteText, aimText, baselineText, antiStratText,
} from "./logic.js?v=20261227-export";

const HEAT = ["#38c8e8", "#2ee6a8", "#ffb02e", "#ff5c47"];
const params = new URLSearchParams(location.search);
const state = {
  mode: params.get("mode") === "self" ? "self" : "opponent",
  map: params.get("map") === "haven" ? "haven" : "lotus",
  side: params.get("side") === "attack" ? "attack" : "defense",
  teamId: null,
  teamName: params.get("team") || null,
  agent: "all",
  ability: "all",
  selected: 0,
};
let meta = null;
let lastCard = "";
const cache = {};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const titleCase = (s) => s[0].toUpperCase() + s.slice(1);

async function loadMap(name) {
  if (!cache[name]) cache[name] = await (await fetch(`data/${name}.json?v=20261227-export`)).json();
  return cache[name];
}

function visibleTeams(data) {
  const teams = state.mode === "self"
    ? data.teams.filter((t) => t.name === "Cloud9" || t.name === "Cloud9 GC")
    : data.teams;
  return [...teams].sort((a, b) => b[state.side] - a[state.side]);
}

function renderEvidence() {
  const c = meta.coverage;
  const stats = [
    [c.series_corpus.toLocaleString(), "pro series corpus"],
    [c.games.toLocaleString(), "Haven + Lotus games"],
    [c.rounds.toLocaleString(), "rounds parsed"],
    [c.casts.toLocaleString(), "setup casts"],
  ];
  $("evidence").innerHTML = stats.map(([v, l]) =>
    `<div class="stat"><b>${v}</b><span>${l}</span></div>`).join("");
  $("method-foot").textContent =
    `Coverage: ${c.series_processed} series containing Haven/Lotus games were processed in full ` +
    `(${c.games} games, ${c.rounds.toLocaleString()} rounds, ${c.casts.toLocaleString()} Sentinel setup casts). ` +
    `Games reconcile exactly against the official index; independent spot-check recounts of the top claims match exactly. ` +
    `2026 data is Game Changers; Cloud9 (men) is the 2025 sample and Cloud9 GC the fresh 2026 sample.`;
}

function renderTeamControls(data) {
  const teams = visibleTeams(data);
  if (!teams.some((t) => t.id === state.teamId)) {
    const wanted = state.teamName
      ? teams.find((t) => t.name.toLowerCase() === state.teamName.toLowerCase())
      : null;
    const fallback = state.mode === "self"
      ? teams.find((t) => t.name === "Cloud9 GC") || teams[0]
      : teams.find((t) => t.name === "Fnatic") || teams[0];
    state.teamId = (wanted || fallback)?.id;
  }
  $("team-select").innerHTML = teams.map((t) =>
    `<option value="${t.id}" ${t.id === state.teamId ? "selected" : ""}>` +
    `${esc(t.name)} — ${t[state.side]} ${state.side} rounds</option>`).join("");
  $("team-list").innerHTML = teams.map((t) => `<option value="${esc(t.name)}">`).join("");
  const current = teams.find((t) => t.id === state.teamId);
  if (current && document.activeElement !== $("team-search")) {
    $("team-search").value = current.name;
  }
  return current;
}

function renderAgentFilters(data) {
  const slices = data.slices.filter((s) => s.team === state.teamId && s.side === state.side);
  const agents = [...new Set(slices.map((s) => s.agent))].sort();
  if (state.agent !== "all" && !agents.includes(state.agent)) state.agent = "all";
  $("agent-filter").innerHTML = `<option value="all">All agents</option>` +
    agents.map((a) => `<option ${a === state.agent ? "selected" : ""}>${a}</option>`).join("");
  const abilities = [...new Set(slices
    .filter((s) => state.agent === "all" || s.agent === state.agent)
    .map((s) => s.ability))].sort();
  if (state.ability !== "all" && !abilities.includes(state.ability)) state.ability = "all";
  $("ability-filter").innerHTML = `<option value="all">All abilities</option>` +
    abilities.map((a) => `<option ${a === state.ability ? "selected" : ""}>${a}</option>`).join("");
}

function renderMap(claims, data) {
  const m = meta.maps[state.map];
  const { min, max } = m.bounds;
  const pad = 700;
  const w = max.x - min.x + pad * 2;
  const h = max.y - min.y + pad * 2;
  const X = (x) => x - min.x + pad;
  const Y = (y) => max.y - y + pad; // north up
  let grid = "";
  for (let gx = Math.ceil(min.x / 2000) * 2000; gx <= max.x; gx += 2000)
    grid += `<line class="grid-line" x1="${X(gx)}" y1="${pad}" x2="${X(gx)}" y2="${h - pad}"/>`;
  for (let gy = Math.ceil(min.y / 2000) * 2000; gy <= max.y; gy += 2000)
    grid += `<line class="grid-line" x1="${pad}" y1="${Y(gy)}" x2="${w - pad}" y2="${Y(gy)}"/>`;
  const maxW = Math.max(...(data.density || []).map((d) => d.w), 1);
  const density = (data.density || []).map((d) => {
    const a = 0.05 + 0.30 * Math.sqrt(d.w / maxW);
    return `<circle cx="${X(d.x)}" cy="${Y(d.y)}" r="330" fill="rgba(46,230,168,${a.toFixed(3)})"/>`;
  }).join("");
  const clampY = (y) => Math.max(520, Math.min(h - 420, y));
  const sites = m.sites.map((s, i) => `
    <circle cx="${X(s.x)}" cy="${Y(s.y)}" r="1700" fill="none"
      stroke="rgba(147,167,180,.16)" stroke-width="22"/>
    <circle cx="${X(s.x)}" cy="${Y(s.y)}" r="1150" fill="rgba(147,167,180,.07)"
      stroke="#93a7b4" stroke-width="28" stroke-dasharray="140 110"/>
    <text class="site-label" x="${X(s.x)}" y="${clampY(Y(s.y) - 1350)}" font-size="430">SITE ${s.label || i + 1}</text>
    <text class="site-label" x="${X(s.x)}" y="${clampY(Y(s.y) + 950)}" font-size="330">${s.share.toFixed(1)}% of plants</text>`).join("");
  const chrome_ = `
    <text class="site-label" x="${w - pad - 200}" y="${pad + 480}" font-size="460">N ↑</text>
    <line x1="${pad + 200}" y1="${h - pad - 350}" x2="${pad + 2200}" y2="${h - pad - 350}"
      stroke="#93a7b4" stroke-width="36"/>
    <text class="site-label" x="${pad + 1200}" y="${h - pad - 620}" font-size="330">20 m</text>`;
  const secondary = claims[state.selected]
    ? claims[state.selected].hotspots.slice(1).map((hs) =>
      `<circle cx="${X(hs.x)}" cy="${Y(hs.y)}" r="380" fill="rgba(232,241,242,.06)" stroke="rgba(232,241,242,.4)" stroke-width="22" stroke-dasharray="90 70">
         <title>Secondary zone: ${hs.rounds}/${claims[state.selected].n} rounds · ${hs.share.toFixed(1)}%</title></circle>`).join("")
    : "";
  const spots = claims.map((c, i) => {
    const color = c.small ? "#5c6d78" : HEAT[heatBucket(c.hotspot.share)];
    const a = c.hotspot.aim;
    // Facing arrow: mean caster view direction. Screen Y is flipped,
    // so the direction's y component negates. Length/opacity follow
    // how consistent the facing is, never decoration alone.
    const arrow = a ? (() => {
      const len = 620 + 520 * a.r;
      const x1 = X(c.hotspot.x), y1 = Y(c.hotspot.y);
      const x2 = x1 + a.dx * len, y2 = y1 - a.dy * len;
      const ang = Math.atan2(y2 - y1, x2 - x1);
      const head = 230;
      const hx1 = x2 - head * Math.cos(ang - 0.42), hy1 = y2 - head * Math.sin(ang - 0.42);
      const hx2 = x2 - head * Math.cos(ang + 0.42), hy2 = y2 - head * Math.sin(ang + 0.42);
      const op = (0.35 + 0.65 * a.r).toFixed(2);
      return `<g opacity="${op}" pointer-events="none">
        <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${color}" stroke-width="${i === state.selected ? 90 : 55}" stroke-linecap="round"/>
        <polygon points="${x2},${y2} ${hx1},${hy1} ${hx2},${hy2}" fill="${color}"/>
      </g>`;
    })() : "";
    return `${arrow}<g class="hotspot ${i === state.selected ? "selected" : ""} ${c.small ? "dim" : ""}"
        data-index="${i}" tabindex="0" role="button"
        aria-label="${esc(c.agent)} ${esc(c.ability)} ${formatSample(c)}">
      <title>${esc(c.agent)} ${esc(c.ability)} — ${formatSample(c)}</title>
      <circle class="zone" cx="${X(c.hotspot.x)}" cy="${Y(c.hotspot.y)}" r="500"
        fill="${color}33" stroke="${color}"/>
      <circle cx="${X(c.hotspot.x)}" cy="${Y(c.hotspot.y)}" r="300" fill="${color}"/>
      <text x="${X(c.hotspot.x)}" y="${Y(c.hotspot.y)}" font-size="340">${i + 1}</text>
    </g>`;
  }).join("");
  $("map-wrap").innerHTML =
    `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${titleCase(state.map)} schematic setup map">
       <rect class="bounds-line" x="${pad}" y="${pad}" width="${w - pad * 2}" height="${h - pad * 2}"/>
       ${grid}${density}${sites}${chrome_}${secondary}${spots}
     </svg>`;
  $("map-title").textContent = `${titleCase(state.map)} — schematic`;
  document.querySelectorAll(".hotspot").forEach((el) => {
    const pick = () => { state.selected = Number(el.dataset.index); render(); };
    el.addEventListener("click", pick);
    el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") pick(); });
  });
}

function renderSelectedDetail(claims) {
  const c = claims[state.selected];
  if (!c) { $("selected-detail").innerHTML = ""; return; }
  const median = c.medianSetupS < 0
    ? `${Math.abs(c.medianSetupS).toFixed(0)}s before`
    : `${c.medianSetupS.toFixed(0)}s in`;
  $("selected-detail").innerHTML = `
    <div class="detail-title">Selected zone — ${esc(c.agent)} ${esc(c.ability)}
      <small>${formatSample(c)} · ${esc(siteText(c, meta.maps[state.map].sites))}</small></div>
    <div class="stat"><b>${median}</b><span>median first setup vs round start</span></div>
    <div class="stat"><b>${c.readyPct.toFixed(1)}%</b><span>ready at round start</span></div>
    <div class="stat"><b>${c.replace.toFixed(1)}%</b><span>re-placed in cast rounds</span></div>
    ${c.hotspot.aim ? `<div class="stat"><b>${c.hotspot.aim.within}/${c.hotspot.aim.rounds}</b><span>zone rounds faced the same way (within 15°)</span></div>` : ""}
    ${c.hotspot.base ? `<div class="stat"><b>${c.hotspot.base.share.toFixed(1)}%</b><span>league baseline in this zone (${c.hotspot.base.rounds}/${c.hotspot.base.n})</span></div>` : ""}`;
}

function renderClaims(claims, team) {
  const self = state.mode === "self";
  $("claims-title").textContent = self
    ? "Your most predictable setups"
    : `${team.name} — most predictable setups`;
  $("claims-sub").textContent =
    `${titleCase(state.map)} · ${state.side} · ranked by share of rounds, reliable samples first. ` +
    `Tap a card or a map marker.`;
  $("claims-empty").hidden = claims.length > 0;
  $("claims").innerHTML = claims.map((c, i) => `
    <li><button type="button" class="claim heat${heatBucket(c.hotspot.share)} ${c.small ? "small" : ""} ${i === state.selected ? "selected" : ""}" data-index="${i}">
      <span class="claim-top">
        <span><span class="claim-rank">#${i + 1}</span>
        <span class="claim-name">${esc(c.agent)} ${esc(c.ability)}</span></span>
        <span class="claim-share">${c.hotspot.share.toFixed(1)}%</span>
      </span>
      <span class="claim-sample">${c.hotspot.rounds}/${c.n} rounds</span>
      <span class="claim-meta">
        <span class="chip">${esc(siteText(c, meta.maps[state.map].sites))}</span>
        <span class="chip">re-place ${c.replace.toFixed(1)}%</span>
        <span class="chip">cast in ${c.castRounds}/${c.n} rounds</span>
        ${c.hotspot.aim ? `<span class="chip">facing ${c.hotspot.aim.within}/${c.hotspot.aim.rounds}</span>` : ""}
        ${c.hotspot.base ? `<span class="chip">league ${c.hotspot.base.share.toFixed(1)}%</span>` : ""}
        ${c.small ? `<span class="chip warn">small sample — under 20 rounds</span>` : ""}
      </span>
      <span class="claim-sentence" style="display:block">${esc(claimSentence(c, meta.maps[state.map].sites, { self }))}</span>
    </button></li>`).join("");
  document.querySelectorAll(".claim").forEach((el) =>
    el.addEventListener("click", () => { state.selected = Number(el.dataset.index); render(); }));
}

function renderAntiStrat(claims, team) {
  const self = state.mode === "self";
  const picks = antiStratPicks(claims);
  $("antistrat-title").textContent = self
    ? `Anti-strat card — what opponents see in ${team.name}`
    : `Anti-strat card — ${team.name} on ${titleCase(state.map)} (${state.side})`;
  lastCard = antiStratText(claims, meta.maps[state.map].sites, {
    teamName: team.name, map: titleCase(state.map), side: state.side, self,
  });
  if (!picks.length) {
    $("antistrat-body").innerHTML =
      `<p class="empty">Not enough reliable sample (20+ rounds per setup) to write an honest anti-strat for this selection.</p>`;
    return;
  }
  $("antistrat-body").innerHTML = picks.map((c, i) => `
    <div class="antistrat-step">
      <div class="step-no">${i + 1}</div>
      <p><strong>${self ? "Vary or fake" : "Clear first"}: ${esc(c.agent)} ${esc(c.ability)} zone ${esc(siteText(c, meta.maps[state.map].sites))}.</strong>
      <span class="sample">${formatSample(c)}</span><br>
      ${esc(timingText(c))}; ${esc(readyText(c))}; ${esc(replaceText(c))}.
      ${aimText(c) ? `${esc(aimText(c))}.` : ""}
      ${baselineText(c) ? `${esc(baselineText(c))} — ${c.hotspot.share - c.hotspot.base.share >= 20 ? "this is their habit, not the map's obvious spot" : "close to league habit, so expect it from anyone"}.` : ""}</p>
    </div>`).join("");
}

async function render() {
  const data = await loadMap(state.map);
  const team = renderTeamControls(data);
  renderAgentFilters(data);
  const claims = filterClaims(data.slices, {
    teamId: state.teamId, side: state.side, agent: state.agent, ability: state.ability,
  }, team.name).slice(0, 10);
  if (state.selected >= claims.length) state.selected = 0;
  document.querySelectorAll("[data-map]").forEach((b) =>
    b.classList.toggle("active", b.dataset.map === state.map));
  document.querySelectorAll("[data-side]").forEach((b) =>
    b.classList.toggle("active", b.dataset.side === state.side));
  $("mode-opponent").classList.toggle("active", state.mode === "opponent");
  $("mode-self").classList.toggle("active", state.mode === "self");
  $("mode-note").textContent = state.mode === "self"
    ? "Cloud9 GC is the fresh 2026 sample; Cloud9 (men) is 2025. This is what an opponent tool flags about you."
    : "Pick an opponent. See where their Sentinel setup lives.";
  renderMap(claims, data);
  renderSelectedDetail(claims);
  renderClaims(claims, team);
  renderAntiStrat(claims, team);
}

function bind() {
  $("export-print").addEventListener("click", () => window.print());
  $("export-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(lastCard);
      $("export-note").textContent = "Card copied.";
    } catch {
      $("export-note").textContent = "Copy blocked by the browser — use Print / save PDF.";
    }
  });
  $("mode-opponent").addEventListener("click", () => {
    state.mode = "opponent"; state.teamId = null; state.teamName = "Fnatic"; state.selected = 0; render();
  });
  $("mode-self").addEventListener("click", () => {
    state.mode = "self"; state.teamId = null; state.teamName = null; state.selected = 0; render();
  });
  document.querySelectorAll("[data-map]").forEach((b) =>
    b.addEventListener("click", () => { state.map = b.dataset.map; state.selected = 0; render(); }));
  document.querySelectorAll("[data-side]").forEach((b) =>
    b.addEventListener("click", () => { state.side = b.dataset.side; state.selected = 0; render(); }));
  $("team-select").addEventListener("change", (e) => {
    state.teamId = e.target.value; state.selected = 0; render();
  });
  $("team-search").addEventListener("change", async (e) => {
    const data = await loadMap(state.map);
    const found = visibleTeams(data).find(
      (t) => t.name.toLowerCase() === e.target.value.trim().toLowerCase());
    if (found) { state.teamId = found.id; state.selected = 0; render(); }
  });
  $("agent-filter").addEventListener("change", (e) => {
    state.agent = e.target.value; state.ability = "all"; state.selected = 0; render();
  });
  $("ability-filter").addEventListener("change", (e) => {
    state.ability = e.target.value; state.selected = 0; render();
  });
}

meta = await (await fetch("data/meta.json?v=20261227-export")).json();
renderEvidence();
bind();
await render();
