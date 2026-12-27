// Pure claim logic for Breakpoint.
// Kept dependency-free so it can be unit-tested with `node --test`.

export const SMALL_SAMPLE_N = 20;

export function isSmallSample(slice) {
  return slice.n < SMALL_SAMPLE_N;
}

/** Top hotspot of a slice as a claim object. */
export function topClaim(slice, teamName) {
  const h = slice.hotspots[0];
  return { ...slice, teamName, hotspot: h, small: isSmallSample(slice) };
}

/**
 * Filter slices to claims for one team/side, optionally one agent/ability.
 * Reliable samples (n >= 20) rank first by share; small samples follow,
 * muted in the UI, never hidden.
 */
export function filterClaims(slices, { teamId, side, agent = "all", ability = "all" }, teamName) {
  return slices
    .filter((s) => s.team === teamId && s.side === side)
    .filter((s) => agent === "all" || s.agent === agent)
    .filter((s) => ability === "all" || s.ability === ability)
    .map((s) => topClaim(s, teamName))
    .sort((a, b) =>
      (a.small - b.small) || (b.hotspot.share - a.hotspot.share) || (b.n - a.n));
}

/** "41/48 rounds · 85.4%" — every claim carries its sample size. */
export function formatSample(claim) {
  return `${claim.hotspot.rounds}/${claim.n} rounds · ${claim.hotspot.share.toFixed(1)}%`;
}

export function timingText(claim) {
  const m = claim.medianSetupS;
  if (m === null || m === undefined) return "timing n/a";
  if (m < 0) return `set ${Math.abs(m).toFixed(0)}s before round start (median)`;
  if (m <= 15) return `set ${m.toFixed(0)}s into the round (median)`;
  return `reactive: first set ${m.toFixed(0)}s into the round (median)`;
}

export function readyText(claim) {
  return `ready at round start in ${claim.readyPct.toFixed(1)}% of cast rounds`;
}

/** Re-placement = rounds with more than one cast of the ability. */
export function replaceText(claim) {
  const r = claim.replace;
  if (r < 10) return `re-placed in only ${r.toFixed(1)}% of cast rounds — break it once and it stays broken`;
  if (r > 70) return `re-placed in ${r.toFixed(1)}% of cast rounds — trigger it early, it comes back`;
  return `re-placed in ${r.toFixed(1)}% of cast rounds — expect a second one later`;
}

/**
 * Nearest site anchor. Letters are calibrated: each plant-cluster
 * centroid sits 2-7 m from the official "Site" callout coordinate
 * for that letter (see prep_data.py SITE_CALLOUTS).
 */
export function nearestSite(claim, sites) {
  let best = null;
  sites.forEach((site, i) => {
    const d = Math.hypot(claim.hotspot.x - site.x, claim.hotspot.y - site.y) / 100;
    if (!best || d < best.distanceM) {
      best = { index: i + 1, label: site.label || String(i + 1), distanceM: d, site };
    }
  });
  return best;
}

export function siteText(claim, sites) {
  const near = nearestSite(claim, sites);
  return `near ${near.label} site (${near.distanceM.toFixed(0)} m)`;
}

/** One plain coach sentence generated from the numbers. */
export function claimSentence(claim, sites, { self = false } = {}) {
  const verb = self ? "You set" : `${claim.teamName} set`;
  const what = `the ${claim.agent} ${claim.ability} zone ${siteText(claim, sites)}`;
  return `${verb} ${what} in ${formatSample(claim)} on ${claim.side}. ` +
    `It is ${timingText(claim)}, ${readyText(claim)}, and ${replaceText(claim)}.`;
}

/** Anti-strat picks: top reliable claims, one per agent+ability. */
export function antiStratPicks(claims, limit = 3) {
  const seen = new Set();
  const picks = [];
  for (const c of claims) {
    if (c.small) continue;
    const key = `${c.agent}|${c.ability}`;
    if (seen.has(key)) continue;
    seen.add(key);
    picks.push(c);
    if (picks.length >= limit) break;
  }
  return picks;
}

/** Share -> heat bucket 0..3 for map colour. */
export function heatBucket(share) {
  if (share >= 70) return 3;
  if (share >= 50) return 2;
  if (share >= 35) return 1;
  return 0;
}

/**
 * Facing consistency: hotspot rounds where the caster faced within
 * 15 degrees of the zone's mean facing direction. This is the
 * player's view direction at cast time, not the placed object's
 * own orientation.
 */
export function aimText(claim) {
  const a = claim.hotspot.aim;
  if (!a) return null;
  return `caster faced the same way in ${a.within}/${a.rounds} zone rounds (${a.pct.toFixed(1)}% within 15°)`;
}

/** League baseline: same zone, same ability, every other team. */
export function baselineText(claim) {
  const b = claim.hotspot.base;
  if (!b) return null;
  return `other teams use this zone in ${b.rounds}/${b.n} rounds (${b.share.toFixed(1)}%)`;
}

/** Habit gap in percentage points: team share minus league baseline. */
export function habitGap(claim) {
  const b = claim.hotspot.base;
  if (!b) return null;
  return claim.hotspot.share - b.share;
}

/** One-page anti-strat card as plain text, for copy/print export. */
export function antiStratText(claims, sites, { teamName, map, side, self = false }) {
  const picks = antiStratPicks(claims);
  const title = self
    ? `Anti-strat card — what opponents see in ${teamName}`
    : `Anti-strat card — ${teamName} on ${map} (${side})`;
  if (!picks.length) return `${title}\n\nNot enough reliable sample (20+ rounds per setup) for an honest anti-strat.`;
  const lines = [title, "Breakpoint — the setup a coach must break", ""];
  picks.forEach((c, i) => {
    lines.push(`${i + 1}. ${self ? "Vary or fake" : "Clear first"}: ${c.agent} ${c.ability} zone ${siteText(c, sites)} — ${formatSample(c)}`);
    lines.push(`   ${timingText(c)}; ${readyText(c)}; ${replaceText(c)}.`);
    const aim = aimText(c);
    if (aim) lines.push(`   ${aim}.`);
    const base = baselineText(c);
    if (base) lines.push(`   ${base}.`);
    lines.push("");
  });
  lines.push("Every share is rounds with a cast in a fixed 5 m zone over rounds the team fielded that agent on that side/map.");
  return lines.join("\n");
}
