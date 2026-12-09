const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function setup() {
  const domReady=[],windowEvents={},stored=[];
  function form() {
    return {dataset:{},attrs:{},buttons:[{disabled:false,dataset:{}},{disabled:true,dataset:{}}],listeners:{},
      setAttribute(key,value){this.attrs[key]=value;},removeAttribute(key){delete this.attrs[key];},
      addEventListener(name,handler){this.listeners[name]=handler;},
      querySelectorAll(selector){return selector==='[data-submit-locked]' ? this.buttons.filter(b=>b.dataset.submitLocked) : this.buttons;},
    };
  }
  const forms={ackForm:form(),clearForm:form()};
  const elements={...forms,ackModalOverlay:{},clearModalOverlay:{},ackUsername:{value:'TestUser'},clearUsername:{value:'TestUser'}};
  const document={getElementById(id){return elements[id]||null;},querySelector(){return null;},
    addEventListener(name,handler){if(name==='DOMContentLoaded')domReady.push(handler);}};
  const window={addEventListener(name,handler){(windowEvents[name]??=[]).push(handler);}};
  const context=vm.createContext({document,window,localStorage:{getItem(){return null;},setItem(...args){stored.push(args);},removeItem(){}}});
  for(const name of ['acknowledge.js','alarm_actions.js'])
    vm.runInContext(fs.readFileSync(path.join(__dirname,'../app/static/js',name),'utf8'),context);
  domReady.forEach(callback=>callback());
  return {forms,stored,windowEvents};
}
function submit(form) {
  const event={defaultPrevented:false,preventDefault(){this.defaultPrevented=true;}};
  form.listeners.submit(event);return event;
}
for(const name of ['ackForm','clearForm']) {
  test(name+' permits one submit and blocks repeated clicks or Enter',()=>{
    const state=setup(),form=state.forms[name];
    assert.equal(submit(form).defaultPrevented,false);
    assert.equal(submit(form).defaultPrevented,true);
    assert.equal(form.attrs['aria-busy'],'true');
    assert.equal(form.buttons[0].disabled,true);
    assert.equal(state.stored.length,1);
  });
  test(name+' becomes usable after back/forward restore without unlocking unrelated buttons',()=>{
    const state=setup(),form=state.forms[name];submit(form);
    for(const callback of state.windowEvents.pageshow) callback({persisted:true});
    assert.equal(form.buttons[0].disabled,false);
    assert.equal(form.buttons[1].disabled,true);
    assert.equal(form.attrs['aria-busy'],undefined);
    assert.equal(submit(form).defaultPrevented,false);
  });
}
