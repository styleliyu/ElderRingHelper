/**
 * Automated real-browser verification (Desktop 1440x900 + Mobile 390x844) via Chrome/Edge CDP.
 * Checks representative cases from docs/guides/CATALOG.md against the isolated candidate site,
 * captures screenshots into the ignored artifacts directory, and emits a structured JSON report.
 */
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

const args = process.argv.slice(2);
function getArg(name, fallback) {
  const idx = args.indexOf(`--${name}`);
  return idx >= 0 && args[idx + 1] ? args[idx + 1] : fallback;
}

const baseUrl = getArg("base-url", "http://127.0.0.1:18947").replace(/\/$/, "");
const cdpPort = Number(getArg("cdp-port", "9247"));
const outDir = getArg("out-dir", "artifacts/rag/catalog-repair/player-repair-v2/screenshots");

await mkdir(outDir, { recursive: true });

const tabs = await (await fetch(`http://127.0.0.1:${cdpPort}/json/list`)).json();
const pageTab = tabs.find(t => t.type === "page");
if (!pageTab) throw new Error(`No CDP page tab found on port ${cdpPort}`);

const socket = new WebSocket(pageTab.webSocketDebuggerUrl);
await new Promise(resolve => socket.addEventListener("open", resolve, { once: true }));

const pending = new Map();
let msgId = 0;
const networkLog = [];
const imageResponses = [];

socket.addEventListener("message", event => {
  const m = JSON.parse(event.data);
  if (m.method === "Network.requestWillBeSent") {
    const req = m.params.request;
    if (req.url.includes("/v1/catalog") || req.url.includes("/v1/search") || req.url.includes("/media/entry-images/")) {
      networkLog.push({
        type: "request",
        url: req.url,
        method: req.method,
        postData: req.postData ?? null,
        ts: Date.now(),
      });
    }
  }
  if (m.method === "Network.responseReceived") {
    const resp = m.params.response;
    if (resp.url.includes("/media/entry-images/")) {
      imageResponses.push({ url: resp.url, status: resp.status, mimeType: resp.mimeType });
    }
  }
  if (m.id && pending.has(m.id)) {
    const { resolve, reject } = pending.get(m.id);
    pending.delete(m.id);
    if (m.error) reject(new Error(JSON.stringify(m.error)));
    else resolve(m.result);
  }
});

function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++msgId;
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
}

async function evaluate(expression) {
  const res = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (res.exceptionDetails) {
    throw new Error(`Evaluate failed: ${JSON.stringify(res.exceptionDetails)}`);
  }
  return res.result?.value;
}

async function until(expression, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (await evaluate(expression)) return;
    await new Promise(r => setTimeout(r, 120));
  }
  throw new Error(`Timed out waiting for: ${expression}`);
}

async function setViewport(width, height, mobile = false) {
  await send("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor: 1,
    mobile,
  });
}

async function screenshot(name, fullPage = true) {
  const data = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: fullPage });
  const filePath = path.join(outDir, `${name}.png`);
  await writeFile(filePath, Buffer.from(data.data, "base64"));
  return filePath;
}

async function goto(url) {
  await send("Page.navigate", { url });
  await new Promise(r => setTimeout(r, 350));
}

await send("Page.enable");
await send("Network.enable");

const report = {
  base_url: baseUrl,
  scenarios: {},
  screenshots: {},
  image_responses_summary: {},
};

