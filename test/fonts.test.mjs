// Checks fonts/ without dependencies: run node --test test/fonts.test.mjs
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";

const file = (path) => readFileSync(new URL("../" + path, import.meta.url));
const rules = [...file("fonts/blasto-fonts.css").toString()
  .matchAll(/@font-face \{ font-family: "([^"]+)"; src: url\("fonts\/([\w-]+)\.woff2\?v=(\w+)"\) format\("woff2"\)/g)];

test("every font file has one rule, an address that names its content and a license", () => {
  assert.deepEqual(rules.map(([, , name]) => name + ".woff2").sort(), readdirSync(new URL("../fonts/", import.meta.url)).filter((name) => name.endsWith(".woff2")).sort());
  for (const [, , name, version] of rules) {
    const font = file(`fonts/${name}.woff2`);
    assert.equal(font.toString("latin1", 0, 4), "wOF2", name);
    assert.equal(version, createHash("sha256").update(font).digest("hex").slice(0, 16), name);
    assert.match(file(`fonts/${name}-LICENSE.txt`).toString(), /SIL Open Font License, Version 1\.1/, name);
  }
});

test("the rules cover the first choice of every font token", () => {
  const css = file("ui/blasto-ui.css").toString();
  const first = [...css.matchAll(/--blasto-font-\w+: ['"]([^'"]+)['"]/g)].map((match) => match[1]);
  assert.deepEqual([...new Set(first)].sort(), rules.map((match) => match[1]).sort());
});
