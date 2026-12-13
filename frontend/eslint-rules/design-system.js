/**
 * Local ESLint rules that keep new frontend code on the Jarvis design system.
 *
 * The design tokens live in `src/index.css` (`@theme`) and the primitives in
 * `src/ui`. These rules reject the ways code drifts away from them: Tailwind's
 * default palette, raw colors, arbitrary type sizes, off-system radius/shadow
 * utilities, and — where enabled — raw interactive elements and native dialogs.
 *
 * `no-raw-interactive` flags intrinsic `<button>`, `<input>`, `<select>`,
 * `<textarea>` and `<a>` elements plus `window.alert`/`window.confirm` so
 *  * surfaces build from the src/ui primitives. It runs app-wide (outside
 * `src/ui` and tests). Files listed in `raw-interactive-baseline.json` still
 * use raw elements and get `warn`; every other file gets `error`. Regenerate
 * the baseline with `npm run lint:baseline` as files migrate.
 *
 * See docs/design-system.md and src/ui/README.md.
 */

const VARIANT = "(?:[a-z0-9-]+:)*";
const PALETTE =
  "gray|slate|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose";
const COLOR_PREFIX =
  "bg|text|border|ring|fill|stroke|from|to|via|divide|outline|decoration|accent|caret";

const CHECKS = [
  {
    messageId: "offPalette",
    test: (token) =>
      new RegExp(
        `^${VARIANT}(?:${COLOR_PREFIX})-(?:${PALETTE})-\\d+(?:\\/\\d+)?$`,
      ).test(token),
  },
  {
    messageId: "rawColor",
    test: (token) =>
      /#[0-9a-fA-F]{3,8}/.test(token) || /-\[rgba?\(/.test(token),
  },
  {
    messageId: "arbitraryType",
    test: (token) =>
      new RegExp(`^${VARIANT}text-\\[[0-9.]+(?:px|rem|em)\\]$`).test(token) ||
      new RegExp(`^${VARIANT}(?:tracking|leading)-\\[[^\\]]+\\]$`).test(token),
  },
  {
    messageId: "offRadius",
    test: (token) =>
      new RegExp(`^${VARIANT}rounded(?:-[trblxy])?-(?:xl|2xl|3xl)$`).test(
        token,
      ) || new RegExp(`^${VARIANT}rounded-\\[[^\\]]+\\]$`).test(token),
  },
  {
    messageId: "offShadow",
    test: (token) =>
      new RegExp(`^${VARIANT}shadow-(?:md|lg|xl|2xl)$`).test(token) ||
      new RegExp(`^${VARIANT}shadow-\\[[^\\]]+\\]$`).test(token),
  },
];

function collectStrings(node, out) {
  if (!node || typeof node !== "object") return;
  if (Array.isArray(node)) {
    for (const child of node) collectStrings(child, out);
    return;
  }
  if (node.type === "Literal" && typeof node.value === "string") {
    out.push({ value: node.value, node });
    return;
  }
  if (node.type === "TemplateElement") {
    out.push({ value: node.value.raw, node });
    return;
  }
  for (const key of Object.keys(node)) {
    if (key === "parent" || key === "loc" || key === "range") continue;
    const child = node[key];
    if (child && typeof child === "object") collectStrings(child, out);
  }
}

const CALL_NAMES = new Set(["cn", "clsx", "classNames"]);

// Intrinsic interactive elements must come from src/ui (Button, IconButton,
// Input, Textarea, Select, ...).
const RAW_ELEMENTS = new Set(["button", "input", "select", "textarea", "a"]);

// Native browser dialogs must route through src/ui (useConfirm / useToast).
const NATIVE_DIALOGS = new Set(["alert", "confirm"]);

// Raw colors are only rejected in className/cn() context (hex may legitimately
// appear in other strings). The remaining categories are unambiguous enough to
// reject in any string literal, which catches class constants that are later
// spread into className (e.g. `const iconClass = "text-green-600"`).
const LITERAL_SAFE_MESSAGE_IDS = new Set([
  "offPalette",
  "arbitraryType",
  "offRadius",
  "offShadow",
]);