// ---------------------------------------------------------------------------
// 1. THT Weapons: Envoy's Greathorn (er:weapon:23030000) & Firespark Perfume Bottle (er:weapon:61500000)
// ---------------------------------------------------------------------------
for (const [vpName, width, height, mobile] of [
  ["desktop", 1440, 900, false],
  ["mobile", 390, 844, true],
]) {
  await setViewport(width, height, mobile);

  // 1a. Envoy's Greathorn
  await goto(`${baseUrl}/ui/?dataset=the-hollow-throne#/entry/${encodeURIComponent("er:weapon:23030000")}`);
  await until(`Boolean(document.querySelector('[data-section-kind="dataset_diff"]'))`);
  const greathorn = await evaluate(`(() => {
    const sec = document.querySelector('[data-section-kind="dataset_diff"]');
    const rows = [...sec.querySelectorAll('tbody tr')].map(tr => tr.textContent.replace(/\\s+/g, ' ').trim());
    const text = document.body.textContent || '';
    const hasRawParam = /(AtkParam_Pc#|Bullet#|residentSpEffectId|spEffectId|hitStopTime|spEffectMsgId)/.test(text);
    const overflow = document.documentElement.scrollWidth > window.innerWidth;
    const tocDiff = [...document.querySelectorAll('.detail-directory button')].some(b => b.textContent?.includes('差异对照'));
    return { rows, rowCount: rows.length, hasRawParam, overflow, tocDiff, heading: document.querySelector('.entry-heading h1')?.textContent };
  })()`);
  assert.equal(greathorn.hasRawParam, false, `Greathorn (${vpName}) leaked raw params`);
  assert.equal(greathorn.overflow, false, `Greathorn (${vpName}) horizontal overflow`);
  assert.equal(greathorn.rowCount, 2, `Greathorn (${vpName}) expected 2 public diff rows, got ${greathorn.rowCount}: ${JSON.stringify(greathorn.rows)}`);
  report.screenshots[`greathorn_${vpName}`] = await screenshot(`greathorn-${vpName}`, true);
  report.scenarios[`greathorn_${vpName}`] = greathorn;

  // 1b. Firespark Perfume Bottle (492 Bullet# rows -> badge kept, diff section & TOC omitted)
  await goto(`${baseUrl}/ui/?dataset=the-hollow-throne#/entry/${encodeURIComponent("er:weapon:61500000")}`);
  await until(`Boolean(document.querySelector('.entry-heading h1'))`);
  await new Promise(r => setTimeout(r, 400));
  const perfume = await evaluate(`(() => {
    const sec = document.querySelector('[data-section-kind="dataset_diff"]');
    const tocDiff = [...document.querySelectorAll('.detail-directory button')].some(b => b.textContent?.includes('差异对照'));
    const badge = document.querySelector('.entry-heading .detail-tag--mod-diff')?.textContent?.trim() ?? null;
    const text = document.body.textContent || '';
    const hasRawParam = /(AtkParam_Pc#|Bullet#|residentSpEffectId|spEffectId|hitStopTime)/.test(text);
    const overflow = document.documentElement.scrollWidth > window.innerWidth;
    return { hasDiffSection: Boolean(sec), hasDiffToc: tocDiff, badge, hasRawParam, overflow, heading: document.querySelector('.entry-heading h1')?.textContent };
  })()`);
  assert.equal(perfume.hasDiffSection, false, `Firespark (${vpName}) should omit empty diff table`);
  assert.equal(perfume.hasDiffToc, false, `Firespark (${vpName}) should omit diff TOC anchor`);
  assert.equal(perfume.badge, "Mod 改动", `Firespark (${vpName}) must retain Mod 改动 badge`);
  assert.equal(perfume.hasRawParam, false, `Firespark (${vpName}) leaked raw params`);
  assert.equal(perfume.overflow, false, `Firespark (${vpName}) horizontal overflow`);
  report.screenshots[`firespark_${vpName}`] = await screenshot(`firespark-${vpName}`, true);
  report.scenarios[`firespark_${vpName}`] = perfume;

  // 2. Vanilla Shotel (er:weapon:7510000): lore intact, single "暂未确认获取方式。", feedback preserved, zero audit phrasing
  await goto(`${baseUrl}/ui/#/entry/${encodeURIComponent("er:weapon:7510000")}`);
  await until(`Boolean(document.querySelector('[data-section-kind="acquisition"]'))`);
  await new Promise(r => setTimeout(r, 400));
  const shotel = await evaluate(`(() => {
    const acq = document.querySelector('[data-section-kind="acquisition"]');
    const text = document.body.textContent || '';
    const acqText = acq?.textContent || '';
    const unconfirmedMatches = (acqText.match(/暂未确认获取方式。/g) || []).length;
    const hasAuditLeak = /(已核对发放根|连续奖励行|同组奖励记录|发放根|尚未核验|地点待核实)/.test(text);
    const hasCards = Boolean(acq?.querySelector('.acquisition-list'));
    const hasFeedback = Boolean(acq?.querySelector('[data-feedback-section="acquisition"], .entry-feedback-trigger'));
    const overflow = document.documentElement.scrollWidth > window.innerWidth;
    return {
      heading: document.querySelector('.entry-heading h1')?.textContent,
      unconfirmedMatches,
      hasAuditLeak,
      hasCards,
      hasFeedback,
      overflow,
      acqText: acqText.replace(/\\s+/g, ' ').trim(),
    };
  })()`);
  assert.equal(shotel.unconfirmedMatches, 1, `Shotel (${vpName}) must show 暂未确认获取方式。 exactly once`);
  assert.equal(shotel.hasAuditLeak, false, `Shotel (${vpName}) leaked audit language`);
  assert.equal(shotel.hasCards, false, `Shotel (${vpName}) must not render empty acquisition card`);
  assert.equal(shotel.overflow, false, `Shotel (${vpName}) horizontal overflow`);
  report.screenshots[`shotel_${vpName}`] = await screenshot(`shotel-${vpName}`, true);
  report.scenarios[`shotel_${vpName}`] = shotel;
}

