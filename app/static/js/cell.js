/* Keep every matching measurement available without thousands of live table rows. */
(() => {
  'use strict';
  // The shared header search handles Overall/Custom cards only. Wire Cell pages here.
  const headerSearch = document.getElementById('global-search');
  const results = document.getElementById('search-results');
  const cards = Array.from(document.querySelectorAll('.cell-kpi'));
  if (headerSearch && results && cards.length) {
    function closeResults() { results.replaceChildren(); results.classList.remove('open'); }
    headerSearch.setAttribute('aria-label', 'Search Cell performance cards');
    headerSearch.addEventListener('input', () => {
      closeResults();
      const query = headerSearch.value.trim().toLocaleLowerCase();
      if (!query) return;
      cards.filter(card => card.querySelector('h3').textContent.toLocaleLowerCase().includes(query))
        .forEach(card => {
          const link = document.createElement('a');
          link.className = 'search-result';
          link.href = card.href;
          link.textContent = card.querySelector('h3').textContent;
          results.appendChild(link);
        });
      if (!results.children.length) {
        const empty = document.createElement('div');
        empty.className = 'search-result sr-none';
        empty.textContent = 'No matching cards';
        results.appendChild(empty);
      }
      results.classList.add('open');
    });
    headerSearch.addEventListener('keydown', event => {
      if (event.key === 'Escape') closeResults();
      if (event.key === 'Enter') {
        const first = results.querySelector('a');
        if (first) { event.preventDefault(); first.click(); }
      }
    });
    document.addEventListener('click', event => {
      if (!event.target.closest('.topbar-search')) closeResults();
    });
  } else if (headerSearch && document.querySelector('.cell-drilldown-page')) {
    headerSearch.placeholder = 'Search cells or site codes';
    headerSearch.setAttribute('aria-label', 'Search cells or site codes');
    headerSearch.value = document.querySelector('.cell-search input').value;
    headerSearch.addEventListener('keydown', event => {
      if (event.key !== 'Enter') return;
      event.preventDefault();
      const form = document.querySelector('.cell-filters');
      form.querySelector('input[name="q"]').value = headerSearch.value;
      form.requestSubmit();
    });
  }
  const timeFilter = document.querySelector('.cell-time-filter');
  if (timeFilter) {
    const form = timeFilter.closest('form');
    const panel = timeFilter.querySelector('.cell-time-panel');
    const from = panel.querySelector('#cell-time-from');
    const to = panel.querySelector('#cell-time-to');
    const error = panel.querySelector('.cell-time-error');
    const historyKey = 'noc.cell.time-ranges';
    const historyDays = Number(form.dataset.historyDays);
    function showError(message) { error.textContent = message; error.hidden = false; }
    function remember() {
      try {
        const old = JSON.parse(localStorage.getItem(historyKey) || '[]');
        const entries = Array.isArray(old) ? old : [];
        const pair = [from.value.trim(), to.value.trim()];
        localStorage.setItem(historyKey, JSON.stringify([pair, ...entries.filter(p => Array.isArray(p) && p.join() !== pair.join())].slice(0, 4)));
      } catch (_) { /* Storage can be unavailable in private browser sessions. */ }
    }
    function fillDateTime(input) {
      if (/^\d{4}-\d{2}-\d{2}$/.test(input.value.trim())) {
        const date = input.value.trim();
        input.value = date + (input === from ? ' 00:00:00' : ' 23:59:59');
        if (input === from) to.value = date + ' 23:59:59';
      }
    }
    [from, to].forEach(input => input.addEventListener('blur', () => fillDateTime(input)));
    function apply() {
      fillDateTime(from); fillDateTime(to);
      if (!from.value.trim() || !to.value.trim()) { showError('Enter both From and To.'); return; }
      const valid = value => /^(now(?:-\d{1,5}[mhd])?|\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?)$/.test(value.trim());
      if (!valid(from.value) || !valid(to.value)) { showError('Use now, now-2d, or YYYY-MM-DD HH:MM:SS.'); return; }
      const referenceNow = Date.now();
      function timestamp(value) {
        value = value.trim();
        if (value === 'now') return referenceNow;
        const relative = /^now-(\d+)([mhd])$/.exec(value);
        if (relative) {
          const duration = Number(relative[1]) * {m: 60000, h: 3600000, d: 86400000}[relative[2]];
          return duration <= historyDays * 86400000 ? referenceNow - duration : NaN;
        }
        const normalized = value.replace(' ', 'T') + (value.length === 16 ? ':00' : '');
        const parsed = Date.parse(normalized + '+07:00');
        if (!Number.isFinite(parsed) || Number(value.slice(0, 4)) < 1) return NaN;
        return new Date(parsed + 7 * 3600000).toISOString().slice(0, 19) === normalized ? parsed : NaN;
      }
      const start = timestamp(from.value), end = timestamp(to.value);
      if (!Number.isFinite(start) || !Number.isFinite(end) || start >= end) { showError('From must be a valid time earlier than To.'); return; }
      if ((end > referenceNow && to.value.trim() !== localNow().slice(0, 10) + ' 23:59:59') || end - start > historyDays * 86400000) { showError(`Choose ${historyDays} days or less, ending no later than today.`); return; }
      form.elements.time_range.value = 'custom';
      form.elements.from.value = from.value.trim();
      form.elements.to.value = to.value.trim();
      remember();
      form.requestSubmit();
    }
    panel.querySelector('.cell-time-apply').addEventListener('click', apply);
    [from, to].forEach(input => input.addEventListener('keydown', event => {
      if (event.key === 'Enter') { event.preventDefault(); apply(); }
    }));
    panel.querySelectorAll('[data-time-range]').forEach(button => button.addEventListener('click', () => {
      form.elements.time_range.value = button.dataset.timeRange;
      form.elements.from.value = ''; form.elements.to.value = '';
      form.requestSubmit();
    }));
    panel.querySelector('.cell-time-search input').addEventListener('input', event => {
      const query = event.target.value.trim().toLowerCase();
      panel.querySelectorAll('[data-time-range]').forEach(button => { button.hidden = !button.textContent.toLowerCase().includes(query); });
    });
    panel.querySelector('.cell-time-search input').addEventListener('keydown', event => {
      // Searching the quick-range list must not submit unrelated form filters.
      if (event.key === 'Enter') event.preventDefault();
    });
    const calendar = panel.querySelector('.cell-calendar');
    const days = calendar.querySelector('.cell-calendar-days');
    let calendarTarget = from;
    let calendarButton = null;
    let rangeStart = null;
    let shownMonth;
    function localNow() {
      const parts = new Intl.DateTimeFormat('en-CA', {timeZone: 'Asia/Phnom_Penh', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'}).formatToParts(new Date());
      const get = type => parts.find(part => part.type === type).value;
      return `${get('year')}-${get('month')}-${get('day')} ${get('hour')}:${get('minute')}:${get('second')}`;
    }
    function key(date) { return date.toISOString().slice(0, 10); }
    function calendarDate(value) {
      if (/^\d{4}-\d{2}-\d{2}/.test(value)) return value.slice(0, 10);
      const match = /^now-(\d+)([mhd])$/.exec(value);
      if (match) {
        const now = Date.parse(localNow().replace(' ', 'T') + 'Z');
        return key(new Date(now - Number(match[1]) * {m: 60000, h: 3600000, d: 86400000}[match[2]]));
      }
      return localNow().slice(0, 10);
    }
    function closeCalendar() {
      calendar.hidden = true;
      if (calendarButton) calendarButton.focus();
    }
    function renderCalendar(focusDate) {
      calendar.querySelector('.cell-calendar-month strong').textContent = new Intl.DateTimeFormat('en-US', {month: 'long', year: 'numeric', timeZone: 'UTC'}).format(shownMonth);
      const year = shownMonth.getUTCFullYear(), month = shownMonth.getUTCMonth();
      const offset = (new Date(Date.UTC(year, month, 1)).getUTCDay() + 6) % 7;
      const today = localNow().slice(0, 10);
      const hasRange = Boolean(from.value.trim() && to.value.trim());
      const first = hasRange ? calendarDate(from.value) : "";
      const last = hasRange ? calendarDate(to.value) : "";
      const selected = calendarTarget.value.trim() ? calendarDate(calendarTarget.value) : "";
      const fragment = document.createDocumentFragment();
      for (let i = 0; i < 42; i++) {
        const date = new Date(Date.UTC(year, month, 1 - offset + i));
        const value = key(date);
        const button = document.createElement('button'); button.type = 'button';
        button.textContent = String(date.getUTCDate()); button.dataset.date = value;
        button.setAttribute('aria-label', new Intl.DateTimeFormat('en-GB', {dateStyle: 'full', timeZone: 'UTC'}).format(date));
        button.setAttribute('aria-pressed', String(value === selected));
        if (date.getUTCMonth() !== month) button.classList.add('cell-calendar-outside');
        if (hasRange && value >= first && value <= last) button.classList.add('cell-calendar-in-range');
        if (value === first) button.classList.add('cell-calendar-start');
        if (value === last) button.classList.add('cell-calendar-end');
        if (value === today) button.setAttribute('aria-current', 'date');
        button.disabled = value > today;
        button.tabIndex = value === (focusDate || selected) ? 0 : -1;
        button.addEventListener('click', event => {
          // Rendering replaces this button; keep the document outside-click handler from closing the picker.
          event.stopPropagation();
          error.hidden = true;
          if (rangeStart === null) {
            rangeStart = value;
            from.value = value + ' 00:00:00';
            to.value = value + ' 23:59:59';
            calendarTarget = to;
            renderCalendar(value);
            return;
          }
          const first = value < rangeStart ? value : rangeStart;
          const last = value < rangeStart ? rangeStart : value;
          from.value = first + ' 00:00:00';
          to.value = last + ' 23:59:59';
          rangeStart = null;
          calendarTarget = to;
          renderCalendar(value);
        });
        fragment.append(button);
      }
      days.replaceChildren(fragment);
      if (!days.querySelector('button[tabindex="0"]')) {
        const firstEnabled = days.querySelector('button:not(:disabled)');
        if (firstEnabled) firstEnabled.tabIndex = 0;
      }
      if (focusDate) days.querySelector(`[data-date="${focusDate}"]`)?.focus();
    }
    function positionCalendar() {
      const rect = panel.getBoundingClientRect();
      const width = Math.min(284, window.innerWidth - 24);
      calendar.style.width = width + 'px';
      calendar.style.left = Math.max(12, rect.left >= width + 8 ? rect.left - width - 2 : Math.min(rect.right + 2, window.innerWidth - width - 12)) + 'px';
      calendar.style.top = Math.max(12, Math.min(rect.top, window.innerHeight - 290)) + 'px';
    }
    panel.querySelectorAll('[data-calendar]').forEach(button => button.addEventListener('click', () => {
      calendarTarget = panel.querySelector('#' + button.dataset.calendar);
      calendarButton = button;
      rangeStart = calendarTarget === to && from.value.trim() ? calendarDate(from.value) : null;
      const date = calendarDate(calendarTarget.value);
      shownMonth = new Date(date + 'T00:00:00Z');
      if (!Number.isFinite(shownMonth.getTime())) shownMonth = new Date(localNow().slice(0, 10) + 'T00:00:00Z');
      shownMonth.setUTCDate(1);
      calendar.hidden = false;
      renderCalendar(); positionCalendar();
      const firstDate = days.querySelector('button[tabindex="0"]');
      (firstDate || calendar.querySelector('[data-calendar-month="-1"]')).focus();
    }));
    calendar.querySelector('[data-calendar-close]').addEventListener('click', closeCalendar);
    calendar.querySelectorAll('[data-calendar-month]').forEach(button => button.addEventListener('click', () => {
      shownMonth.setUTCMonth(shownMonth.getUTCMonth() + Number(button.dataset.calendarMonth)); renderCalendar();
    }));
    days.addEventListener('keydown', event => {
      const shifts = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7};
      if (!(event.key in shifts) || !event.target.dataset.date) return;
      event.preventDefault();
      const date = new Date(event.target.dataset.date + 'T00:00:00Z');
      date.setUTCDate(date.getUTCDate() + shifts[event.key]);
      if (key(date) > localNow().slice(0, 10)) return;
      shownMonth = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1));
      renderCalendar(key(date));
    });
    window.addEventListener('resize', () => { if (!calendar.hidden) positionCalendar(); });
    window.addEventListener('scroll', () => { if (!calendar.hidden) positionCalendar(); }, true);
    timeFilter.addEventListener('toggle', () => { if (!timeFilter.open) calendar.hidden = true; });
    panel.querySelector('[data-copy-range]').addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(JSON.stringify({from: from.value, to: to.value})); }
      catch (_) { showError('Clipboard is unavailable. Copy the From and To values manually.'); }
    });
    panel.querySelector('[data-paste-range]').addEventListener('click', async () => {
      try {
        const pair = JSON.parse(await navigator.clipboard.readText());
        if (typeof pair.from !== 'string' || typeof pair.to !== 'string') throw new Error('Invalid range');
        from.value = pair.from.slice(0, 64); to.value = pair.to.slice(0, 64);
      } catch (_) { showError('Paste From and To manually, or copy a range from this picker first.'); }
    });
    try {
      const entries = JSON.parse(localStorage.getItem(historyKey) || '[]');
      if (Array.isArray(entries)) entries.slice(0, 4).forEach(pair => {
        if (!Array.isArray(pair) || pair.length !== 2 || !pair.every(v => typeof v === 'string')) return;
        const button = document.createElement('button'); button.type = 'button';
        button.textContent = pair.join(' to ');
        button.addEventListener('click', () => { [from.value, to.value] = pair; apply(); });
        panel.querySelector('[data-recent-ranges]').append(button);
      });
      if (panel.querySelector('[data-recent-ranges]').children.length) {
        panel.querySelector('.cell-time-recent > p').textContent = 'Recently used ranges';
      }
    } catch (_) { /* History is optional. */ }
    document.addEventListener('click', event => { if (!timeFilter.contains(event.target)) timeFilter.open = false; });
    timeFilter.addEventListener('keydown', event => {
      if (event.key === 'Escape') {
        if (!calendar.hidden) { event.preventDefault(); event.stopPropagation(); closeCalendar(); }
        else { timeFilter.open = false; timeFilter.querySelector('summary').focus(); }
      }
    });
  }
  const source = document.getElementById('cell-rows');
  if (!source) return;
  const rows = JSON.parse(source.textContent);
  const viewport = document.querySelector('.cell-table-scroll');
  const table = viewport.querySelector('table');
  const body = table.tBodies[0];
  const height = 44;
  const overscan = 12;
  let scheduled = false;
  let previous = -1;
  table.classList.add('cell-virtual-table');
  table.setAttribute('aria-rowcount', String(rows.length + 1));
  function spacer(size) {
    const tr = document.createElement('tr');
    tr.setAttribute('aria-hidden', 'true');
    const td = tr.insertCell();
    td.colSpan = 5;
    // Shared blank-cell normalization must not add a dash to virtual spacers.
    td.appendChild(document.createElement('span'));
    td.style.cssText = `height:${size}px;padding:0;border:0`;
    return tr;
  }
  function render() {
    scheduled = false;
    const start = Math.max(0, Math.floor(Math.max(0, viewport.scrollTop - 44) / height) - overscan);
    if (start === previous) return;
    previous = start;
    const end = Math.min(rows.length, start + Math.ceil(viewport.clientHeight / height) + overscan * 2);
    const fragment = document.createDocumentFragment();
    if (start) fragment.append(spacer(start * height));
    for (let i = start; i < end; i++) {
      const tr = document.createElement('tr');
      tr.setAttribute('aria-rowindex', String(i + 2));
      rows[i].forEach((value, column) => {
        const td = tr.insertCell();
        td.textContent = value;
        td.title = value;
        if (column === 4) {
          const badge = document.createElement('span');
          const styles = { Poor: 'poor', Normal: 'normal', Invalid: 'invalid', 'No data': 'no-data' };
          badge.className = 'status-badge cell-status-' + (styles[value] || 'no-data');
          badge.textContent = value;
          td.replaceChildren(badge);
        }
      });
      fragment.append(tr);
    }
    if (end < rows.length) fragment.append(spacer((rows.length - end) * height));
    body.replaceChildren(fragment);
  }
  viewport.addEventListener('scroll', () => {
    if (!scheduled) { scheduled = true; requestAnimationFrame(render); }
  }, { passive: true });
  window.addEventListener('resize', () => { previous = -1; render(); });
  render();
})();
