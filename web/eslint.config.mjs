import { defineConfig, globalIgnores } from "eslint/config";
import next from "eslint-config-next/core-web-vitals";
import ts from "eslint-config-next/typescript";
export default defineConfig([
  ...next,
  ...ts,
  globalIgnores([
    ".next/**",
    // The e2e run builds here; without this, lint results depend on whether
    // `npx playwright test` ran first.
    ".next-test/**",
    "test-results/**",
    "playwright-report/**",
    "data/**",
    "public/sw.js",
    "next-env.d.ts",
  ]),
]);