// ---------------------------------------------------------------------------
// 3. Three-dataset Mechanics browsing, detail open, return, and cross-category mod_diff switching
// ---------------------------------------------------------------------------
await setViewport(1440, 900, false);

for (const [ds, queryPrefix, expectedMin, mustContain] of [
  ["eldenring", "", 10, "幽影树庇佑"],
  ["convergence", "?dataset=convergence", 18, "钥石"],
  ["the-hollow-throne", "?dataset=the-hollow-throne", 13, "百相化身系统"],
]) {
  await goto(`${baseUrl}/ui/${queryPrefix}#/search?type=mechanic&category=mechanics`);
  await until(`document.querySelectorAll('.catalog-results > li').length >= ${expectedMin}`);
  const mechList = await evaluate(`(() => {
    const items = [...document.querySelectorAll('.catalog-results .result-link')].map(a => a.textContent.trim());
    const heading = document.querySelector('.search-results h2')?.textContent?.trim();
    const overflow = document.documentElement.scrollWidth > window.innerWidth;
    return { count: items.length, heading, items, overflow };
  })()`);
  assert(mechList.items.some(t => t.includes(mustContain)), `${ds} mechanics missing ${mustContain}`);
  assert.equal(mechList.overflow, false, `${ds} mechanics list overflow`);
  report.screenshots[`mechanics_${ds}_desktop`] = await screenshot(`mechanics-${ds}-desktop`, false);

  // Open first mechanic detail & verify back to list
  await evaluate(`document.querySelector('.catalog-results .result-link').click()`);
  await until(`Boolean(document.querySelector('.entry-heading h1'))`);
  const detailName = await evaluate(`document.querySelector('.entry-heading h1')?.textContent?.trim()`);
  await evaluate(`document.querySelector('.entry-back')?.click()`);
  await until(`document.querySelectorAll('.catalog-results > li').length >= ${expectedMin}`);
  report.scenarios[`mechanics_${ds}`] = { ...mechList, openedDetail: detailName };
}

// Cross-category mod_diff test: THT weapons (mod_diff=changed) -> locations (no mod_diff -> auto suspend) -> weapons (auto restore)
// And also weapons (mod_diff=changed) -> mechanics (has 13 changed -> stays active with 13 items!)
networkLog.length = 0;
await goto(`${baseUrl}/ui/?dataset=the-hollow-throne#/search?type=weapon&type=shield&type=ammo&category=weapons&mod_diff=changed`);
await until(`document.querySelectorAll('.catalog-results > li').length > 0`);
const wepCountBefore = await evaluate(`document.querySelector('.search-results h2')?.textContent?.trim()`);

// Switch weapons -> mechanics (all 13 THT mechanics have mod_diff added/modified -> should show 13!)
await evaluate(`(() => { const r = document.querySelector('input[name="category"][value="mechanics"]'); r.checked = true; r.dispatchEvent(new Event('change', { bubbles: true })); })()`);
await until(`document.querySelectorAll('.catalog-results > li').length === 13`);
const mechChanged = await evaluate(`({ heading: document.querySelector('.search-results h2')?.textContent?.trim(), modDiff: document.querySelector('select[name="mod_diff"]')?.value, hash: location.hash })`);

// Switch mechanics -> creatures (THT creatures only have partial diff, no comparable added/modified/unchanged -> auto-suspend mod_diff & show 230 creatures!)
await evaluate(`(() => { const r = document.querySelector('input[name="category"][value="creatures"]'); r.checked = true; r.dispatchEvent(new Event('change', { bubbles: true })); })()`);
await until(`(document.querySelector('.search-results h2')?.textContent || '').includes('230') && document.querySelector('select[name="mod_diff"]')?.disabled === true`);
const creaturesSuspended = await evaluate(`({
  heading: document.querySelector('.search-results h2')?.textContent?.trim(),
  modDiffDisabled: document.querySelector('select[name="mod_diff"]')?.disabled,
  modDiffValue: document.querySelector('select[name="mod_diff"]')?.value,
  notice: document.querySelector('.filter-notice')?.textContent?.trim(),
  hash: location.hash,
})`);
report.screenshots["cross_category_suspended"] = await screenshot("cross-category-suspended-desktop", false);

