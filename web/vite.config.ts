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
