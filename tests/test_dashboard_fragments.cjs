const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function setup() {
    const pending = [], errors = [], changes = [];
    const target = { innerHTML: 'original', attrs: {}, setAttribute(k,v) { this.attrs[k]=v; }, removeAttribute(k) { delete this.attrs[k]; } };
    const window = { location: { pathname: '/', search: '?volume_category=Power&response_time_category=Site+Down', hash: '' }, history: { replaceState(a,b,url) { changes.push(url); window.location.search = url.includes('?') ? url.slice(url.indexOf('?')) : ''; } }, showModal(title,message) { errors.push(message); } };
    class FakeFormData { constructor(form) { this.form=form; } getAll(name) { return this.form.values[name] || []; } }
    const document = { querySelector() { return target; },
        createElement() { return {innerHTML:'',firstElementChild:{matches(){return false;}},querySelector(){return null;}}; }
    };
    const fetch = (url, options) => new Promise(resolve => pending.push({ resolve, url, options }));
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../app/static/js/dashboard-fragments.js'), 'utf8'), { window, document, fetch, AbortController, URLSearchParams, FormData: FakeFormData, setTimeout, clearTimeout });
    return { api: window.NocDashboardFragments, pending, errors, changes, target };
}

test('newer filter response wins even if an older request ignores abort', async () => {
    const { api, pending, target, changes } = setup();
    const old = api.replace({ selector: '#cards', url: '/cards?old', search: '?old' });
    const current = api.replace({ selector: '#cards', url: '/cards?new', search: '?new' });
    assert.equal(pending[0].options.signal.aborted, true);
    pending[1].resolve({ ok: true, text: async () => 'new cards' });
    await current;
    pending[0].resolve({ ok: true, text: async () => 'old cards' });
    await old;
    assert.equal(target.innerHTML, 'new cards');
    assert.deepEqual(changes, ['/?new=']);
    assert.equal(target.attrs['aria-busy'], undefined);
});

test('failed response leaves existing cards intact and shows an error', async () => {
    const { api, pending, target, errors } = setup();
    const request = api.replace({ selector: '#cards', url: '/cards', search: '' });
    pending[0].resolve({ ok: false });
    await request;
    assert.equal(target.innerHTML, 'original');
    assert.equal(errors.length, 1);
    assert.equal(target.attrs['aria-busy'], undefined);
});

test('Apply preserves other cards current filters instead of stale hidden fields', () => {
    const { api } = setup();
    const form = { elements: [{ name: 'volume_category', type: 'checkbox' }, { name: 'response_time_category', type: 'hidden' }], values: { volume_category: ['Facility'], response_time_category: ['OLD'] } };
    const params = new URLSearchParams(api.searchForForm(form));
    assert.equal(params.get('volume_category'), 'Facility');
    assert.equal(params.get('response_time_category'), 'Site Down');
});

test('Clear removes only this dropdown selections', () => {
    const { api } = setup();
    const form = { elements: [{ name: 'volume_category', type: 'checkbox' }], values: {} };
    const params = new URLSearchParams(api.searchForForm(form, true));
    assert.equal(params.has('volume_category'), false);
    assert.equal(params.get('response_time_category'), 'Site Down');
});


test('concurrent sections preserve both filter changes in the URL', async () => {
    const { api, pending, changes } = setup();
    const a = api.replace({selector: '#graph', url: '/a', search: '?volume_category=Facility&response_time_category=Site+Down'});
    const b = api.replace({selector: '#performance', url: '/b', search: '?volume_category=Power&response_time_category=Power'});
    pending[0].resolve({ok:true, text:async()=> 'graph'});
    await a;
    assert.ok(changes[0].includes('volume_category=Facility'));
    pending[1].resolve({ok:true, text:async()=> 'performance'});
    await b;
    const result = new URLSearchParams(changes.at(-1).slice(1));
    assert.equal(result.get('volume_category'), 'Facility');
    assert.equal(result.get('response_time_category'), 'Power');
});


