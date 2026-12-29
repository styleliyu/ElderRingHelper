import { gzipSync } from "node:zlib";
import { readFile, readdir } from "node:fs/promises";
import { extname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";

const root = fileURLToPath(new URL("..", import.meta.url));
const args = process.argv.slice(2);
if (args.length && (args.length !== 2 || args[0] !== "--outDir" || !args[1])) {
  throw new Error("Usage: node scripts/audit-release.mjs [--outDir <directory>]");
}
const dist = args.length ? resolve(args[1]) : join(root, "dist");
const budgets = { javascript: 250_000, home: 500_000, site: 800_000 };
const packageJson = JSON.parse(await readFile(join(root, "package.json"), "utf8"));
const lock = JSON.parse(await readFile(join(root, "package-lock.json"), "utf8"));
const allowedLicenses = new Set(["MIT", "Apache-2.0", "ISC", "BSD-2-Clause", "BSD-3-Clause"]);
const isScript = file => /\.[cm]?js$/i.test(file);
const budgeted = file => isScript(file) || /\.(?:css|html?)$/i.test(file);
const forbiddenPublishPatterns = [
  { name: "windows absolute path", pattern: /(?:^|[\s"'`(])(?:[A-Za-z]:[\\/])[^\s"'`)]+/u },
  { name: "local user path", pattern: /(?:file:\/\/|\/Users\/|\/home\/)[^\s"'`)]+/iu },
  { name: "local data root", pattern: /ELDEN_RAG_DATA_ROOT/u },
  { name: "local parameter record id", pattern: /local_param_row_id|EquipParam(?:Weapon|Protector|Goods|Accessory):\d+/u },
  { name: "credential marker", pattern: /(?:api[_-]?key|authorization|bearer)\s*[:=]/iu },
  { name: "private key", pattern: /-----BEGIN [A-Z ]*PRIVATE KEY-----/u },
];
const declared = { ...packageJson.dependencies, ...packageJson.devDependencies };
const directDependencies = [];

for (const [name, expectedVersion] of Object.entries(declared)) {
  const key = `node_modules/${name}`;
  const installed = lock.packages?.[key];
  if (!installed) throw new Error(`direct dependency missing from lock: ${name}`);
  if (installed.version !== expectedVersion) {
    throw new Error(`${name}: lock has ${installed.version}, expected exact ${expectedVersion}`);
  }
  if (!allowedLicenses.has(installed.license)) {
    throw new Error(`${name}: unapproved or missing license ${installed.license ?? "unknown"}`);
  }
  directDependencies.push({ name, version: installed.version, license: installed.license });
}

if (declared.cytoscape || lock.packages?.["node_modules/cytoscape"]) {
  throw new Error("The native relationship graph must not ship the Cytoscape runtime");
}
for (const name of Object.keys(packageJson.dependencies ?? {})) await import(name);

async function filesUnder(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) files.push(...await filesUnder(path));
    else files.push(path);
  }
  return files;
}

const assets = [];
let totalGzip = 0;
let scannedPublishFiles = 0;
const distFiles = await filesUnder(dist);
for (const path of distFiles) {
  const suffix = extname(path).toLowerCase();
  if (suffix === ".map") throw new Error(`${relative(dist, path)}: source maps are not publishable`);
  if (!budgeted(path) && suffix !== ".json") continue;
  const contents = await readFile(path);
  const text = contents.toString("utf8");
  scannedPublishFiles += 1;
  for (const { name, pattern } of forbiddenPublishPatterns) {
    if (pattern.test(text)) throw new Error(`${relative(dist, path)}: ${name} crossed the static publish boundary`);
  }
  if (!budgeted(path)) continue;
  const gzipBytes = gzipSync(contents).byteLength;
  const bytes = contents.byteLength;
  if (isScript(path) && gzipBytes > budgets.javascript) {
    throw new Error(`${relative(dist, path)} exceeds 250 kB gzip JavaScript budget (${gzipBytes} B)`);
  }
  totalGzip += gzipBytes;
  assets.push({ file: relative(dist, path).replaceAll("\\", "/"), bytes, gzipBytes });
}
const licensePath = join(dist, "third-party-licenses.json");
JSON.parse(await readFile(licensePath, "utf8"));
if (!distFiles.includes(join(dist, "index.html"))) throw new Error("dist/index.html is missing");

// Only named route changes and user actions can defer a dynamic import. New imports count toward home by default.
const onDemand = new Set([
  "article", "article-body", "map", "mod-lists", "shared", "tools", "workshop", "world-data",
  "src/api/enchantable-weapons.ts", "src/boss-resistances.ts", "src/entry-detail/mechanic-physick.ts",
  "src/integrations/page.ts", "src/saved-workshops.ts", "src/search/multi-icon-dialog.ts",
]);
const manifest = JSON.parse(await readFile(join(dist, ".vite", "manifest.json"), "utf8"));
const sizes = new Map(assets.map(asset => [asset.file, asset.gzipBytes]));
const scripts = new Map();
for (const [key, chunk] of Object.entries(manifest)) {
  if (!isScript(chunk.file)) continue;
  if (scripts.has(chunk.file)) throw new Error(`Duplicate script in manifest: ${chunk.file}`);
  scripts.set(chunk.file, key);
}
if (!manifest["index.html"]?.isEntry) throw new Error("Missing HTML entry in Vite manifest");

const initial = new Set(["index.html"]);
const roots = new Set(["index.html"]);
const html = JSDOM.fragment(await readFile(join(dist, "index.html"), "utf8"));
const selector = 'script[src],link[rel~="stylesheet"],link[rel~="modulepreload"],link[rel~="preload"]:is([as="style"],[as="script"])';
for (const tag of html.querySelectorAll(selector)) {
  const ref = tag.getAttribute("src") ?? tag.getAttribute("href");
  const url = new URL(ref, "https://build.invalid/ui/");
  const file = url.pathname.slice("/ui/".length);
  if (!url.href.startsWith("https://build.invalid/ui/") || !sizes.has(file)) throw new Error(`Unbudgeted HTML resource: ${ref}`);
  initial.add(file);
  if (isScript(file)) {
    if (!scripts.has(file)) throw new Error(`Missing HTML script in Vite manifest: ${file}`);
    roots.add(scripts.get(file));
  }
}
if (!initial.has(manifest["index.html"].file)) throw new Error("HTML entry does not match Vite manifest");

function dependencies(files, includeDynamic) {
  const pending = new Set(roots);
  const done = new Set();
  const visiting = new Set();
  function visit(key) {
    if (done.has(key)) return;
    const chunk = manifest[key];
    if (!chunk || scripts.get(chunk.file) !== key) throw new Error(`Unknown script in Vite manifest: ${key}`);
    if (visiting.has(key)) throw new Error(`Circular static imports in Vite build: ${key}`);
    visiting.add(key);
    files.add(chunk.file);
    for (const css of chunk.css ?? []) {
      if (!css.endsWith(".css")) throw new Error(`Invalid stylesheet in Vite manifest: ${css}`);
      files.add(css);
    }
    for (const child of chunk.imports ?? []) visit(child);
    for (const child of chunk.dynamicImports ?? []) {
      if (includeDynamic(child, key)) pending.add(child);
    }
    visiting.delete(key);
    done.add(key);
  }
  for (const key of pending) visit(key);
  for (const file of files) if (!sizes.has(file)) throw new Error(`Missing build asset: ${file}`);
  return files;
}
dependencies(initial, () => false);
// A home panel may itself request more modules. Follow those edges even when another route also uses them.
const home = dependencies(new Set(initial), (child, parent) =>
  !initial.has(manifest[parent].file) || !onDemand.has(manifest[child]?.src ?? manifest[child]?.name));
const all = dependencies(new Set(initial), () => true);
for (const name of ["home-panels", "mod-mechanics"]) {
  const chunks = Object.values(manifest).filter(item => item.name === name);
  if (!chunks.length || chunks.some(chunk => !home.has(chunk.file))) throw new Error(`Missing automatic home module: ${name}`);
}
for (const { file } of assets) {
  if (!all.has(file)) throw new Error(`Unclassified release asset: ${file}`);
}
const sum = files => [...files].reduce((total, file) => total + sizes.get(file), 0);
const initialGzipBytes = sum(initial);
const homeGzipBytes = sum(home);
if (homeGzipBytes > budgets.home) throw new Error(`Home exceeds 500 kB gzip budget (${homeGzipBytes} B)`);
if (totalGzip > budgets.site) throw new Error(`Frontend exceeds 800 kB total gzip budget (${totalGzip} B)`);

console.log(JSON.stringify({
  status: "passed",
  directDependencies,
  bundle: {
    initialGzipBytes, homeGzipBytes, onDemandGzipBytes: totalGzip - homeGzipBytes, totalGzipBytes: totalGzip,
    initialFiles: [...initial], homeFiles: [...home], assets,
  },
  staticPublishBoundary: { scannedFiles: scannedPublishFiles, violations: 0, sourceMaps: 0 },
  generatedLicenseFile: "third-party-licenses.json",
}, null, 2));
