// The TDL extension: highlighting needs nothing from here; this starts the language server
// (tess_dl.lsp, from the `tesserae-dl[lsp]` Python package) for diagnostics, outline, folding and
// formatting. If the Python side is missing the extension says so once and highlighting still works.
"use strict";
const cp = require("child_process");
const vscode = require("vscode");
const { LanguageClient } = require("vscode-languageclient/node");

let client;
let output;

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
  if (!vscode.workspace.getConfiguration("tdl").get("languageServer.enable", true)) return;
  const python = pythonPath();
  if (!(await serverInstalled(python))) {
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
  } catch (error) {
    output.appendLine(`The language server did not start: ${error}`);
    client = undefined;
  }
}

async function stop() {
  if (client) {
    const old = client;
    client = undefined;
    await old.stop();
  }
}

async function activate(context) {
  output = vscode.window.createOutputChannel("TDL");
  context.subscriptions.push(
    output,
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
