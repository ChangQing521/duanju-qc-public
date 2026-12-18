const escape = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' })[char]);

export function checkboxMarkup({ id, label, checked = false, mixed = false, disabled = false, className = '', attributes = '' }) {
  return `<label class="ui-checkbox" title="${escape(label)}"><input id="${escape(id)}" class="checkbox-control ${escape(className)}" type="checkbox" aria-label="${escape(label)}" ${checked ? 'checked' : ''} ${disabled ? 'disabled' : ''} data-mixed="${mixed}" ${attributes}><span class="ui-checkbox-mark" aria-hidden="true"><svg class="ui-checkbox-tick" viewBox="0 0 16 16" fill="none"><path d="m3.5 8 3 3 6-6"/></svg><svg class="ui-checkbox-dash" viewBox="0 0 16 16" fill="none"><path d="M4 8h8"/></svg></span></label>`;
}

export function createSelectionControls(state) {
  const initialized = new Set();
  const specs = {
    init: { field: 'selectedInitEpisodes', items: () => state.initEpisodes || [], key: (item) => item.name, allowed: (item) => item.eligible && !item.hasConflict, busy: () => state.initBusy, defaultAll: true },
    batch: { field: 'selectedTimelines', busy: () => state.batchBusy, defaultAll: true },
    export: { field: 'subtitleExportSelection', busy: () => state.subtitleExportBusy, defaultAll: true },
    separation: { field: 'separationSelection', busy: () => state.separationSubmitting },
    picture: { field: 'pictureSelection', busy: () => state.pictureBusy, defaultAll: true },
    asr: { field: 'asrSelection', busy: () => state.asrSubmitting },
  };

  function context(scope) {
    const spec = specs[scope];
    if (!spec) throw new Error(`Unknown selection scope: ${scope}`);
    const items = spec.items ? spec.items() : state.timelines || [];
    const key = spec.key || ((item) => item.index);
    const allowed = spec.allowed || ((item) => item.selectable !== false && !item.disabled);
    const keys = items.filter(allowed).map(key);
    const selection = state[spec.field] instanceof Set ? state[spec.field] : new Set();
    return { spec, items, key, allowed, keys, selection, busy: Boolean(spec.busy()) };
  }

  function summary(scope) {
    const { keys, selection, busy } = context(scope);
    const selected = keys.filter((key) => selection.has(key)).length;
    return { selected, total: keys.length, all: keys.length > 0 && selected === keys.length, mixed: selected > 0 && selected < keys.length, disabled: busy || !keys.length };
  }

  function reconcile(scope) {
    const { spec, keys, selection } = context(scope);
    state[spec.field] = !initialized.has(scope) && spec.defaultAll
      ? new Set(keys)
      : new Set(keys.filter((key) => selection.has(key)));
    initialized.add(scope);
  }

  function master(scope) {
    const status = summary(scope);
    return checkboxMarkup({ id: `${scope}-select-all`, label: scope === 'init' ? '全选可创建的时间线' : '全选当前列表时间线', checked: status.all, mixed: status.mixed, disabled: status.disabled, attributes: `data-selection-scope="${scope}" data-selection-master data-selection-focus="${scope}:master"` });
  }

  function row(scope, item, { className = '' } = {}) {
    const { key, allowed, selection, busy } = context(scope);
    const value = key(item);
    return checkboxMarkup({ id: `${scope}-row-${value}`, label: `选择 ${item.name}`, checked: allowed(item) && selection.has(value), disabled: busy || !allowed(item), className, attributes: `value="${escape(value)}" data-selection-scope="${scope}" data-selection-focus="${escape(scope + ':row:' + value)}"` });
  }

  function count(scope) {
    const { selected, total } = summary(scope);
    return `<span class="selection-summary" data-selection-summary="${scope}">已选择 <b>${selected}</b> / ${total}</span>`;
  }

  function change(input) {
    const scope = input.dataset.selectionScope;
    if (!specs[scope]) return false;
    const { spec, keys, selection, busy } = context(scope);
    if (busy || input.disabled) return false;
    initialized.add(scope);
    if (input.hasAttribute('data-selection-master')) {
      state[spec.field] = input.checked ? new Set(keys) : new Set();
    } else {
      const key = keys.find((value) => String(value) === input.value);
      if (key === undefined) return false;
      const next = new Set(keys.filter((value) => selection.has(value)));
      input.checked ? next.add(key) : next.delete(key);
      state[spec.field] = next;
    }
    return true;
  }

  function sync(root, focusKey) {
    root.querySelectorAll('.ui-checkbox input').forEach((input) => {
      input.indeterminate = input.dataset.mixed === 'true';
      input.setAttribute('aria-checked', input.indeterminate ? 'mixed' : String(input.checked));
    });
    if (focusKey) {
      const input = [...root.querySelectorAll('[data-selection-focus]')].find((node) => node.dataset.selectionFocus === focusKey);
      if (input && !input.disabled) input.focus({ preventScroll: true });
    }
  }

  return { master, row, count, summary, reconcile, change, sync, scopes: Object.keys(specs) };
}
