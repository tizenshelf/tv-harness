import js from "@eslint/js";
import globals from "globals";
import eslintConfigPrettier from "eslint-config-prettier";

export default [
  { ignores: ["node_modules/**"] },
  js.configs.recommended,
  {
    files: ["**/*.{js,mjs,cjs}"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      globals: { ...globals.node }
    }
  },
  {
    // Runs inside the page, before the app.
    files: ["src/page/**/*.js"],
    languageOptions: { sourceType: "script", globals: { ...globals.browser } },
    // ES5 there: no optional catch binding, so an unused one is named _x.
    rules: { "no-unused-vars": ["error", { caughtErrorsIgnorePattern: "^_" }] }
  },
  {
    // page.evaluate callbacks run in the TV page.
    files: ["test/page.test.mjs"],
    languageOptions: { globals: { ...globals.browser, tizen: "readonly", webapis: "readonly" } }
  },
  eslintConfigPrettier
];
