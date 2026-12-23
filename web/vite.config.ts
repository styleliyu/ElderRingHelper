import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  const apiOrigin = env.VITE_DEV_API_ORIGIN || "http://127.0.0.1:8000";

  return {
    base: "/ui/",
    build: {
      target: "es2022",
      license: { fileName: "third-party-licenses.json" },
      sourcemap: false,
    },
    server: {
      proxy: {
        "/v1": apiOrigin,
        "/datasets": apiOrigin,
        "/media": apiOrigin,
      },
    },
  };
});
