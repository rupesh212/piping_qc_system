import js from "@eslint/js";
import globals from "globals";
import reactHooks from "eslint-plugin-react-hooks";

// Minimal ESLint 10-compatible replacement for eslint-plugin-react's jsx-uses-vars rule.
// eslint-plugin-react 7.x only declares peer support through ESLint 9.
const jsxUsesVarsRule = {
  create(context) {
    return {
      JSXOpeningElement(node) {
        let nameNode = node.name;
        while (nameNode?.type === "JSXMemberExpression") {
          nameNode = nameNode.object;
        }
        if (nameNode?.type === "JSXIdentifier" && !/^[a-z]/.test(nameNode.name)) {
          context.sourceCode.markVariableAsUsed(nameNode.name, node);
        }
      },
    };
  },
};

export default [
  { ignores: ["dist/**", "node_modules/**"] },
  js.configs.recommended,
  {
    files: ["src/**/*.{js,jsx}"],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: "module",
      parserOptions: {
        ecmaFeatures: { jsx: true },
      },
      globals: {
        ...globals.browser,
        ...globals.es2022,
      },
    },
    plugins: {
      "local-react": {
        rules: { "jsx-uses-vars": jsxUsesVarsRule },
      },
      "react-hooks": reactHooks,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "local-react/jsx-uses-vars": "error",
      "no-unused-vars": ["warn", { argsIgnorePattern: "^_", varsIgnorePattern: "^React$" }],
    },
  },
  {
    files: ["src/test/**/*.{js,jsx}"],
    languageOptions: {
      globals: {
        ...globals.browser,
        ...globals.node,
      },
    },
  },
];
