"use strict";

const fs = require('fs');
const path = require('path');

/** Backend HTTP adapters. They intentionally know nothing about Resolve SDK. */

function serviceUrl(value) {
  const baseUrl = String(value || 'http://127.0.0.1:8863').replace(/\/$/, '');
  if (!/^https?:\/\/[^\s]+$/i.test(baseUrl)) throw new Error('无效的本地服务地址。');
  return baseUrl;
}

function bearerHeaders(token, defaults = {}) {
  return token ? { ...defaults, Authorization: `Bearer ${token}` } : defaults;
}

async function responseJson(response, fallbackMessage) {
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = payload.detail || `${fallbackMessage}（${response.status}）`;
    const error = new Error(response.status === 401 ? `[QC_AUTH_REQUIRED] ${message}` : message);
    error.status = response.status;
    if (response.status === 401) error.code = 'QC_AUTH_REQUIRED';
    throw error;
  }
  return payload;
}

async function apiRequest(_event, options = {}) {
  const baseUrl = serviceUrl(options.url);
  const endpoint = String(options.path || '');
  if (!endpoint.startsWith('/api/')) throw new Error('无效的本地服务地址。');
  const headers = bearerHeaders(options.token, { Accept: 'application/json' });
  const request = { method: options.method || 'GET', headers };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    request.body = JSON.stringify(options.body);
  }
  return responseJson(await fetch(`${baseUrl}${endpoint}`, request), '服务请求失败');
}

async function uploadVoiceProfile(_event, options = {}) {
  const fileName = String(options.fileName || 'reference.wav');
  const bytes = options.bytes;
  if (!Array.isArray(bytes) || !bytes.length) throw new Error('请选择参考音频。');
  const form = new FormData();
  form.set('project_id', String(options.projectId || ''));
  form.set('character_name', String(options.characterName || ''));
  form.set('reference_audio', new Blob([Buffer.from(bytes)]), fileName);
  const response = await fetch(`${serviceUrl(options.url)}/api/voice-clone/profiles`, {
    method: 'POST',
    headers: bearerHeaders(options.token),
    body: form,
  });
  return responseJson(response, '创建音色档案失败');
}

async function uploadScriptFile(_event, options = {}) {
  const fileName = String(options.fileName || '剧本.txt');
  const bytes = options.bytes;
  if (!Array.isArray(bytes) || !bytes.length) throw new Error('请选择要上传的剧本文件。');
  const displayMode = options.displayMode === 'landscape' ? 'landscape' : 'portrait';
  const form = new FormData();
  form.set('display_mode', displayMode);
  form.set('file', new Blob([Buffer.from(bytes)]), fileName);
  const response = await fetch(`${serviceUrl(options.url)}/api/split-script`, {
    method: 'POST',
    headers: bearerHeaders(options.token),
    body: form,
  });
  return responseJson(response, '上传剧本失败');
}

function createDownloadHandlers(getTempPath) {
  async function downloadToTemp(options, { endpoint, directory, filename, missingMessage, fallbackMessage }) {
    const jobId = String(options.jobId || '');
    if (!jobId) throw new Error(missingMessage);
    // jobId 会拼入下载文件路径：白名单校验，防止恶意服务返回含路径分隔符的
    // jobId 把下载内容写出临时目录（路径穿越写文件）
    if (!/^[A-Za-z0-9_-]+$/.test(jobId)) throw new Error('任务号格式不正确。');
    const response = await fetch(`${serviceUrl(options.url)}${endpoint(encodeURIComponent(jobId))}`, {
      headers: bearerHeaders(options.token),
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.detail || fallbackMessage);
    }
    const outputDir = String(options.outputDirectory || path.join(getTempPath(), directory));
    fs.mkdirSync(outputDir, { recursive: true });
    const filePath = path.join(outputDir, filename(jobId));
    fs.writeFileSync(filePath, Buffer.from(await response.arrayBuffer()));
    return filePath;
  }

  return {
    downloadSrt: (_event, options = {}) => downloadToTemp(options, {
      endpoint: (jobId) => `/api/qc/jobs/${jobId}/srt`,
      directory: 'duanju-qc-asr',
      filename: (jobId) => `asr-${jobId}.srt`,
      missingMessage: '缺少字幕任务号。',
      fallbackMessage: '下载 SRT 失败。',
    }),
    downloadVoiceAudio: (_event, options = {}) => downloadToTemp(options, {
      endpoint: (jobId) => `/api/voice-clone/jobs/${jobId}/audio`,
      directory: 'duanju-qc-voices',
      filename: (jobId) => `voice-${jobId}.wav`,
      missingMessage: '缺少配音任务号。',
      fallbackMessage: '下载 WAV 失败。',
    }),
    downloadSeparatedStem: (_event, options = {}) => {
      const stem = String(options.stem || '');
      if (!['vocals', 'no_vocals', 'drums', 'bass', 'other'].includes(stem)) throw new Error('无效的分离音轨类型。');
      return downloadToTemp(options, {
        endpoint: (jobId) => `/api/separate-vocals/download/${jobId}/${stem}`,
        directory: 'duanju-qc-separation', filename: (jobId) => `${stem}-${jobId}.wav`,
        missingMessage: '缺少人声分离任务号。', fallbackMessage: '下载分离音频失败。',
      });
    },
  };
}

module.exports = { apiRequest, bearerHeaders, createDownloadHandlers, responseJson, serviceUrl, uploadScriptFile, uploadVoiceProfile };
