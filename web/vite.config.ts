import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  const apiOrigin = env.VITE_DEV_API_ORIGIN || "http://127.0.0.1:8000";
  // Local POSTs must reach the same origin/Host check as GETs.
  const loopback = ["127.0.0.1", "[::1]", "localhost"].includes(new URL(apiOrigin).hostname);
  const apiProxy = () => ({ target: apiOrigin, changeOrigin: !loopback });

  return {
    base: "/ui/",
    build: {
      target: "es2022",
      manifest: true,
      rolldownOptions: {
        output: {
          codeSplitting: {
            groups: [
              // Keep the original CSS cascade. Both initial scripts are requested from the HTML.
              { name: "base", tags: ["$initial"], test: /\.css$/ },
              { name: "lookup", tags: ["$initial"], test: /[\\/](?:search[\\/](?:icon-lookup|screenshot-review)|quest-journal(?:-steps|-items)?)\.ts$/ },
              { name: "shell", tags: ["$initial"] },
              // The comparison, equipment and merchant tools share one on-demand stylesheet.
              {
                name: "equipment",
                test: /[\\/](?:boss-resistances|elemental-weapons|compare[\w-]*|entry-detail[\\/](?:market-[\w-]+|merchant-market|wearable|weapon-boss-links|guide-recipes|weapon-effects|workshop-catalyst))\.css$/,
              },
              // The home audit includes both groups, even for mutually exclusive library selections.
              { name: "home-panels", test: /[\\/](?:home[\\/](?:reading-pairs|collection-resume)|topics[\\/]collection-journal|api[\\/]wiki-topics)\.ts$/ },
              { name: "mod-mechanics", test: /[\\/]mod-mechanics(?:-shelf)?\.ts$/ },
              { name: "mod-lists", test: /[\\/]mod-(?:changes|replacement-index|rules)\.ts$/ },
              // Claim common data before the views. Search and comparison must not import a whole article.
              { name: "shared", test: /[\\/](?:api[\\/]enchantable-weapons|elemental-weapons|boss-resistances|entry-detail[\\/](?:enemy-values|weapon-boss-links|weapon-effects-actions|guide-stock-data|directory|skill-targets|vanilla-recipe))\.ts$/ },
              { name: "workshop", test: /[\\/]entry-detail[\\/](?:weapon-effects|shield-ashes|mechanic-physick)\.ts$/ },
              { name: "article-body", test: /[\\/](?:entry-detail[\\/](?:reader|feedback|quest-places|quest-rewards|topic-links|reading-mentions)|topics[\\/]page)\.ts$/ },
              { name: "article", test: /[\\/]entry-detail[\\/]page\.ts$/ },
              { name: "world-data", test: /[\\/]map[\\/]world-(?:tiles|points)\.ts$/ },
              { name: "map", test: /[\\/]map[\\/]page\.ts$/ },
              { name: "tools", test: /[\\/](?:compare-registry|merchant-market|saved-workshops|saved-route-data|crafting-list|dataset-comparison[\\/]page)\.ts$/ },
            ],
          },
        },
      },
      license: { fileName: "third-party-licenses.json" },
      sourcemap: false,
    },
    server: {
      proxy: {
        "/v1": apiProxy(),
        "/datasets": apiProxy(),
        "/media": apiProxy(),
      },
    },
  };
});
