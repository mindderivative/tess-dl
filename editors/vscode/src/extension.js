// The TDL extension: highlighting needs nothing from here; this starts the language server
// (tess_dl.lsp, from the `tesserae-dl[lsp]` Python package) for diagnostics, outline, folding and
// formatting. If the Python side is missing the extension says so once and highlighting still works.
"use strict";
const cp = require("child_process");
const vscode = require("vscode");
const { LanguageClient } = require("vscode-languageclient/node");

let client;
let output;
let bar;
let state = { kind: "starting", why: "" }; // kind: starting, on, off, error
let python = "";

/** Shows the server's state in the status bar and keeps it for the status command. */
function setState(kind, why = "") {
  state = { kind, why };
  const text = { starting: "$(sync~spin) TDL", on: "$(check) TDL", off: "$(circle-slash) TDL", error: "$(error) TDL" }[kind];
  bar.text = text;
  bar.tooltip = `TDL language server: ${kind}${why ? ` (${why})` : ""}. Click for details.`;
  bar.show();
}

/** The interpreter to run the server with: the `tdl` setting, else the Python extension's default
 *  (mkpy writes it), else `python3`. `${workspaceFolder}` is replaced. */
function pythonPath() {
  const own = vscode.workspace.getConfiguration("tdl").get("languageServer.pythonPath");
  const other = vscode.workspace.getConfiguration("python").get("defaultInterpreterPath");
  const folder = (vscode.workspace.workspaceFolders || [])[0];
  const chosen = own || other || "python3";
  return folder ? chosen.replace("${workspaceFolder}", folder.uri.fsPath) : chosen;
}

/** Resolves true when `python` can import the language server. */
function serverInstalled(python) {
  return new Promise((resolve) => {
    cp.execFile(python, ["-c", "import tess_dl.lsp.server"], { timeout: 15000 }, (error, _out, err) => {
      if (error) output.appendLine(`${python}: ${String(err || error.message).trim()}`);
      resolve(!error);
    });
  });
}

/** The server's command line: the project folder, and each `tdl.schemas` entry (a glob of the files
 *  and the schema export that completes them; the folder holds `.tesserae/tess-ui-widget-schema.json`
 *  for views without any setting). */
function serverArguments() {
  const args = ["-m", "tess_dl.lsp"];
  const folder = (vscode.workspace.workspaceFolders || [])[0];
  if (folder) args.push("--root", folder.uri.fsPath);
  const schemas = vscode.workspace.getConfiguration("tdl").get("schemas") || {};
  for (const [glob, file] of Object.entries(schemas)) args.push("--schema", `${glob}=${file}`);
  return args;
}

async function start() {
  if (!vscode.workspace.getConfiguration("tdl").get("languageServer.enable", true)) {
    const why = "setting tdl.languageServer.enable is false";
    output.appendLine(`The language server is off: ${why}.`);
    setState("off", why);
    return;
  }
  setState("starting");
  python = pythonPath();
  const report = await statusReport(vscode.window.activeTextEditor);
  output.appendLine(`Starting: ${python} ${serverArguments().join(" ")}`);
  if (report) output.appendLine(describe(report).join("\n"));
  if (!(await serverInstalled(python))) {
    const why = `not installed in ${python}`;
    setState("error", why);
    vscode.window.showWarningMessage(
      `TDL: the language server is not installed in ${python}. Install it with ` +
        `"${python} -m pip install 'tesserae-dl[lsp]'" or set tdl.languageServer.pythonPath. ` +
        "Syntax highlighting still works.",
    );
    return;
  }
  client = new LanguageClient(
    "tdl",
    "TDL Language Server",
    { command: python, args: serverArguments() },
    {
      documentSelector: [
        { scheme: "file", language: "tdl" },
        { scheme: "untitled", language: "tdl" },
      ],
      outputChannel: output,
    },
  );
  try {
    await client.start();
    output.appendLine("The language server started.");
    setState("on");
  } catch (error) {
    output.appendLine(`The language server did not start: ${error}`);
    setState("error", String(error));
    client = undefined;
  }
}

