const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function setup() {
  const html = fs.readFileSync(path.join(__dirname,'../app/templates/dashboard/index.html'),'utf8');
  const source = html.split('<script>')[1].split('</script>')[0]
    .replace('{{ next_refresh_seconds }}','240');
  const timers = [];
  let reloads = 0;
  const document = {hidden:false,activeElement:null,modal:null,details:false,
    querySelector(selector) {return selector === 'details[open]' && this.details ? {} : null;},
    querySelectorAll() {return this.modal ? [this.modal] : [];},
    getElementById() {return null;},
  };
  vm.runInNewContext(source,{document,location:{reload(){reloads++;}},
    setTimeout(fn,delay){timers.push({fn,delay});}});
  return {document,timers,reloads:()=>reloads};
}

test('a typed draft is never forced away after repeated idle checks',()=>{
  const state=setup();state.document.activeElement={tagName:'INPUT'};
  assert.equal(state.timers.shift().delay,240000);
  // Trigger the scheduled refresh, then more than the previous 30-second deadline.
  // The inline function is available through the first scheduled callback.
  const retry=setup();retry.document.activeElement={tagName:'INPUT'};
  retry.timers.shift().fn();
  for(let index=0;index<10;index++) retry.timers.shift().fn();
  assert.equal(retry.reloads(),0);
  assert.equal(retry.timers[0].delay,5000);
  retry.document.activeElement=null;retry.timers.shift().fn();
  assert.equal(retry.reloads(),1);
});

test('hidden pages defer chart reload until visible',()=>{
  const state=setup();state.document.hidden=true;state.timers.shift().fn();
  assert.equal(state.reloads(),0);
  state.document.hidden=false;state.timers.shift().fn();assert.equal(state.reloads(),1);
});

test('open flex dialogs and filter controls preserve their state',()=>{
  for(const kind of ['modal','details']) {
    const state=setup();
    if(kind==='modal') state.document.modal={style:{display:'flex'}};
    else state.document.details=true;
    state.timers.shift().fn();assert.equal(state.reloads(),0);
  }
});
