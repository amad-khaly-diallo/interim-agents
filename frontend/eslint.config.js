import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import { defineConfig, globalIgnores } from "eslint/config";
import tseslint from "typescript-eslint";

export default defineConfig([
  globalIgnores(["dist", "coverage", "src/api/schema.d.ts"]),
  {
    files: ["**/*.{ts,tsx}"],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommendedTypeChecked,
      reactHooks.configs.flat.recommended,
    ],
    languageOptions: {
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    rules: {
      "@typescript-eslint/no-explicit-any": "error",
      "@typescript-eslint/no-misused-promises": [
        "error",
        { checksVoidReturn: { attributes: false } },
      ],
      "no-restricted-syntax": [
        "error",
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: "Le contenu de l'API n'est pas fiable : texte React uniquement.",
        },
        {
          selector: "MemberExpression[property.name=/^(innerHTML|outerHTML)$/]",
          message: "Le contenu de l'API n'est pas fiable : texte React uniquement.",
        },
      ],
      "no-restricted-globals": [
        "error",
        { name: "fetch", message: "Passer par src/api/." },
        { name: "EventSource", message: "Passer par src/api/event-stream.ts." },
      ],
    },
  },
  // The two sessions must never meet: each client, each session, each side.
  {
    files: ["src/portal/**", "src/api/portal-*"],
    ignores: ["**/*.test.*"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              regex:
                "(/auth/|/client$|/queries$|/use-event-stream$|/event-stream$|/pages/|/kiosk/|/kiosk-)",
              message:
                "Le portail public n'utilise ni la session ni le client du dashboard ou de la borne.",
            },
          ],
        },
      ],
    },
  },
  {
    files: ["src/kiosk/**", "src/api/kiosk-*"],
    ignores: ["**/*.test.*"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              regex:
                "(/auth/|/client$|/queries$|/use-event-stream$|/event-stream$|/pages/|/components/|/portal/|/portal-)",
              message: "La borne n'utilise ni la session ni le client du dashboard ou du portail.",
            },
          ],
        },
      ],
    },
  },
  {
    files: ["src/pages/**", "src/components/**", "src/auth/**", "src/api/**"],
    ignores: ["**/*.test.*", "src/api/portal-*", "src/api/kiosk-*"],
    rules: {
      "@typescript-eslint/no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              regex: "(/portal/|/portal-(client|queries)$|/kiosk/|/kiosk-(client|stream)$)",
              allowTypeImports: true,
              message:
                "Le dashboard n'utilise ni la session ni le client du portail public ou de la borne.",
            },
          ],
        },
      ],
    },
  },
]);
