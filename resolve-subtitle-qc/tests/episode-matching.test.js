const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const test = require('node:test');

const modulePromise = import(pathToFileURL(path.join(__dirname, '..', 'design', 'src', 'episode-matching.mjs')).href);

test('episode matching recognizes common Resolve timeline names', async () => {
  const { episodeNumberFromName } = await modulePromise;
  assert.equal(episodeNumberFromName('第001集'), 1);
  assert.equal(episodeNumberFromName('EP12_正片_v3'), 12);
  assert.equal(episodeNumberFromName('E07'), 7);
  assert.equal(episodeNumberFromName('成片_19'), 19);
  assert.equal(episodeNumberFromName('最终成片'), null);
});

test('automatic mapping assigns a unique episode to each selected timeline', async () => {
  const { buildAutomaticEpisodeMappings } = await modulePromise;
  const timelines = [{ index: 1, name: 'EP01' }, { index: 2, name: '第2集' }, { index: 3, name: '花絮' }];
  const episodes = [{ id: 10, episode_no: 1 }, { id: 20, episode_no: 2 }];
  assert.deepEqual(
    buildAutomaticEpisodeMappings(timelines, episodes, new Set([1, 2, 3])),
    { 1: '10', 2: '20', 3: '' },
  );
});

test('mapping validation rejects missing and duplicate episode assignments', async () => {
  const { validateEpisodeMappings } = await modulePromise;
  const timelines = [{ index: 1, name: 'EP01' }, { index: 2, name: 'EP02' }];
  const episodes = [{ id: 10, episode_no: 1 }, { id: 20, episode_no: 2 }];
  const duplicate = validateEpisodeMappings(timelines, episodes, new Set([1, 2]), { 1: '10', 2: '10' });
  assert.equal(duplicate.valid, false);
  assert.match(duplicate.errors[1], /不能关联多条时间线/);
  assert.match(duplicate.errors[2], /不能关联多条时间线/);

  const valid = validateEpisodeMappings(timelines, episodes, new Set([1, 2]), { 1: '10', 2: '20' });
  assert.deepEqual(valid, { valid: true, errors: {} });
});
