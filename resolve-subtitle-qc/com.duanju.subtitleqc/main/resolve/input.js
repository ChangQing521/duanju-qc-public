"use strict";

function createResolveInput({ path, fs, execFileSync, crypto, helperPath, resolveProcessId }) {
  async function runResolveInput(action, extra = {}) {
    const helper = helperPath || path.join(__dirname, '..', '..', 'helpers', 'resolve_input_helper.py');
    if (!fs.existsSync(helper)) throw new Error('自动化 Helper 未安装；请重新运行 install.ps1。');
    const request = { action, resolvePid: resolveProcessId(), nonce: crypto.randomUUID(), expiresAt: Date.now() / 1000 + 15, ...extra };
    let raw;
    try { raw = execFileSync('python.exe', [helper], { input: JSON.stringify(request), encoding: 'utf8', windowsHide: true, timeout: 45000 }); } catch (error) { throw new Error(`${action} 执行失败：${error.stderr || error.message}`); }
    let result; try { result = JSON.parse(raw); } catch (_) { throw new Error(`${action} 返回无效结果。`); }
    if (!result.ok) throw new Error(result.error || `${action} 被拒绝执行。`);
    return result;
  }

  return { runResolveInput };
}

function resolveProcessId(execFileSync) {
  const output = execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', "(Get-Process -Name Resolve -ErrorAction Stop | Select-Object -First 1 -ExpandProperty Id)"], { encoding: 'utf8', windowsHide: true }).trim();
  const pid = Number(output);
  if (!Number.isInteger(pid) || pid <= 0) throw new Error('未找到正在运行的 Resolve.exe。');
  return pid;
}

module.exports = { createResolveInput, resolveProcessId };
