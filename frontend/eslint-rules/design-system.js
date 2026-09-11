/**
 * Local ESLint rules that keep new frontend code on the Jarvis design system.
 *
 * The design tokens live in `src/index.css` (`@theme`) and the primitives in
 * `src/ui`. This rule rejects the ways code drifts away from them: Tailwind's
 * default palette, raw colors, arbitrary type sizes, and off-system
 * radius/shadow utilities.
 *
 * See docs/product/specs/2026-09-11-design-system-migration-design.md.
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
      new RegExp(
        `^${VARIANT}rounded(?:-[trblxy])?-(?:xl|2xl|3xl)$`,
      ).test(token) || new RegExp(`^${VARIANT}rounded-\\[[^\\]]+\\]$`).test(token),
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

export default {
  rules: {
    "no-off-system-utilities": rule,
  },
};