const rule = {
  meta: {
    type: "problem",
    docs: {
      description:
        "Disallow utilities that bypass the Jarvis design system (default palette, raw colors, arbitrary type, off-system radius/shadow).",
    },
    schema: [],
    messages: {
      offPalette:
        "'{{token}}' uses Tailwind's default palette. Use a design token (bg-*, text-*, border-*, accent-*) or an src/ui primitive.",
      rawColor:
        "'{{token}}' hardcodes a color. Use a design token or an src/ui primitive; reserve inline style for data-driven colors.",
      arbitraryType:
        "'{{token}}' uses an arbitrary type size. Use text-micro/tiny/label/body-sm/prose/hero/display or a Text/Heading variant.",
      offRadius:
        "'{{token}}' is an off-system radius. Use rounded-sm/md/lg/pill or a Card/Button/Input/Modal primitive.",
      offShadow:
        "'{{token}}' is an off-system shadow. Use shadow-sm/shadow-floating or a Card/Modal primitive.",
    },
  },
  create(context) {
    const seen = new Set();

    function report(value, node, allowedMessageIds) {
      for (const token of value.split(/\s+/).filter(Boolean)) {
        for (const check of CHECKS) {
          if (allowedMessageIds && !allowedMessageIds.has(check.messageId)) {
            continue;
          }
          if (!check.test(token)) continue;
          const range = node.range ?? [];
          const key = `${range[0] ?? "?"}:${range[1] ?? "?"}:${token}`;
          if (seen.has(key)) continue;
          seen.add(key);
          context.report({
            node,
            messageId: check.messageId,
            data: { token },
          });
        }
      }
    }

    function scan(node) {
      const found = [];
      collectStrings(node, found);
      for (const { value, node: literal } of found) report(value, literal);
    }

    return {
      Literal(node) {
        if (typeof node.value === "string") {
          report(node.value, node, LITERAL_SAFE_MESSAGE_IDS);
        }
      },
      TemplateElement(node) {
        report(node.value.raw, node, LITERAL_SAFE_MESSAGE_IDS);
      },
      JSXAttribute(node) {
        if (
          node.name.type !== "JSXIdentifier" ||
          node.name.name !== "className"
        ) {
          return;
        }
        scan(node.value);
      },
      CallExpression(node) {
        const callee = node.callee;
        const name =
          callee.type === "Identifier"
            ? callee.name
            : callee.type === "MemberExpression" &&
                callee.property.type === "Identifier"
              ? callee.property.name
              : null;
        if (!name || !CALL_NAMES.has(name)) return;
        for (const arg of node.arguments) scan(arg);
      },
    };
  },
};

// True when `name` is an unresolved/global reference rather than a local
// binding (e.g. a `confirm` mutation destructured from a hook must not be
// mistaken for window.confirm).
function isGlobalReference(context, node, name) {
  let scope = context.sourceCode.getScope(node);
  while (scope) {
    const variable = scope.set.get(name);
    if (variable) return variable.defs.length === 0;
    scope = scope.upper;
  }
  return true;
}

function nativeDialogName(context, node) {
  const callee = node.callee;
  if (
    callee.type === "MemberExpression" &&
    !callee.computed &&
    callee.object.type === "Identifier" &&
    callee.object.name === "window" &&
    callee.property.type === "Identifier" &&
    NATIVE_DIALOGS.has(callee.property.name)
  ) {
    return `window.${callee.property.name}`;
  }
  if (
    callee.type === "Identifier" &&
    NATIVE_DIALOGS.has(callee.name) &&
    isGlobalReference(context, node, callee.name)
  ) {
    return callee.name;
  }
  return null;
}

const interactiveRule = {
  meta: {
    type: "problem",
    docs: {
      description:
        "Disallow raw interactive elements and native dialogs outside the src/ui primitives.",
    },
    schema: [],
    messages: {
      rawElement:
        "'<{{element}}>' is a raw interactive element. Build it from an src/ui primitive (Button, IconButton, Input, Textarea, Select) so styling and focus stay on-system.",
      nativeDialog:
        "'{{name}}()' opens a native browser dialog. Route it through the src/ui primitives (useConfirm / useToast).",
    },
  },
  create(context) {
    return {
      JSXOpeningElement(node) {
        if (node.name.type !== "JSXIdentifier") return;
        if (!RAW_ELEMENTS.has(node.name.name)) return;
        context.report({
          node,
          messageId: "rawElement",
          data: { element: node.name.name },
        });
      },
      CallExpression(node) {
        const name = nativeDialogName(context, node);
        if (name) {
          context.report({ node, messageId: "nativeDialog", data: { name } });
        }
      },
    };
  },
};

export default {
  rules: {
    "no-off-system-utilities": rule,
    "no-raw-interactive": interactiveRule,
  },
};
