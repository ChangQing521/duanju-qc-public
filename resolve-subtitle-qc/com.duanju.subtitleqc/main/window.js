"use strict";

function createWindowOperations({ dialog, getMainWindow, fs }) {
  async function saveReport(_event, contents) {
    const result = await dialog.showSaveDialog(getMainWindow(), { title: '导出字幕质检报告', defaultPath: 'subtitle-qc-report.csv', filters: [{ name: 'CSV', extensions: ['csv'] }] });
    if (result.canceled || !result.filePath) return false;
    fs.writeFileSync(result.filePath, '\uFEFF' + contents, 'utf8');
    return result.filePath;
  }
  async function selectOutputDirectory(_event, options = {}) {
    const result = await dialog.showOpenDialog(getMainWindow(), { title: options.title || '选择输出目录', properties: ['openDirectory', 'createDirectory'] });
    return result.canceled ? '' : (result.filePaths[0] || '');
  }
  return { saveReport, selectOutputDirectory };
}

module.exports = { createWindowOperations };
