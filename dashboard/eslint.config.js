import { readdirSync } from "node:fs";

import js from "@eslint/js";
import { createTypeScriptImportResolver } from "eslint-import-resolver-typescript";
import importX from "eslint-plugin-import-x";
import reactHooks from "eslint-plugin-react-hooks";
import { defineConfig, globalIgnores } from "eslint/config";
import globals from "globals";
import tseslint from "typescript-eslint";

const WIRE = "./src/wire";
const RACER = "./src/racer";
const UI = "./src/ui";
const FEATURES = "./src/features";
const APP = "./src/app";

const features = readdirSync(FEATURES, { withFileTypes: true })
  .filter((entry) => entry.isDirectory())
  .map((entry) => entry.name);

const boundaries = [
  {
    target: WIRE,
    from: [RACER, UI, FEATURES, APP],
    message: "wire/ mirrors the Python wire package and depends on nothing.",
  },
  {
    target: RACER,
    from: [UI, FEATURES, APP],
    message: "racer/ is the networking layer and depends only on wire/.",
  },
  {
    target: UI,
    from: [FEATURES, APP],
    message: "ui/ is shared; move what it needs out of features/ and app/.",
  },
  ...features.map((feature) => ({
    target: `${FEATURES}/${feature}`,
    from: [FEATURES, APP],
    except: [`./${feature}`],
    message: "Features never import each other or app/; share through ui/ or racer/.",
  })),
];

const NETWORK_MESSAGE = "Only racer/ talks to the network.";

export default defineConfig([
  globalIgnores(["dist", "src/astryx-themes.ts"]),
  js.configs.recommended,
  {
    files: ["*.js"],
    languageOptions: { globals: globals.node },
  },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [
      tseslint.configs.strictTypeChecked,
      tseslint.configs.stylisticTypeChecked,
      reactHooks.configs.flat.recommended,
    ],
    languageOptions: {
      globals: globals.browser,
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    plugins: { "import-x": importX },
    settings: {
      "import-x/resolver-next": [createTypeScriptImportResolver()],
    },
    rules: {
      "@typescript-eslint/no-confusing-void-expression": ["error", { ignoreArrowShorthand: true }],
      "import-x/no-restricted-paths": ["error", { zones: boundaries }],
    },
  },
  {
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/racer/**"],
    rules: {
      "no-restricted-globals": ["error", { name: "WebSocket", message: NETWORK_MESSAGE }],
      "no-restricted-properties": [
        "error",
        { object: "window", property: "WebSocket", message: NETWORK_MESSAGE },
        { object: "globalThis", property: "WebSocket", message: NETWORK_MESSAGE },
      ],
    },
  },
]);
