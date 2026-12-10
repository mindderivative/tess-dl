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
let noSchema = false; // the active view has no schema file
let told = false; // the "no schema" message is shown once per session
let toldStale = false; // so is the "schema out of date" message
const SCHEMA_COMMAND = "tesserae schema --project";

/** Shows the server's state in the status bar and keeps it for the status command. */
function setState(kind, why = "") {
  state = { kind, why };
  renderBar();
}

function renderBar() {
  const { kind, why } = state;
  const icons = { starting: "$(sync~spin)", on: "$(check)", off: "$(circle-slash)", error: "$(error)" };
  const warn = kind === "on" && noSchema;
  bar.text = warn ? "$(warning) TDL: no schema" : `${icons[kind]} TDL`;
  bar.tooltip =
    `TDL language server: ${kind}${why ? ` (${why})` : ""}.` +
    (warn ? ` No schema for this view: run \`${SCHEMA_COMMAND}\` in the project folder.` : "") +
    " Click for details.";
  bar.show();
}

/** When a view `*_View.tdl` is active and no schema applies, says so (status bar always; a message
 *  once per session, with the command to copy and a button that runs it on click). */
async function checkSchema(editor) {
  const doc = editor && editor.document;
  const isView = doc && doc.languageId === "tdl" && doc.uri.scheme === "file" && doc.uri.fsPath.endsWith("_View.tdl");
  let missing = false;
  let stale = [];
  if (isView && state.kind === "on") {
    const report = await statusReport(editor);
    missing = !!report && !report.schema;
    stale = (report && report.stale) || [];
  }
  noSchema = missing;
  renderBar();
  if (stale.length && !toldStale) {
    toldStale = true;
    const reason = stale.includes("views")
      ? "a view of the project is newer than it, so a new view or param is not offered yet"
      : "tesserae-ui was installed after it was written";
    const pick = await vscode.window.showInformationMessage(
      `The Tesserae project schema is out of date: ${reason}. Run \`${SCHEMA_COMMAND}\` again?`,
      "Generate schema",
      "Not now",
    );
    if (pick === "Generate schema") await generateSchema();
    return;
  }
  if (!missing || told) return;
  told = true;
  const choice = await vscode.window.showInformationMessage(
    `No Tesserae schema for this project, so views get no completion: run \`${SCHEMA_COMMAND}\` in the project folder (again after upgrading tesserae-ui).`,
    "Generate schema",
    "Copy command",
  );
  if (choice === "Copy command") await vscode.env.clipboard.writeText(SCHEMA_COMMAND);
  else if (choice === "Generate schema") await generateSchema();
}

/** Runs `tesserae schema --project` with the configured interpreter in the first workspace folder.
 *  Only ever on the user's click (the button or the command). */
function generateSchema() {
  const folder = (vscode.workspace.workspaceFolders || [])[0];
  if (!folder) {
    vscode.window.showWarningMessage("TDL: open the project folder first.");
    return Promise.resolve();
  }
  const interpreter = pythonPath();
  return new Promise((resolve) => {
    cp.execFile(interpreter, ["-m", "tess_ui", "schema", "--project"], { cwd: folder.uri.fsPath, timeout: 60000 }, async (error, out, err) => {
      output.appendLine(`${interpreter} -m tess_ui schema --project (in ${folder.uri.fsPath})`);
      if (out) output.appendLine(String(out).trim());
      if (error) {
        const why = String(err || error.message).trim();
        output.appendLine(why);
        vscode.window.showWarningMessage(
          `TDL: \`${SCHEMA_COMMAND}\` failed in ${interpreter} (is tesserae-ui installed there?). See the output channel TDL Language Server.`,
        );
      } else {
        vscode.window.showInformationMessage("TDL: the project schema was written to .tesserae/tess-ui-widget-schema.json.");
        await checkSchema(vscode.window.activeTextEditor);
      }
      resolve();
    });
  });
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
    await checkSchema(vscode.window.activeTextEditor);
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
    vscode.commands.registerCommand("tdl.generateSchema", generateSchema),
    vscode.window.onDidChangeActiveTextEditor(checkSchema),
    vscode.workspace.onDidSaveTextDocument((doc) => {
      if (doc.languageId === "tdl") checkSchema(vscode.window.activeTextEditor);
    }),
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
