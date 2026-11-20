// The loop skills' frontmatter must parse as YAML. An unquoted scalar containing ": " is a
// YAML error, and " #" starts a comment that silently truncates the description.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const SKILLS = ["shape", "plan", "build", "verify", "ship"];

for (const name of SKILLS) {
  test(`${name} SKILL.md frontmatter is safe YAML`, () => {
    const text = readFileSync(join(root, ".claude", "skills", name, "SKILL.md"), "utf8").replaceAll("\r\n", "\n");
    const m = text.match(/^---\n([\s\S]*?)\n---\n/);
    assert.ok(m, "missing --- frontmatter block");
    const keys = {};
    for (const line of m[1].split("\n")) {
      const kv = line.match(/^([a-z-]+):\s?(.*)$/);
      assert.ok(kv, `not a simple key: value line: ${line}`);
      const [, key, value] = kv;
      keys[key] = value;
      const quoted = /^'([^']|'')*'$/.test(value) || /^"([^"\\]|\\.)*"$/.test(value);
      if (!quoted) {
        assert.ok(!value.includes(": "), `${key}: unquoted value contains ": " (quote it)`);
        assert.ok(!value.includes(" #"), `${key}: unquoted value contains " #", read as a comment (quote it)`);
      }
    }
    assert.equal(keys.name, name);
    assert.ok(keys.description && keys.description.length > 20, "description is missing or too short");
  });
}
