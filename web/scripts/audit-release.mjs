import { gzipSync } from "node:zlib";
import { readFile, readdir, stat } from "node:fs/promises";
import { join, relative } from "node:path";

const root = new URL("..", import.meta.url).pathname.replace(/^\/(.:\/)/, "$1");
const packageJson = JSON.parse(await readFile(join(root, "package.json"), "utf8"));
const lock = JSON.parse(await readFile(join(root, "package-lock.json"), "utf8"));
const allowedLicenses = new Set(["MIT", "Apache-2.0", "ISC", "BSD-2-Clause", "BSD-3-Clause"]);
const publishTextSuffixes = new Set([".css", ".html", ".js", ".json", ".map"]);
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

const dist = join(root, "dist");
const assets = [];
let totalGzip = 0;
let scannedPublishFiles = 0;
const distFiles = await filesUnder(dist);
for (const path of distFiles) {
  const suffix = path.slice(path.lastIndexOf("."));
  if (suffix === ".map") throw new Error(`${relative(dist, path)}: source maps are not publishable`);
  if (publishTextSuffixes.has(suffix)) {
    const text = await readFile(path, "utf8");
    scannedPublishFiles += 1;
    for (const { name, pattern } of forbiddenPublishPatterns) {
      if (pattern.test(text)) throw new Error(`${relative(dist, path)}: ${name} crossed the static publish boundary`);
    }
  }
  if (!/\.(?:css|html|js)$/.test(path)) continue;
  const contents = await readFile(path);
  const gzipBytes = gzipSync(contents).byteLength;
  const bytes = (await stat(path)).size;
  if (path.endsWith(".js") && gzipBytes > 250_000) {
    throw new Error(`${relative(dist, path)} exceeds 250 kB gzip JavaScript budget`);
  }
  totalGzip += gzipBytes;
  assets.push({ file: relative(dist, path).replaceAll("\\", "/"), bytes, gzipBytes });
}
if (totalGzip > 500_000) throw new Error("frontend shell exceeds 500 kB total gzip budget");

const licensePath = join(dist, "third-party-licenses.json");
JSON.parse(await readFile(licensePath, "utf8"));
if (!distFiles.includes(join(dist, "index.html"))) throw new Error("dist/index.html is missing");

console.log(JSON.stringify({
  status: "passed",
  directDependencies,
  bundle: { totalGzipBytes: totalGzip, assets },
  staticPublishBoundary: { scannedFiles: scannedPublishFiles, violations: 0, sourceMaps: 0 },
  generatedLicenseFile: "third-party-licenses.json",
}, null, 2));
