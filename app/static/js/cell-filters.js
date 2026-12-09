/* Search and page cached filter options; never query a source database. */
(() => {
  'use strict';
  const form = document.querySelector('.cell-filters');
  if (!form) return;
  const vendors = JSON.parse(form.dataset.vendors);
  const selectionLimit = Number(form.dataset.selectionLimit);
  const states = new Map();
  document.querySelectorAll('[data-cell-select]').forEach(details => {
    const kind = details.dataset.cellSelect;
    states.set(kind, {details, kind, selected: new Set(Array.from(details.querySelectorAll('input[type="hidden"]'), i => i.value)), controller: null, timer: null, deadline: null, next: null, revision: '', loading: false, sequence: 0});
  });
  function sync(state) {
    const hidden = state.details.querySelector('.cell-selected-inputs');
    hidden.replaceChildren(...Array.from(state.selected, value => {
      const input = document.createElement('input'); input.type = 'hidden'; input.name = state.kind; input.value = value; return input;
    }));
    const label = state.selected.size === 1 ? Array.from(state.selected)[0] : state.selected.size ? `Selected (${state.selected.size})` : state.details.dataset.allLabel;
    document.getElementById(`cell-${state.kind}-value`).textContent = label;
    state.details.querySelector('.cell-selection-count').textContent = state.selected.size ? `Selected (${state.selected.size})` : state.details.dataset.allLabel;
    state.details.querySelector('[data-select-all]').checked = state.selected.size === 0;
    state.details.querySelectorAll('input[data-option]').forEach(input => { input.checked = state.selected.has(input.value); });
  }
  function invalidate(state) {
    clearTimeout(state.timer); clearTimeout(state.deadline); state.controller?.abort(); state.sequence++;
    state.next = null; state.loading = false;
    state.details.querySelector('.cell-select-options').replaceChildren();
    state.details.querySelector('.cell-options-more').hidden = true;
  }
  function changed(state) {
    sync(state);
    const downstream = state.kind === 'vendor' ? ['site', 'cell'] : state.kind === 'site' ? ['cell'] : [];
    downstream.forEach(kind => {
      const child = states.get(kind); child.selected.clear(); invalidate(child); sync(child);
      if (child.details.open) load(child, true);
    });
  }
  function appendOptions(state, values, reset) {
    const list = state.details.querySelector('.cell-select-options');
    if (reset) list.replaceChildren();
    const existing = new Set(Array.from(list.querySelectorAll('input'), input => input.value));
    values.forEach(value => {
      if (existing.has(value)) return;
      const label = document.createElement('label'); label.className = 'cell-select-option cell-vendor-option';
      const input = document.createElement('input'); input.type = 'checkbox'; input.value = value; input.dataset.option = ''; input.checked = state.selected.has(value);
      const text = document.createElement('span'); text.textContent = value; text.title = value;
      input.addEventListener('change', () => {
        if (input.checked && state.selected.size >= selectionLimit) { input.checked = false; state.details.querySelector('.cell-options-message').textContent = `Choose up to ${selectionLimit} values, or use All.`; return; }
        if (input.checked) state.selected.add(value); else state.selected.delete(value);
        changed(state);
      });
      label.append(input, text); list.append(label);
    });
  }
  function cancellable(task, signal) {
    if (signal.aborted) return Promise.reject(new DOMException('Request cancelled', 'AbortError'));
    return new Promise((resolve, reject) => {
      const cancel = () => reject(new DOMException('Request cancelled', 'AbortError'));
      signal.addEventListener('abort', cancel, {once: true});
      task.then(value => { signal.removeEventListener('abort', cancel); resolve(value); }, error => { signal.removeEventListener('abort', cancel); reject(error); });
    });
  }
  async function load(state, reset) {
    if (state.loading && !reset) return;
    clearTimeout(state.deadline); state.controller?.abort();
    const sequence = ++state.sequence;
    const controller = new AbortController(); state.controller = controller;
    state.loading = true;
    const message = state.details.querySelector('.cell-options-message');
    const more = state.details.querySelector('.cell-options-more');
    const query = state.details.querySelector('.cell-option-search').value.trim();
    const offset = reset ? 0 : state.next;
    message.textContent = 'Loading...'; more.hidden = true;
    if (reset) state.details.querySelector('.cell-select-options').replaceChildren();
    try {
      let result;
      if (state.kind === 'vendor') {
        const values = vendors.filter(v => v.toLowerCase().includes(query.toLowerCase()));
        result = {values, total: values.length, next_offset: null, revision: ''};
      } else {
        const params = new URLSearchParams(new FormData(form));
        params.set('kind', state.kind); params.set('search', query); params.set('offset', String(offset || 0));
        params.delete('q'); params.delete('metric'); params.delete('status'); params.delete('cell');
        if (state.kind === 'site') params.delete('site');
        state.deadline = setTimeout(() => controller.abort(), 10000);
        const response = await cancellable(fetch(form.dataset.optionsUrl + '?' + params, {signal: controller.signal, headers: {'Accept': 'application/json'}, cache: 'no-store'}), controller.signal);
        if (!response.ok) throw new Error('Options request failed');
        result = await cancellable(response.json(), controller.signal);
        if (!Array.isArray(result.values) || !result.values.every(v => typeof v === 'string') || !Number.isInteger(result.total) || result.total < result.values.length || typeof result.revision !== 'string' || (result.next_offset !== null && (!Number.isInteger(result.next_offset) || result.next_offset <= (offset || 0) || result.next_offset >= result.total))) throw new Error('Invalid options');
      }
      if (sequence !== state.sequence) return;
      if (!reset && state.revision !== result.revision) { state.loading = false; return load(state, true); }
      appendOptions(state, result.values, reset);
      state.revision = result.revision; state.next = result.next_offset;
      more.hidden = state.next === null;
      more.textContent = 'Load more';
      message.textContent = result.total ? `${state.details.querySelectorAll('input[data-option]').length} of ${result.total.toLocaleString()} options` : 'No matching options in this measurement range.';
    } catch (error) {
      if (sequence !== state.sequence) return;
      message.textContent = 'Could not load options. Click Retry.';
      more.hidden = false; more.textContent = 'Retry'; state.next = reset ? 0 : offset;
    } finally {
      if (sequence === state.sequence) { clearTimeout(state.deadline); state.loading = false; }
    }
  }
  states.forEach(state => {
    sync(state);
    state.details.addEventListener('toggle', () => {
      if (state.details.open) load(state, true);
      else { clearTimeout(state.timer); clearTimeout(state.deadline); state.controller?.abort(); state.sequence++; state.loading = false; }
    });
    state.details.querySelector('.cell-option-search').addEventListener('input', () => {
      clearTimeout(state.timer); state.controller?.abort(); state.sequence++; state.loading = false;
      state.timer = setTimeout(() => load(state, true), 200);
    });
    state.details.querySelector('.cell-option-search').addEventListener('keydown', event => { if (event.key === 'Enter') event.preventDefault(); });
    state.details.querySelector('[data-select-all]').addEventListener('change', () => { state.selected.clear(); changed(state); });
    state.details.querySelector('[data-select-clear]').addEventListener('click', () => { state.selected.clear(); changed(state); });
    state.details.querySelector('[data-select-done]').addEventListener('click', () => { state.details.open = false; state.details.querySelector('summary').focus(); });
    state.details.querySelector('[data-select-apply]').addEventListener('click', () => form.requestSubmit());
    state.details.querySelector('.cell-options-more').addEventListener('click', event => load(state, event.currentTarget.textContent === 'Retry' && !state.next));
    state.details.querySelector('.cell-select-scroll').addEventListener('scroll', event => {
      const box = event.currentTarget;
      if (state.next !== null && !state.loading && box.scrollTop + box.clientHeight >= box.scrollHeight - 24) load(state, false);
    }, {passive: true});
    state.details.addEventListener('keydown', event => { if (event.key === 'Escape') { state.details.open = false; state.details.querySelector('summary').focus(); } });
  });
  document.addEventListener('click', event => states.forEach(state => { if (!state.details.contains(event.target)) state.details.open = false; }));
})();