// Switch creatures -> weapons (must automatically restore mod_diff=changed!)
await evaluate(`(() => { const r = document.querySelector('input[name="category"][value="weapons"]'); r.checked = true; r.dispatchEvent(new Event('change', { bubbles: true })); })()`);
await until(`document.querySelector('select[name="mod_diff"]')?.value === 'changed' && (document.querySelector('.search-results h2')?.textContent || '').includes('499')`);
const wepRestored = await evaluate(`({
  heading: document.querySelector('.search-results h2')?.textContent?.trim(),
  modDiffDisabled: document.querySelector('select[name="mod_diff"]')?.disabled,
  modDiffValue: document.querySelector('select[name="mod_diff"]')?.value,
  hash: location.hash,
})`);
assert.equal(wepRestored.modDiffValue, "changed", "mod_diff should auto-restore on switching back to weapons");
report.scenarios.cross_category_switching = {
  wepCountBefore,
  mechChanged,
  creaturesSuspended,
  wepRestored,
  catalogRequests: networkLog.filter(r => r.url.includes("/v1/catalog")).map(r => ({ url: r.url, body: r.postData })),
};

// ---------------------------------------------------------------------------
// 4. Mod Skill images (THT & Convergence) + three screenshot skill examples (1038, 5510, 219)
// ---------------------------------------------------------------------------
for (const [ds, qp] of [
  ["the-hollow-throne", "?dataset=the-hollow-throne"],
  ["convergence", "?dataset=convergence"],
]) {
  await goto(`${baseUrl}/ui/${qp}#/search?type=skill&category=arts`);
  await until(`document.querySelectorAll('.catalog-results > li').length > 0`);
  await new Promise(r => setTimeout(r, 800));
  const skillList = await evaluate(`(() => {
    const imgs = [...document.querySelectorAll('.catalog-results img')];
    const loaded = imgs.filter(img => img.complete && img.naturalWidth > 0).length;
    return {
      heading: document.querySelector('.search-results h2')?.textContent?.trim(),
      rows: document.querySelectorAll('.catalog-results > li').length,
      imgCount: imgs.length,
      loadedImgCount: loaded,
      overflow: document.documentElement.scrollWidth > window.innerWidth,
    };
  })()`);
  assert(skillList.loadedImgCount > 0, `${ds} skill list must display loaded images`);
  assert.equal(skillList.overflow, false, `${ds} skill list overflow`);
  report.screenshots[`skills_${ds}_desktop`] = await screenshot(`skills-${ds}-desktop`, false);
  report.scenarios[`skills_list_${ds}`] = skillList;
}

// Check the 3 specific THT skill examples: 1038 (Destined Death), 5510 (Scattershot Throw / Claws of Night), 219 (Carian Sovereignty / 威乎卡利亚)
const skillSamples = {};
for (const sid of ["er:skill:1038", "er:skill:5510", "er:skill:219"]) {
  await goto(`${baseUrl}/ui/?dataset=the-hollow-throne#/entry/${encodeURIComponent(sid)}`);
  await until(`Boolean(document.querySelector('.entry-heading h1'))`);
  await new Promise(r => setTimeout(r, 500));
  const info = await evaluate(`(() => {
    const img = document.querySelector('.entry-picture img');
    const diffRows = [...document.querySelectorAll('[data-section-kind="dataset_diff"] tbody tr')].map(tr => tr.textContent.replace(/\\s+/g, ' ').trim());
    return {
      heading: document.querySelector('.entry-heading h1')?.textContent?.trim(),
      hasImg: Boolean(img),
      src: img?.getAttribute('src') ?? null,
      naturalWidth: img?.naturalWidth ?? 0,
      diffRows,
      overflow: document.documentElement.scrollWidth > window.innerWidth,
    };
  })()`);
  skillSamples[sid] = info;
  report.screenshots[`tht_${sid.replace(/:/g, "_")}`] = await screenshot(`tht-${sid.replace(/:/g, "-")}-desktop`, false);
}
assert(skillSamples["er:skill:1038"].hasImg && skillSamples["er:skill:1038"].naturalWidth > 0, "er:skill:1038 must have loaded image");
assert(!skillSamples["er:skill:1038"].diffRows.some(r => r.includes("-1") || r.includes("+61")), `er:skill:1038 leaked -1 sentinel: ${JSON.stringify(skillSamples["er:skill:1038"].diffRows)}`);
assert(skillSamples["er:skill:5510"].hasImg && skillSamples["er:skill:5510"].naturalWidth > 0, "er:skill:5510 must have loaded image");
assert.equal(skillSamples["er:skill:219"].hasImg, false, "er:skill:219 (replaced Ash er:gem:21900 without native icon) must stay unmapped");
report.scenarios.tht_skill_samples = skillSamples;

