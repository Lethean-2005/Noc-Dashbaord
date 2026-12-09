const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../app/static/js/dashboard-live.js'), 'utf8');
function badge(key, value) {
  const classes = new Set(['badge', 'badge-red']);
  return {dataset: {badgeKey: key}, textContent: String(value), classList: {contains: value => classes.has(value), add: value => classes.add(value), remove: value => classes.delete(value), [Symbol.iterator]: () => classes[Symbol.iterator]()}};
}
function response(values, etag = 'new') {
  return {status: 200, ok: true, headers: {get: () => etag}, text: async () => JSON.stringify(values)};
}
function setup(fetcher, initial = [['a', 1], ['b', 2]]) {
  let now = 0, next = 0; const timers = new Map(), events = {}, windowEvents = {}, calls = [];
  const badges = initial.map(([key, value]) => badge(key, value));
  const root = {dataset: {liveBadgesUrl: '/counts', liveInterval: '5'}, querySelectorAll: () => badges};
  const document = {hidden: false, querySelector: () => root, addEventListener: (key, fn) => {events[key] = fn;}, dispatchEvent() {}};
  class ClockDate extends Date { static now() { return now; } }
  const fetch = (...args) => {calls.push(args); return fetcher(calls.length, ...args);};
  vm.runInNewContext(source, {document, Date: ClockDate, AbortController, Error, Map, Set, Array, Number, Promise,
    DOMException, CustomEvent: class {}, DOMParser: class {parseFromString(text) {return {querySelectorAll: () => JSON.parse(text).map(([key, value]) => badge(key, value))};}},
    fetch, setTimeout(fn, delay) {const id = ++next; timers.set(id, {fn, at: now + delay}); return id;}, clearTimeout: id => timers.delete(id),
    window: {addEventListener: (key, fn) => {windowEvents[key] = fn;}}});
  async function flush() {for (let i = 0; i < 20; i++) await Promise.resolve();}
  async function advance(ms) {
    const end = now + ms; let count = 0;
    while (true) {
      const first = [...timers].sort((a, b) => a[1].at - b[1].at)[0];
      if (!first || first[1].at > end) break;
      if (++count > 100) throw new Error('Unexpected polling loop');
      timers.delete(first[0]); now = first[1].at; first[1].fn(); await flush();
    }
    now = end; await flush();
  }
  return {root, badges, document, events, calls, advance};
}

test('a body that ignores abort times out and a subsequent poll recovers', async () => {
  const s = setup(call => call === 1 ? Promise.resolve({status: 200, ok: true, text: () => new Promise(() => {})}) : Promise.resolve(response([['a', 3], ['b', 4]])));
  await s.advance(20000);
  assert.equal(s.root.dataset.liveState, 'retrying');
  await s.advance(5000);
  assert.equal(s.badges[0].textContent, '3');
});

test('invalid or missing counts never partially replace the last valid display', async () => {
  for (const invalid of [[['a', 9], ['b', 'bad']], [['a', 9]]]) {
    const s = setup(call => Promise.resolve(response(call === 1 ? invalid : [['a', 3], ['b', 4]])));
    await s.advance(5000);
    assert.deepEqual(s.badges.map(b => b.textContent), ['1', '2']);
    assert.equal(s.root.dataset.liveState, 'retrying');
    await s.advance(5000);
    assert.deepEqual(s.badges.map(b => b.textContent), ['3', '4']);
    assert.equal(s.calls[1][1].headers, undefined);
  }
});

test('all displayed copies of the same badge are refreshed', async () => {
  const s = setup(() => Promise.resolve(response([['a', 7], ['b', 0]])), [['a', 1], ['a', 1], ['b', 2]]);
  await s.advance(5000);
  assert.deepEqual(s.badges.map(b => b.textContent), ['7', '7', '0']);
});

test('a page with no live count targets does not poll', async () => {
  const s = setup(() => Promise.resolve(response([])), []);
  await s.advance(30000);
  assert.equal(s.calls.length, 0);
});

test('visibility resume recovers immediately even when old fetch ignores abort', async () => {
  const s = setup(call => call === 1 ? new Promise(() => {}) : Promise.resolve(response([['a', 5], ['b', 6]])));
  await s.advance(5000);
  s.document.hidden = true; s.events.visibilitychange();
  s.document.hidden = false; s.events.visibilitychange();
  await s.advance(0);
  assert.equal(s.badges[0].textContent, '5');
});
