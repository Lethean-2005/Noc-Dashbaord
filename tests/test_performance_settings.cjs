const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const helpers = import(pathToFileURL(path.join(__dirname,'../performance/k6/settings.mjs')).href);
function setup() {
  const config=JSON.parse(fs.readFileSync(path.join(__dirname,'../performance/staging.example.json'),'utf8'));
  config.safety.databases_isolated=true;
  return {config,env:{NOC_PERF_CONFIRM_STAGING:'I_CONFIRM_ISOLATED_STAGING',NOC_PERF_BASE_URL:config.base_url}};
}
test('verified staging is accepted; production cannot be allowlisted',async()=>{
  const {validate}=await helpers;const {config,env}=setup();validate(config,env);
  config.base_url='http://172.16.8.145:5000';config.safety.allowed_hosts=['172.16.8.145'];env.NOC_PERF_BASE_URL=config.base_url;
  assert.throws(()=>validate(config,env));
});
test('unconfirmed database isolation blocks load',async()=>{
  const {validate}=await helpers;const {config,env}=setup();config.safety.databases_isolated=false;
  assert.throws(()=>validate(config,env));
});
test('off-origin and backslash endpoint paths are blocked',async()=>{
  const {validate}=await helpers;
  for(const value of ['//production/','http://production/','/\\production']){
    const {config,env}=setup();config.endpoints[0].path=value;assert.throws(()=>validate(config,env));
  }
});
test('normal profile is 20 users for five minutes',async()=>{
  const {profile}=await helpers;const {config}=setup();const value=profile('load',config);
  assert.equal(value.vus,20);assert.equal(value.duration,'5m');
});
test('spike jumps from ten to two hundred users in one second',async()=>{
  const {profile}=await helpers;const {config}=setup();const value=profile('spike',config);
  assert.equal(value.startVUs,10);assert.deepEqual(value.stages[1],{duration:'1s',target:200});
});
test('soak lasts an hour and stress is bounded',async()=>{
  const {profile}=await helpers;const {config}=setup();assert.equal(profile('soak',config).duration,'1h');
  assert.equal(profile('stress',config).stages.at(-1).target,400);
  assert.throws(()=>profile('unknown',config));
});
