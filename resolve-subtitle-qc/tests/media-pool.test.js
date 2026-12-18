const assert = require('assert');
const { findOrCreateFolder, safeMediaFileName } = require('../com.duanju.subtitleqc/main/resolve/media-pool');

(async () => {
  assert.strictEqual(safeMediaFileName('a<>b.wav'), 'a_b.wav');
  const existing = { id: 'existing' };
  assert.strictEqual(await findOrCreateFolder({}, {}, 'voices', async () => existing), existing);
  const created = { id: 'created' };
  assert.strictEqual(await findOrCreateFolder({ AddSubFolder: async () => created }, {}, 'voices', async () => null), created);
})().catch((error) => { throw error; });
