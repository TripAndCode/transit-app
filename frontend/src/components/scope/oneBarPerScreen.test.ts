// @vitest-environment node
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

// On agency screens every bar portals into the shell's one strip; this reads
// the source because rendering every screen would need each one's data mocked.

const BAR = /<ScopeBar[\s/>]/g;
const COMMENT = /\/\*[\s\S]*?\*\/|^\s*\/\/.*$/gm;
const EXPORTED = /export (?:function|const) ([A-Z]\w*)/g;

function renders(source: string, name: string): boolean {
  return new RegExp(`<${name}[\\s/>]`).test(source);
}

function barViolations(sources: Record<string, string>): string[] {
  const files = Object.entries(sources).map(([file, raw]) => {
    const source = raw.replace(COMMENT, "");
    return {
      file,
      source,
      ownBars: source.match(BAR)?.length ?? 0,
      exports: [...source.matchAll(EXPORTED)].map((m) => m[1]),
    };
  });
  const drawsBar = new Set(files.filter((f) => f.ownBars > 0).map((f) => f.file));
  for (let grew = true; grew; ) {
    grew = false;
    const barScreens = files.filter((f) => drawsBar.has(f.file)).flatMap((f) => f.exports.map((name) => ({ name, from: f.file })));
    for (const f of files) {
      if (drawsBar.has(f.file)) continue;
      if (barScreens.some((s) => s.from !== f.file && renders(f.source, s.name))) {
        drawsBar.add(f.file);
        grew = true;
      }
    }
  }
  const violations: string[] = [];
  for (const f of files) {
    if (f.ownBars > 1) violations.push(`${f.file} draws ${f.ownBars} bars`);
    if (f.ownBars === 0) continue;
    for (const other of files) {
      if (other.file === f.file || !drawsBar.has(other.file)) continue;
      for (const name of other.exports) {
        if (renders(f.source, name)) violations.push(`${f.file} draws a bar and renders <${name}>, which draws one`);
      }
    }
  }
  return violations;
}

describe("barViolations", () => {
  it("finds a screen that draws two bars", () => {
    expect(barViolations({ "a.tsx": "export function A() { return <><ScopeBar /><ScopeBar actions={false} /></>; }" })).toEqual([
      "a.tsx draws 2 bars",
    ]);
  });

  it("finds a host that draws its own bar above a screen that draws one", () => {
    expect(
      barViolations({
        "child.tsx": "export function Child() { return <ScopeBar />; }",
        "host.tsx": "export function Host() { return <><ScopeBar /><Child /></>; }",
      }),
    ).toEqual(["host.tsx draws a bar and renders <Child>, which draws one"]);
  });

  it("follows a screen that draws a bar through a host that draws none", () => {
    expect(
      barViolations({
        "child.tsx": "export function Child() { return <ScopeBar />; }",
        "host.tsx": "export function Host() { return <Child />; }",
        "outer.tsx": "export function Outer() { return <><ScopeBar /><Host /></>; }",
      }),
    ).toEqual(["outer.tsx draws a bar and renders <Host>, which draws one"]);
  });

  it("passes a host that leaves the bar to the screen it renders, and ignores comments", () => {
    expect(
      barViolations({
        "child.tsx": "export function Child() {\n  // <ScopeBar /> sits here\n  return <ScopeBar />;\n}",
        "host.tsx": "export function Host() { return <ChildFrame><Child /></ChildFrame>; }",
      }),
    ).toEqual([]);
  });

  it("passes a host without a bar that renders two bar screens at once (known gap)", () => {
    expect(
      barViolations({
        "a.tsx": "export function A() { return <ScopeBar />; }",
        "b.tsx": "export function B() { return <ScopeBar />; }",
        "host.tsx": "export function Host() { return <><A /><B /></>; }",
      }),
    ).toEqual([]);
  });
});

const src = path.dirname(path.dirname(path.dirname(fileURLToPath(import.meta.url))));

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const full = path.join(dir, e.name);
    return e.isDirectory() ? walk(full) : [full];
  });
}

describe("the routed screens", () => {
  it("draw at most one bar each", () => {
    const sources = Object.fromEntries(
      walk(src)
        .filter((f) => f.endsWith(".tsx") && !/\.test\.tsx$/.test(f))
        .map((f) => [path.relative(src, f), readFileSync(f, "utf8")]),
    );
    expect(Object.values(sources).some((s) => s.includes("<ScopeBar"))).toBe(true);
    expect(barViolations(sources)).toEqual([]);
  });
});