// Check Convergence sorcery & incantation list images (newly extracted from 00_solo!)
await goto(`${baseUrl}/ui/?dataset=convergence#/search?type=sorcery&type=incantation&category=spells`);
await until(`document.querySelectorAll('.catalog-results > li').length >= 30`);
await evaluate(`document.querySelector('.catalog-results')?.scrollIntoView({ block: 'start' })`);
await until(`(() => { const imgs = [...document.querySelectorAll('.catalog-results img')]; return imgs.length >= 25 && imgs.filter(img => img.complete && img.naturalWidth > 0).length >= 10; })()`);
await new Promise(r => setTimeout(r, 600));
const convSpells = await evaluate(`(() => {
  const imgs = [...document.querySelectorAll('.catalog-results img')];
  const loaded = imgs.filter(img => img.complete && img.naturalWidth > 0).length;
  return {
    heading: document.querySelector('.search-results h2')?.textContent?.trim(),
    rows: document.querySelectorAll('.catalog-results > li').length,
    imgCount: imgs.length,
    loadedImgCount: loaded,
    overflow: document.documentElement.scrollWidth > window.innerWidth,
  };
})()`);
assert(convSpells.imgCount >= 28 && convSpells.loadedImgCount >= 10, `Convergence spells should have high image coverage, got imgCount=${convSpells.imgCount} loaded=${convSpells.loadedImgCount}`);
report.screenshots.convergence_spells_desktop = await screenshot("convergence-spells-desktop", false);
report.scenarios.convergence_spells = convSpells;

// Also open a Convergence native-icon sorcery detail (er:goods:2004310 三重冰雷) and verify 1024px detail image!
await goto(`${baseUrl}/ui/?dataset=convergence#/entry/${encodeURIComponent("er:goods:2004310")}`);
await until(`document.querySelector('.entry-picture img')?.naturalWidth >= 160`);
const convSpellDetail = await evaluate(`(() => {
  const img = document.querySelector('.entry-picture img');
  return {
    heading: document.querySelector('.entry-heading h1')?.textContent?.trim(),
    src: img?.getAttribute('src') ?? null,
    naturalWidth: img?.naturalWidth ?? 0,
    overflow: document.documentElement.scrollWidth > window.innerWidth,
  };
})()`);
assert(convSpellDetail.naturalWidth >= 512, `Convergence native spell detail image should load high-res, got ${convSpellDetail.naturalWidth}`);
report.screenshots.convergence_spell_detail = await screenshot("convergence-spell-detail-desktop", false);
report.scenarios.convergence_spell_detail = convSpellDetail;

// Mobile narrow-viewport check for mechanics & skills
await setViewport(390, 844, true);
await goto(`${baseUrl}/ui/?dataset=the-hollow-throne#/search?type=skill&category=arts`);
await until(`document.querySelectorAll('.catalog-results > li').length > 0`);
await new Promise(r => setTimeout(r, 600));
const mobileSkills = await evaluate(`({ rows: document.querySelectorAll('.catalog-results > li').length, overflow: document.documentElement.scrollWidth > window.innerWidth })`);
assert.equal(mobileSkills.overflow, false, "Mobile THT skills overflow");
report.screenshots.skills_tht_mobile = await screenshot("skills-tht-mobile", false);
report.scenarios.skills_tht_mobile = mobileSkills;

const badImages = imageResponses.filter(r => r.status !== 200);
report.image_responses_summary = {
  total_observed: imageResponses.length,
  http_200: imageResponses.length - badImages.length,
  failed: badImages,
};
assert.equal(badImages.length, 0, `Image HTTP errors: ${JSON.stringify(badImages)}`);

await writeFile(path.join(outDir, "browser-report.json"), JSON.stringify(report, null, 2) + "\n", "utf8");
console.log(JSON.stringify({ status: "PASS", screenshots: Object.keys(report.screenshots).length, images_200: report.image_responses_summary.http_200 }, null, 2));
socket.close();
