const vscode = require('vscode');
const path = require('path');
const fs = require('fs');

function installDir() {
  const cfg = vscode.workspace.getConfiguration('sampp').get('installPath');
  if (cfg) return cfg;
  return path.join(process.env.LOCALAPPDATA || '', 'SamPlusPlus');
}

function activate(context) {
  const terminal = () => vscode.window.terminals.find(t => t.name === 'Sam++')
    || vscode.window.createTerminal('Sam++');

  context.subscriptions.push(vscode.commands.registerCommand('sampp.compileRun', async () => {
    const editor = vscode.window.activeTextEditor;
    if (!editor) return;
    await editor.document.save();
    const file = editor.document.fileName;
    const keepExe = vscode.workspace.getConfiguration('sampp').get('keepExe'); // default false
    const exe = file.replace(/\.spp$/i, '.exe'); // only used when keepExe is true
    const dir = installDir();
    const python = path.join(dir, 'python', 'python.exe');
    const compiler = path.join(dir, 'sampp.py');
    const cc = path.join(dir, 'toolchain', 'bin', 'x86_64-w64-mingw32-gcc.exe');
    if (!fs.existsSync(compiler)) {
      vscode.window.showErrorMessage('Sam++ is not installed. Run the Sam++ installer first.');
      return;
    }
    const t = terminal();
    t.show();
    // keepExe=false: --run compiles to a temp folder, runs, deletes the exe.
    // Nothing is ever left beside the .spp source.
    if (keepExe) {
      t.sendText(`$env:SAMPP_CC="${cc}"; & "${python}" "${compiler}" "${file}" -o "${exe}" --target windows; if ($?) { & "${exe}" }`);
    } else {
      t.sendText(`$env:SAMPP_CC="${cc}"; & "${python}" "${compiler}" "${file}" --run --target windows`);
    }
  }));

  context.subscriptions.push(vscode.commands.registerCommand('sampp.checkUpdate', () => {
    const dir = installDir();
    const t = terminal();
    t.show();
    t.sendText(`& "${path.join(dir, 'python', 'python.exe')}" "${path.join(dir, 'sampp.py')}" --update`);
  }));
}

function deactivate() {}
module.exports = { activate, deactivate };