test('repeated Apply for the same pending filter does not restart its request', async () => {
    const { api, pending, target } = setup();
    const first = api.replace({selector:'#cards',url:'/cards?category=Power',search:'?category=Power'});
    await api.replace({selector:'#cards',url:'/cards?category=Power',search:'?category=Power'});
    assert.equal(pending.length, 1);
    assert.equal(pending[0].options.signal.aborted, false);
    pending[0].resolve({ok:true,text:async()=> 'Power cards'});
    await first;
    assert.equal(target.innerHTML, 'Power cards');
});


test('rapid filter changes send only the latest selection after debounce', async () => {
    const {api,pending,target}=setup();
    const requests=[];
    for(let index=0;index<10;index++) requests.push(api.replace({
        selector:'#cards',url:'/cards?value='+index,search:'?value='+index,debounceMs:15,
    }));
    assert.equal(pending.length,0);
    await new Promise(resolve=>setTimeout(resolve,40));
    assert.equal(pending.length,1);
    assert.equal(pending[0].url,'/cards?value=9');
    pending[0].resolve({ok:true,text:async()=> 'latest cards'});
    await Promise.all(requests);
    assert.equal(target.innerHTML,'latest cards');
    assert.equal(target.attrs['aria-busy'],undefined);
});

test('a stalled transport clears busy state, keeps cards, and ignores late content', async () => {
    const {api,pending,target,errors}=setup();
    await api.replace({selector:'#cards',url:'/cards',search:'',timeoutMs:15});
    assert.equal(pending[0].options.signal.aborted,true);
    assert.equal(target.innerHTML,'original');
    assert.equal(target.attrs['aria-busy'],undefined);
    assert.equal(errors.length,1);
    assert.match(errors[0],/timed out/);
    pending[0].resolve({ok:true,text:async()=> 'too late'});
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(target.innerHTML,'original');
    const retry=api.replace({selector:'#cards',url:'/cards',search:''});
    pending[1].resolve({ok:true,text:async()=> 'recovered'});await retry;
    assert.equal(target.innerHTML,'recovered');
});

test('a stalled response body is also bounded by the timeout', async () => {
    const {api,pending,target,errors}=setup();
    const request=api.replace({selector:'#cards',url:'/cards',search:'',timeoutMs:15});
    pending[0].resolve({ok:true,text:()=>new Promise(()=>{})});
    await request;
    assert.equal(target.attrs['aria-busy'],undefined);
    assert.equal(target.innerHTML,'original');
    assert.equal(errors.length,1);
});

test('an unrelated 200 HTML page cannot replace a graph root', async () => {
    const {api,pending,target,errors}=setup();
    const request=api.replace({selector:'.graph-row',url:'/graphs',search:'',replaceRoot:true});
    pending[0].resolve({ok:true,text:async()=> '<html>Login page</html>'});await request;
    assert.equal(target.innerHTML,'original');assert.equal(errors.length,1);
});

test('missing trend markup leaves the current section and URL intact', async () => {
    const {api,pending,target,errors,changes}=setup();
    const request=api.replace({selector:'#performance',url:'/performance',search:'?week=new',expectedSelector:'#perfTooltip'});
    pending[0].resolve({ok:true,text:async()=> '<div>Incomplete page</div>'});await request;
    assert.equal(target.innerHTML,'original');assert.equal(errors.length,1);assert.equal(changes.length,0);
});


test('lazy popup helper times out and permits a later retry', async () => {
    const {api,pending}=setup();
    await assert.rejects(api.fetchText('/popup',{timeoutMs:15}),/timed out/);
    assert.equal(pending[0].options.signal.aborted,true);
    const retry=api.fetchText('/popup');
    pending[1].resolve({ok:true,text:async()=> 'popup content'});
    assert.equal(await retry,'popup content');
});

test('lazy popup helper rejects failed responses and stalled bodies', async () => {
    const {api,pending}=setup();
    const failed=api.fetchText('/popup');pending[0].resolve({ok:false});
    await assert.rejects(failed,/Unable to load/);
    const stalled=api.fetchText('/popup',{timeoutMs:15});
    pending[1].resolve({ok:true,text:()=>new Promise(()=>{})});
    await assert.rejects(stalled,/timed out/);
});
