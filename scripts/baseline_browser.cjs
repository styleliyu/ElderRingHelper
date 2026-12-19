// Local Edge only. PW points to an existing Playwright installation.
const {chromium} = require(process.env.PW || "playwright");
const fs = require("node:fs");
const [origin, output] = process.argv.slice(2);

async function measure() {
  const browser = await chromium.launch({channel:"msedge"});
  const rows = [];
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(30000);
    for (let round = 0; round < 3; round++) {
      await page.goto(origin + "/ui/?lang=en");
      await page.locator(".dataset-selector select").waitFor();
      await page.locator(".result-link").first().waitFor();
      for (const [action, name, query, target] of [
        ["armor", "eldenring", "盗贼腕套", "er:protector:930200"],
        ["english", "eldenring", "Axe Talisman", "er:accessory:2130"],
        ["spell", "eldenring", "黑夜彗星", "er:goods:4620"],
        ["switch", "convergence", "黑夜彗星", "er:goods:4620"],
        ["english", "convergence", "Fire Serpent", "er:goods:2007800"],
        ["armor", "convergence", "Crimson Hood", "er:protector:740000"],
        ["mod", "convergence", "祖灵秘宝", "er:accessory:9240"],
        ["weapon", "convergence", "彼岸灯火剑", "er:weapon:9090000"],
        ["skill", "convergence", "猎犬步法", "er:skill:801"],
        ["switch", "eldenring", "猎犬步法", "er:skill:801"],
        ["weapon", "eldenring", "孤牢大剑", "er:weapon:3550000"],
        ["shield", "eldenring", "献斗突刺盾", "er:weapon:62520000"],
        ["description", "eldenring", "有没有减少坠落伤害的护符", "er:accessory:6040"],
        ["switch", "convergence", "有没有减少坠落伤害的护符", "er:accessory:6040"],
      ]) {
        console.log(round, action, name, query);
        const input = page.locator("input[type=search]").first();
        if (action !== "switch") await input.fill(query);
        const endpoint = (name === "eldenring" ? "" : "/datasets/convergence") + "/v1/search";
        const response = page.waitForResponse(r => new URL(r.url()).pathname === endpoint &&
          r.request().postDataJSON()?.query === query);
        const begin = performance.now();
        if (action === "switch") await page.locator(".dataset-selector select").selectOption(name);
        else await input.press("Enter");
        const result = await response;
        if (!result.ok()) throw Error("search failed " + result.status());
        const body = await result.json();
        const httpMs = performance.now() - begin;
        await page.locator(`.app-shell[data-dataset="${name}"] .result-link[href*="${encodeURIComponent(target)}"]`).first().waitFor();
        await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true)))));
        rows.push({round, action, name, query, build:body.build_id, responseMs:httpMs, visibleMs:performance.now()-begin});
      }
    }
    fs.writeFileSync(output, JSON.stringify({browser:browser.version(),rows}, null, 2),{flag:"wx"});
  } finally {
    await browser.close();
  }
}
measure().catch(error => { console.error(error); process.exitCode = 1; });
