const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');

const { apiRequest, createDownloadHandlers, uploadScriptFile, uploadVoiceProfile } = require('../com.duanju.subtitleqc/main/backend');
const { createResolveWorkflows } = require('../com.duanju.subtitleqc/main/resolve/workflows');

test('apiRequest preserves method, JSON payload and bearer authentication', async () => {
  const originalFetch = global.fetch;
  let call;
  global.fetch = async (url, options) => {
    call = { url, options };
    return { ok: true, status: 200, json: async () => ({ ok: true }) };
  };
  try {
    const result = await apiRequest(null, { url: 'http://127.0.0.1:8863/', path: '/api/status', method: 'POST', token: 'token-1', body: { value: 1 } });
    assert.deepEqual(result, { ok: true });
    assert.equal(call.url, 'http://127.0.0.1:8863/api/status');
    assert.equal(call.options.headers.Authorization, 'Bearer token-1');
    assert.equal(call.options.headers['Content-Type'], 'application/json');
    assert.equal(call.options.body, '{"value":1}');
  } finally {
    global.fetch = originalFetch;
  }
});

test('apiRequest rejects paths outside the API boundary', async () => {
  await assert.rejects(apiRequest(null, { path: '/not-api' }), /无效的本地服务地址/);
});

test('uploadVoiceProfile returns server errors without exposing implementation details', async () => {
  const originalFetch = global.fetch;
  global.fetch = async () => ({ ok: false, status: 403, json: async () => ({ detail: '没有权限' }) });
  try {
    await assert.rejects(
      uploadVoiceProfile(null, { projectId: 'project-1', characterName: '角色', fileName: 'voice.wav', bytes: [1, 2], token: 'token-1' }),
      /没有权限/,
    );
  } finally {
    global.fetch = originalFetch;
  }
});

test('uploadScriptFile sends the selected file and display mode with authentication', async () => {
  const originalFetch = global.fetch;
  let call;
  global.fetch = async (url, options) => {
    call = { url, options };
    return { ok: true, status: 200, json: async () => ({ project_id: 'script-1' }) };
  };
  try {
    const result = await uploadScriptFile(null, {
      url: 'http://127.0.0.1:8863',
      token: 'token-1',
      fileName: '第01集.txt',
      bytes: [65, 66],
      displayMode: 'landscape',
    });
    assert.deepEqual(result, { project_id: 'script-1' });
    assert.equal(call.url, 'http://127.0.0.1:8863/api/split-script');
    assert.equal(call.options.headers.Authorization, 'Bearer token-1');
    assert.equal(call.options.body.get('display_mode'), 'landscape');
    assert.equal(call.options.body.get('file').name, '第01集.txt');
  } finally {
    global.fetch = originalFetch;
  }
});

test('download handlers keep files in the expected per-feature temporary directory', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-plugin-test-'));
  const originalFetch = global.fetch;
  let url = '';
  global.fetch = async (requestedUrl) => {
    url = requestedUrl;
    return { ok: true, arrayBuffer: async () => Buffer.from('subtitle-data') };
  };
  try {
    const { downloadSrt } = createDownloadHandlers(() => temporaryRoot);
    const filePath = await downloadSrt(null, { jobId: 'job-1', token: 'token-1' });
    assert.equal(url, 'http://127.0.0.1:8863/api/qc/jobs/job-1/srt');
    assert.equal(filePath, path.join(temporaryRoot, 'duanju-qc-asr', 'asr-job-1.srt'));
    assert.equal(fs.readFileSync(filePath, 'utf8'), 'subtitle-data');
  } finally {
    global.fetch = originalFetch;
    fs.rmSync(temporaryRoot, { recursive: true, force: true });
  }
});

test('separation stem download accepts only supported stems and honors an explicit output directory', async () => {
  const temporaryRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'duanju-qc-separation-test-'));
  const outputDirectory = path.join(temporaryRoot, 'chosen');
  const originalFetch = global.fetch;
  global.fetch = async () => ({ ok: true, arrayBuffer: async () => Buffer.from('vocals') });
  try {
    const { downloadSeparatedStem } = createDownloadHandlers(() => temporaryRoot);
    const filePath = await downloadSeparatedStem(null, { jobId: 'job-1', stem: 'vocals', outputDirectory });
    assert.equal(filePath, path.join(outputDirectory, 'vocals-job-1.wav'));
    assert.equal(fs.readFileSync(filePath, 'utf8'), 'vocals');
    assert.throws(() => downloadSeparatedStem(null, { jobId: 'job-1', stem: 'bad' }), /无效的分离音轨类型/);
  } finally { global.fetch = originalFetch; fs.rmSync(temporaryRoot, { recursive: true, force: true }); }
});

test('ASR workflow keeps the renderer IPC contract while living outside main.js', async () => {
  const originalFetch = global.fetch;
  let call;
  global.fetch = async (url, options) => {
    call = { url, options };
    return { ok: true, status: 200, json: async () => ({ job_id: 'asr-1' }) };
  };
  try {
    const { submitTimelineAsr } = createResolveWorkflows({
      currentProject: async () => ({ GetCurrentTimeline: async () => ({ GetName: async () => 'E01' }) }),
      renderTimelineAudio: async () => 'C:\\temp\\audio.wav',
      path, fs: { readFileSync: () => Buffer.from('audio'), unlink: (_filePath, callback) => callback() },
    });
    assert.deepEqual(
      await submitTimelineAsr(null, {
        token: 'token-1',
        maximum: 12,
        scriptEpisodeId: 7,
      }),
      { job_id: 'asr-1', timelineIndex: null, timelineName: 'E01', scriptEpisodeId: 7 },
    );
    assert.equal(call.url, 'http://127.0.0.1:8863/api/video-to-srt');
    assert.equal(call.options.headers.Authorization, 'Bearer token-1');
    assert.equal(call.options.body.get('script_episode_id'), '7');
    assert.equal(call.options.body.get('timeline_name'), 'E01');
    assert.equal(call.options.body.get('use_ai'), 'true');
    assert.equal(call.options.body.get('max_chars'), '12');
  } finally {
    global.fetch = originalFetch;
  }
});
