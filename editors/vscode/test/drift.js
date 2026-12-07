// The grammar against tess_dl.tokenize, with the engine VS Code itself uses (vscode-textmate).
//
//   python editors/vscode/tools/dump_tokens.py > tokens.json
//   node test/drift.js tokens.json
//
// Every token tess_dl reads must carry the scope scope-map.json names for its kind, on each of its
// characters, and no character of a valid file may carry an error scope. Prints each mismatch.
"use strict";
const fs = require("fs");
const path = require("path");
const vsctm = require("vscode-textmate");
const oniguruma = require("vscode-oniguruma");

const root = path.join(__dirname, "..");
const grammarPath = path.join(root, "syntaxes", "tdl.tmLanguage.json");
const scopeMap = JSON.parse(fs.readFileSync(path.join(root, "scope-map.json"), "utf8"));

async function main() {
  const wasm = fs.readFileSync(require.resolve("vscode-oniguruma/release/onig.wasm")).buffer;
  await oniguruma.loadWASM(wasm);
  const registry = new vsctm.Registry({
    onigLib: Promise.resolve({
      createOnigScanner: (sources) => new oniguruma.OnigScanner(sources),
      createOnigString: (s) => new oniguruma.OnigString(s),
    }),
    // source.tel (tess-el's fragment) is optional: the grammar must work without it.
    loadGrammar: async (scopeName) => {
      if (scopeName !== "source.tdl") return null;
      return vsctm.parseRawGrammar(fs.readFileSync(grammarPath, "utf8"), grammarPath);
    },
  });
  const grammar = await registry.loadGrammar("source.tdl");
  const files = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
  const problems = [];
  for (const file of files) {
    const lines = file.text.split("\n");
    const scopes = []; // per line, per character, the scope list
    let state = vsctm.INITIAL;
    for (const line of lines) {
      const result = grammar.tokenizeLine(line, state);
      const perChar = new Array(line.length).fill(null);
      for (const t of result.tokens) {
        for (let i = t.startIndex; i < Math.min(t.endIndex, line.length); i++) perChar[i] = t.scopes;
      }
      scopes.push(perChar);
      state = result.ruleStack;
    }
    for (const [kind, ln, start, end, text] of file.tokens) {
      const wanted = scopeMap[kind];
      if (wanted === undefined) continue;
      if (kind === "error") {
        problems.push(`${file.file}:${ln}:${start} tess_dl gives an error token ${JSON.stringify(text)}`);
        continue;
      }
      for (let col = start - 1; col < end - 1; col++) {
        const have = scopes[ln - 1][col] || [];
        if (!have.some((s) => s.startsWith(wanted))) {
          problems.push(
            `${file.file}:${ln}:${start} ${kind} ${JSON.stringify(text)}: wants ${wanted}, got ${have.join(" ")}`,
          );
          break;
        }
      }
    }
    scopes.forEach((line, i) => {
      const col = line.findIndex((s) => s && s.some((x) => x.startsWith("invalid.illegal")));
      if (col >= 0) problems.push(`${file.file}:${i + 1}:${col + 1} the grammar marks this as an error`);
    });
  }
  if (problems.length) {
    console.error(problems.slice(0, 60).join("\n"));
    console.error(`${problems.length} mismatches in ${files.length} files`);
    process.exit(1);
  }
  console.log(`${files.length} files: the grammar and tess_dl.tokenize agree`);
}

main().catch((error) => {
  console.error(error);
  process.exit(2);
});