/** Runs `python -m tess_dl.lsp --status` (it works without pygls) for the editor's file; resolves
 *  its JSON, or `null` when the interpreter or the package cannot run it. */
function statusReport(editor) {
  const file = editor && editor.document.languageId === "tdl" && editor.document.uri.scheme === "file"
    ? editor.document.uri.fsPath
    : null;
  const args = [...serverArguments(), "--status"];
  if (file) args.push("--file", file);
  return new Promise((resolve) => {
    cp.execFile(pythonPath(), args, { timeout: 15000 }, (error, out, err) => {
      if (error) {
        output.appendLine(`status: ${String(err || error.message).trim()}`);
        resolve(null);
        return;
      }
      try {
        resolve({ ...JSON.parse(out), file });
      } catch (parseError) {
        output.appendLine(`status: unreadable answer: ${parseError}`);
        resolve(null);
      }
    });
  });
}

/** The lines of the status command: the state, the interpreter, the versions, the schema and why
 *  completion is or is not offered. */
function describe(report) {
  const lines = [`Language server: ${state.kind}${state.why ? ` (${state.why})` : ""}`];
  lines.push(`Interpreter: ${pythonPath()}`);
  const v = report.versions || {};
  for (const name of ["tesserae-dl", "pygls", "tesserae-el"]) lines.push(`${name}: ${v[name] || "not installed"}`);
  lines.push(`File: ${report.file || "(no TDL file is active)"}`);
  if (report.schema) lines.push(`Schema: ${report.schema}`);
  if (report.name) {
    lines.push(`Schema reads: ${report.name} (${report.blocks} blocks, ${report.tokens} theme tokens, ${report.global_names} global names)`);
  }
  if (!v["pygls"]) lines.push('Completion: off, pygls is missing. Install "tesserae-dl[lsp]" in that interpreter.');
  else if (state.kind === "off") lines.push("Completion: off, the language server is disabled by tdl.languageServer.enable.");
  else if (!report.schema || report.why) lines.push(`Completion: nothing is offered, ${report.why || "no schema applies"}. Without a schema the server gives diagnostics, outline, folding and formatting, and no completion (VS Code's word suggestions are not from TDL).`);
  else lines.push("Completion: from the schema above.");
  if (!v["tesserae-el"]) lines.push("Slots <| |>: not checked or completed, tesserae-el is not installed.");
  return lines;
}

async function showStatus() {
  const report = await statusReport(vscode.window.activeTextEditor);
  const lines = report
    ? describe(report)
    : [`Language server: ${state.kind}${state.why ? ` (${state.why})` : ""}`, `Interpreter: ${pythonPath()}`, "tesserae-dl could not report: see the lines above."];
  output.appendLine("--- TDL status ---");
  output.appendLine(lines.join("\n"));
  output.show(true);
}

async function stop() {
  if (client) {
    const old = client;
    client = undefined;
    await old.stop();
  }
}

async function activate(context) {
  output = vscode.window.createOutputChannel("TDL Language Server");
  bar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 0);
  bar.command = "tdl.showStatus";
  context.subscriptions.push(
    output,
    bar,
    vscode.commands.registerCommand("tdl.showStatus", showStatus),
    vscode.commands.registerCommand("tdl.restartLanguageServer", async () => {
      await stop();
      await start();
    }),
    vscode.workspace.onDidChangeConfiguration(async (event) => {
      if (
        event.affectsConfiguration("tdl.languageServer") ||
        event.affectsConfiguration("tdl.schemas") ||
        event.affectsConfiguration("python.defaultInterpreterPath")
      ) {
        await stop();
        await start();
      }
    }),
  );
  await start();
}

module.exports = { activate, deactivate: stop };
