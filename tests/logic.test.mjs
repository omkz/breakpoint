import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  filterClaims, formatSample, claimSentence, antiStratPicks, heatBucket,
  siteText,
} from "../js/logic.js";

const lotus = JSON.parse(readFileSync(new URL("../data/lotus.json", import.meta.url)));
const meta = JSON.parse(readFileSync(new URL("../data/meta.json", import.meta.url)));
const teamId = (name) => lotus.teams.find((t) => t.name === name).id;
const claimsFor = (name) => filterClaims(
  lotus.slices, { teamId: teamId(name), side: "defense" }, name);

test("Fnatic Lotus defense top claim is Killjoy turret 41/48 · 85.4%", () => {
  const [top] = claimsFor("Fnatic");
  assert.equal(top.agent, "Killjoy");
  assert.equal(top.ability, "Turret");
  assert.equal(formatSample(top), "41/48 rounds · 85.4%");
});

test("SK Nebula trademark claim is 97/117 · 82.9% and stays broken", () => {
  const c = claimsFor("SK Nebula").find((x) => x.ability === "Trademark");
  assert.equal(formatSample(c), "97/117 rounds · 82.9%");
  assert.match(claimSentence(c, meta.maps.lotus.sites), /stays broken/);
});

test("Cloud9 Lotus Deadlock sonic-sensor is 24/34 · 70.6%", () => {
  const c = claimsFor("Cloud9").find((x) => x.ability === "Sonic Sensor");
  assert.equal(formatSample(c), "24/34 rounds · 70.6%");
});

test("small samples rank after reliable ones and leave the anti-strat", () => {
  const claims = claimsFor("Fnatic");
  const firstSmall = claims.findIndex((c) => c.small);
  if (firstSmall >= 0) assert.ok(claims.slice(firstSmall).every((c) => c.small));
  assert.ok(antiStratPicks(claims).every((c) => !c.small));
});

test("site letters are calibrated A/B/C on both maps", () => {
  // Plant-cluster order in meta.json; letters matched to official
  // callout coordinates (2-7 m away), see prep_data.py.
  assert.deepEqual(meta.maps.haven.sites.map((s) => s.label), ["C", "A", "B"]);
  assert.deepEqual(meta.maps.lotus.sites.map((s) => s.label), ["A", "C", "B"]);
  const [top] = claimsFor("Fnatic");
  assert.match(siteText(top, meta.maps.lotus.sites), /^near [ABC] site \(\d+ m\)$/);
  assert.doesNotMatch(claimSentence(top, meta.maps.lotus.sites), /Site \d/);
});

test("heat buckets", () => {
  assert.equal(heatBucket(85.4), 3);
  assert.equal(heatBucket(50), 2);
  assert.equal(heatBucket(35), 1);
  assert.equal(heatBucket(10), 0);
});

test("facing consistency carries its own n/N (Fnatic turret 40/41)", async () => {
  const { aimText, baselineText, habitGap } = await import("../js/logic.js");
  const [top] = claimsFor("Fnatic");
  assert.equal(top.hotspot.aim.within, 40);
  assert.equal(top.hotspot.aim.rounds, 41);
  assert.match(aimText(top), /40\/41 zone rounds \(97\.6% within 15°\)/);
  assert.match(baselineText(top), /229\/367 rounds \(62\.4%\)/);
  assert.ok(habitGap(top) > 20);
});

test("every shipped hotspot carries aim, nearly all carry a baseline", () => {
  for (const name of ["lotus", "haven"]) {
    const data = JSON.parse(readFileSync(new URL(`../data/${name}.json`, import.meta.url)));
    const hotspots = data.slices.flatMap((s) => s.hotspots);
    assert.ok(hotspots.every((h) => h.aim && h.aim.rounds === h.rounds));
    assert.ok(hotspots.filter((h) => h.base).length / hotspots.length > 0.99);
  }
});

test("anti-strat card exports as plain text with n/N", async () => {
  const { antiStratText } = await import("../js/logic.js");
  const text = antiStratText(claimsFor("Fnatic"), meta.maps.lotus.sites,
    { teamName: "Fnatic", map: "Lotus", side: "defense" });
  assert.match(text, /Anti-strat card — Fnatic on Lotus \(defense\)/);
  assert.match(text, /Clear first: Killjoy Turret zone near B site \(\d+ m\) — 41\/48 rounds · 85\.4%/);
  assert.match(text, /40\/41 zone rounds/);
  assert.match(text, /other teams use this zone in 229\/367 rounds/);
});
