export default {
  extends: ["@commitlint/config-conventional"],
  // Dependabot bodies carry long URL lines.
  ignores: [(message) => /^Signed-off-by: dependabot\[bot\]/m.test(message)],
  rules: {
    "scope-empty": [2, "never"],
    "subject-case": [2, "always", "lower-case"]
  }
};
