const assert = require('assert');
const { registerIpcHandlers } = require('../com.duanju.subtitleqc/main/ipc');

const calls = [];
registerIpcHandlers({ handle: (channel, handler) => calls.push([channel, handler]) }, {
  'qc:one': () => 1,
  'qc:two': () => 2,
});
assert.deepStrictEqual(calls.map(([channel]) => channel), ['qc:one', 'qc:two']);
assert.strictEqual(calls[0][1](), 1);
