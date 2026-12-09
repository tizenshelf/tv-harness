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
    languageOptions: { sourceType: "script", globals: { ...globals.browser } }
  },
  {
    // ES5 in the page and on the TV's Node 4: no optional catch binding, so an unused one is _x.
    files: ["src/page/**/*.js", "src/service-runner.cjs"],
    rules: { "no-unused-vars": ["error", { caughtErrorsIgnorePattern: "^_" }] }
  },
  {
    // The test app's page, and its Web Service as the TV runs it.
    files: ["test/fixtures/app/*.js"],
    languageOptions: { sourceType: "script", globals: { ...globals.browser } }
  },
  {
    files: ["test/fixtures/app/service/*.js"],
    languageOptions: { sourceType: "commonjs" }
  },
  {
    // page.evaluate callbacks run in the TV page.
    files: ["test/page.test.mjs"],
    languageOptions: { globals: { ...globals.browser, tizen: "readonly", webapis: "readonly" } }
  },
  eslintConfigPrettier
];
