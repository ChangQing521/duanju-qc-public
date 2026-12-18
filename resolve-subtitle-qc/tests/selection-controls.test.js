const assert = require('node:assert/strict');
const test = require('node:test');
const controlsModule = import('../design/src/selection-controls.mjs');

function input(scope, checked, value, master = false) {
  return { dataset: { selectionScope: scope }, checked, value: String(value), disabled: false, hasAttribute: () => master };
}

test('selection refresh retains valid choices without selecting new rows or resetting an empty choice', async () => {
  const { createSelectionControls } = await controlsModule;
  const state = { timelines: [{ index: 1 }, { index: 2 }] };
  const controls = createSelectionControls(state);
  controls.reconcile('batch');
  controls.change(input('batch', false, 1));
  state.timelines = [{ index: 2 }, { index: 3 }];
  controls.reconcile('batch');
  assert.deepEqual([...state.selectedTimelines], [2]);
  assert.equal(controls.summary('batch').mixed, true);
  controls.change(input('batch', false, 2));
  controls.reconcile('batch');
  assert.equal(state.selectedTimelines.size, 0);
});

test('select-all only includes eligible rows and keeps string episode keys intact', async () => {
  const { createSelectionControls } = await controlsModule;
  const state = { initEpisodes: [
    { name: '第01集', eligible: true },
    { name: '第02集', eligible: true, hasConflict: true },
    { name: '无素材', eligible: false },
  ] };
  const controls = createSelectionControls(state);
  controls.reconcile('init');
  assert.deepEqual([...state.selectedInitEpisodes], ['第01集']);
  assert.deepEqual(controls.summary('init'), { selected: 1, total: 1, all: true, mixed: false, disabled: false });
  assert.equal(controls.change(input('init', true, '第02集')), false);
  controls.change(input('init', false, '', true));
  controls.change(input('init', true, '', true));
  assert.deepEqual([...state.selectedInitEpisodes], ['第01集']);
});

test('stale selected IDs never make the header report a false all-selected state', async () => {
  const { createSelectionControls } = await controlsModule;
  const state = { timelines: [{ index: 1 }, { index: 2 }], selectedTimelines: new Set([1, 99]) };
  const controls = createSelectionControls(state);
  assert.equal(controls.summary('batch').all, false);
  assert.equal(controls.summary('batch').selected, 1);
  assert.equal(controls.summary('batch').mixed, true);
});

test('all six scopes reject selection changes during their existing execution state', async () => {
  const { createSelectionControls } = await controlsModule;
  for (const [scope, flag, value] of [
    ['init', 'initBusy', true], ['batch', 'batchBusy', true], ['export', 'subtitleExportBusy', true],
    ['separation', 'separationSubmitting', true], ['picture', 'pictureBusy', true],
    ['asr', 'asrSubmitting', true],
  ]) {
    const state = { timelines: [{ index: 1 }], initEpisodes: [{ name: 'EP01', eligible: true }], [flag]: value };
    const controls = createSelectionControls(state);
    controls.reconcile(scope);
    assert.equal(controls.summary(scope).disabled, true, scope);
    assert.equal(controls.change(input(scope, false, '', true)), false, scope);
  }
});

test('empty or entirely unavailable lists disable the header checkbox', async () => {
  const { createSelectionControls } = await controlsModule;
  const controls = createSelectionControls({ timelines: [{ index: 1, disabled: true }] });
  assert.equal(controls.summary('batch').total, 0);
  assert.equal(controls.summary('batch').disabled, true);
});
