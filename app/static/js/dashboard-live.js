/* Refresh live badge values without replacing cards, filters or open dialogs. */
(() => {
  'use strict';
  const root = document.querySelector('[data-live-badges-url]');
  if (!root || !root.querySelectorAll('[data-badge-key]').length) return;
  const interval = Math.max(5, Number(root.dataset.liveInterval) || 5) * 1000;
  let timer;
  let pending;
  let stopped = false;
  let validator;
  let resumePending = false;
  function schedule(delay = interval) {
    clearTimeout(timer);
    if (!stopped && !document.hidden) timer = setTimeout(poll, delay);
  }
  function cancellable(task, signal) {
    if (signal.aborted) return Promise.reject(new DOMException('Request cancelled', 'AbortError'));
    return new Promise((resolve, reject) => {
      const cancel = () => reject(new DOMException('Request cancelled', 'AbortError'));
      signal.addEventListener('abort', cancel, {once: true});
      task.then(value => { signal.removeEventListener('abort', cancel); resolve(value); }, error => { signal.removeEventListener('abort', cancel); reject(error); });
    });
  }
  async function poll() {
    if (stopped || document.hidden || pending) return;
    resumePending = false;
    const started = Date.now();
    let nextDelay = interval;
    const controller = new AbortController();
    pending = controller;
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await cancellable(fetch(root.dataset.liveBadgesUrl, {
        cache: 'no-store', signal: controller.signal,
        headers: validator ? { 'If-None-Match': validator } : undefined,
      }), controller.signal);
      if (response.status === 304) {
        if (!validator) throw new Error('Unexpected conditional response');
        if (stopped || document.hidden || pending !== controller) return;
        root.dataset.liveState = 'current';
        nextDelay = Math.max(1000, interval - (Date.now() - started));
        return;
      }
      if (!response.ok) throw new Error('Live counts unavailable');
      const html = await cancellable(response.text(), controller.signal);
      if (stopped || document.hidden || pending !== controller) return;
      const fresh = new DOMParser().parseFromString(html, 'text/html');
      const badges = fresh.querySelectorAll('[data-badge-key]');
      if (!badges.length) throw new Error('Missing live counts');
      const incoming = new Map();
      for (const next of badges) {
        if (incoming.has(next.dataset.badgeKey) || !/^\d+$/.test(next.textContent.trim())) {
          throw new Error('Invalid live counts');
        }
        incoming.set(next.dataset.badgeKey, next);
      }
      const current = Array.from(root.querySelectorAll('[data-badge-key]'));
      // Validate the full displayed set before changing even one count or class.
      if (current.some(badge => !incoming.has(badge.dataset.badgeKey))) throw new Error('Incomplete live counts');
      let changed = false;
      current.forEach(badge => {
        const next = incoming.get(badge.dataset.badgeKey);
        const value = next.textContent.trim();
        if (badge.textContent.trim() !== value) {
          badge.textContent = value;
          changed = true;
        }
        for (const name of Array.from(badge.classList)) {
          if (name.startsWith('badge-') && name !== 'badge-alert' && !next.classList.contains(name)) {
            badge.classList.remove(name);
          }
        }
        for (const name of next.classList) {
          if (name !== 'badge-alert') badge.classList.add(name);
        }
      });
      validator = response.headers.get('ETag') || undefined;
      root.dataset.liveState = 'current';
      // Include request time in the cadence; never start concurrent requests.
      nextDelay = Math.max(1000, interval - (Date.now() - started));
      if (changed) document.dispatchEvent(new CustomEvent('noc:badges-updated'));
    } catch (error) {
      if (!stopped && !document.hidden) root.dataset.liveState = 'retrying';
      // Leave the last successful values in place. Never replace them with zeros.
    } finally {
      clearTimeout(timeout);
      if (pending === controller) pending = null;
      schedule(resumePending ? 0 : nextDelay);
    }
  }
  document.addEventListener('visibilitychange', () => {
    clearTimeout(timer);
    if (document.hidden) { if (pending) pending.abort(); }
    else { resumePending = true; schedule(0); }
  });
  window.addEventListener('pagehide', () => {
    stopped = true;
    clearTimeout(timer);
    if (pending) pending.abort();
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted) { stopped = false; resumePending = true; schedule(0); }
  });
  schedule();
})();
