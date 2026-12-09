// Keep large, uniform read-only drilldowns small in the DOM. Original row
// nodes retain their actions; search supplies matches from the complete dataset.
window.NocTableWindow = function (wrap, table, rows, emptyRow) {
  if (rows.length < 300 || table.tBodies.length !== 1 || !table.tHead ||
      table.tHead.rows.length !== 1 || (table.querySelector('colgroup') || rows.some(row => row.querySelector('input, textarea, select, [contenteditable], [rowspan], [colspan]'))) ||
      !wrap.clientHeight || wrap.scrollHeight <= wrap.clientHeight ||
      table.querySelector('table')) return null;
  const body = table.tBodies[0];
  const heads = Array.from(table.tHead.rows[0].cells);
  if (!heads.length || heads.some(cell => cell.colSpan !== 1) ||
      rows.some(row => row.cells.length !== heads.length)) return null;
  // Wrapped, expanded and uneven rows keep their existing rendering. Do not
  // estimate their heights: that would hide records or make the scrollbar jump.
  const height = rows[0].getBoundingClientRect().height;
  if (height <= 0 || rows.some(row => Math.abs(row.getBoundingClientRect().height - height) > 1.1)) return null;
  const widths = heads.map(cell => cell.getBoundingClientRect().width);
  const originalStyle = table.getAttribute('style');
  const originalCount = table.getAttribute('aria-rowcount');
  const colgroup = document.createElement('colgroup');
  widths.forEach(width => {
    const col = document.createElement('col');
    col.style.width = `${width}px`;
    colgroup.appendChild(col);
  });
  table.insertBefore(colgroup, table.firstChild);
  table.style.tableLayout = 'fixed';
  table.style.minWidth = `${widths.reduce((a, b) => a + b, 0)}px`;
  const makeSpacer = () => {
    const row = document.createElement('tr');
    row.className = 'table-window-spacer';
    row.setAttribute('aria-hidden', 'true');
    const cell = document.createElement('td');
    cell.colSpan = heads.length;
    // A child prevents the shared blank-cell filler inserting an em dash.
    cell.appendChild(document.createElement('span'));
    row.appendChild(cell);
    return row;
  };
  const top = makeSpacer(), bottom = makeSpacer();
  let matches = rows, frame = 0, first = -1, last = -1, destroyed = false;
  function render() {
    frame = 0;
    if (destroyed || !wrap.isConnected) return;
    const start = Math.max(0, Math.floor((wrap.scrollTop - table.tHead.offsetHeight) / height) - 12);
    const from = Math.min(start, Math.max(0, matches.length - 1));
    const to = Math.min(matches.length, from + Math.ceil(wrap.clientHeight / height) + 25);
    if (from === first && to === last) return;
    // Keep focused controls when their row remains in view, but do not let
    // a clicked button prevent scrolling to other records.
    const active = document.activeElement;
    if (body.contains(active) && !matches.slice(from, to).some(row => row.contains(active))) active.blur();
    first = from; last = to;
    top.firstChild.style.height = `${from * height}px`;
    bottom.firstChild.style.height = `${(matches.length - to) * height}px`;
    body.replaceChildren(top, ...matches.slice(from, to), bottom, emptyRow);
    table.setAttribute('aria-rowcount', String(matches.length + 1));
  }
  function queue() { if (!frame && !destroyed) frame = requestAnimationFrame(render); }
  function beforePrint() { body.replaceChildren(...matches, emptyRow); }
  function afterPrint() { first = -1; queue(); }
  window.addEventListener('beforeprint', beforePrint);
  window.addEventListener('afterprint', afterPrint);
  wrap.addEventListener('scroll', queue, {passive: true});
  wrap.addEventListener('focusout', queue);
  const observer = new ResizeObserver(() => { first = -1; queue(); });
  observer.observe(wrap);
  render();
  return {
    filter(filtered) {
      matches = filtered;
      rows.forEach(row => { row.style.display = ''; });
      wrap.scrollTop = 0;
      first = -1;
      render();
    },
    destroy() {
      destroyed = true;
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener('beforeprint', beforePrint);
      window.removeEventListener('afterprint', afterPrint);
      wrap.removeEventListener('scroll', queue);
      wrap.removeEventListener('focusout', queue);
      if (body.parentElement === table) body.replaceChildren(...rows, emptyRow);
      colgroup.remove();
      if (originalStyle === null) table.removeAttribute('style');
      else table.setAttribute('style', originalStyle);
      if (originalCount === null) table.removeAttribute('aria-rowcount');
      else table.setAttribute('aria-rowcount', originalCount);
    }
  };
};
