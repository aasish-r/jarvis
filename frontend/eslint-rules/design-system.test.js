import { RuleTester } from "eslint";
import plugin from "./design-system.js";

const ruleTester = new RuleTester({
  languageOptions: {
    ecmaVersion: "latest",
    sourceType: "module",
    parserOptions: { ecmaFeatures: { jsx: true } },
  },
});

ruleTester.run(
  "no-off-system-utilities",
  plugin.rules["no-off-system-utilities"],
  {
    valid: [
      {
        code: `<div className="bg-bg-card text-text-muted border-border-default rounded-lg shadow-floating text-micro" />`,
      },
      { code: `<div className="bg-accent-gold-pale text-accent-gold" />` },
      { code: `<div className="rounded-pill tracking-label text-hero" />` },
      { code: `<div className={cn("px-3", active && "bg-bg-chip")} />` },
      { code: `const s = cn("text-label", flag && "text-text-primary");` },
      // Raw colors outside className/cn() context are allowed (they may be data).
      { code: `const hex = "#fffdf9";` },
      { code: `const label = "Go to my-red-500-page";` },
    ],
    invalid: [
      {
        code: `<div className="bg-gray-100" />`,
        errors: [{ messageId: "offPalette" }],
      },
      {
        code: `<div className="hover:text-blue-700 md:bg-red-50" />`,
        errors: [{ messageId: "offPalette" }, { messageId: "offPalette" }],
      },
      {
        code: `<div className="bg-[#fffdf9]" />`,
        errors: [{ messageId: "rawColor" }],
      },
      {
        code: `<div className="text-[11px]" />`,
        errors: [{ messageId: "arbitraryType" }],
      },
      {
        code: `<div className="tracking-[0.1em]" />`,
        errors: [{ messageId: "arbitraryType" }],
      },
      {
        code: `<div className="rounded-2xl" />`,
        errors: [{ messageId: "offRadius" }],
      },
      {
        code: `<div className="shadow-lg" />`,
        errors: [{ messageId: "offShadow" }],
      },
      {
        code: `const s = cn("bg-gray-50");`,
        errors: [{ messageId: "offPalette" }],
      },
      // Class constants later spread into className are caught via literal scan.
      {
        code: `const iconClass = isSuccess ? "text-green-600" : "text-red-700";`,
        errors: [{ messageId: "offPalette" }, { messageId: "offPalette" }],
      },
    ],
  },
);

ruleTester.run("no-raw-interactive", plugin.rules["no-raw-interactive"], {
  valid: [
    // Capitalized components are not intrinsic elements.
    { code: `<Button variant="primary">Save</Button>` },
    { code: `<IconButton label="Close" />` },
    // A locally-bound `confirm` (e.g. a mutation destructured from a hook) is
    // not the global dialog.
    {
      code: `const { confirm } = useHealthSuggestion(); confirm({ id: "1" });`,
    },
    { code: `toast.alert("not the browser dialog");` },
  ],
  invalid: [
    {
      code: `<button type="button">Save</button>`,
      errors: [{ messageId: "rawElement", data: { element: "button" } }],
    },
    {
      code: `<input value="" onChange={() => {}} />`,
      errors: [{ messageId: "rawElement", data: { element: "input" } }],
    },
    {
      code: `<select><option>a</option></select>`,
      errors: [{ messageId: "rawElement", data: { element: "select" } }],
    },
    {
      code: `<textarea rows={2} />`,
      errors: [{ messageId: "rawElement", data: { element: "textarea" } }],
    },
    {
      code: `<a href="/tasks">Tasks</a>`,
      errors: [{ messageId: "rawElement", data: { element: "a" } }],
    },
    {
      code: `window.confirm("Delete?");`,
      errors: [{ messageId: "nativeDialog", data: { name: "window.confirm" } }],
    },
    {
      code: `window.alert("Hi");`,
      errors: [{ messageId: "nativeDialog", data: { name: "window.alert" } }],
    },
    {
      code: `confirm("Delete?");`,
      errors: [{ messageId: "nativeDialog", data: { name: "confirm" } }],
    },
    {
      code: `alert("Hi");`,
      errors: [{ messageId: "nativeDialog", data: { name: "alert" } }],
    },
  ],
});
