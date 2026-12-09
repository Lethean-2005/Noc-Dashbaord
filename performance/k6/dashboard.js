import http from 'k6/http';
import execution from 'k6/execution';
import { check, sleep } from 'k6';
import { Trend, Rate, Counter } from 'k6/metrics';
import { validate, profile } from './settings.mjs';

const config = JSON.parse(open(__ENV.PERF_CONFIG || '../staging.json'));
validate(config, __ENV);
const type = __ENV.TEST_TYPE || 'load';
const base = config.base_url.replace(/\/$/, '');
const metrics = {};
const thresholds = {http_req_failed: ['rate<' + config.error_rate]};
for (const endpoint of config.endpoints) {
  metrics[endpoint.name] = {duration: new Trend('endpoint_' + endpoint.name, true),
    errors: new Rate('errors_' + endpoint.name), requests: new Counter('requests_' + endpoint.name)};
  thresholds['endpoint_' + endpoint.name] = ['p(95)<' + config.p95_ms];
  thresholds['errors_' + endpoint.name] = ['rate<' + config.error_rate];
}
// Stage metrics identify a tested capacity band; they are not an unlimited crash test.
let ackFixture = null;
if (__ENV.PERF_ACK_FIXTURE) {
  ackFixture = JSON.parse(open(__ENV.PERF_ACK_FIXTURE));
  if (__ENV.NOC_PERF_ALLOW_WRITES !== 'TEST_DATA_ONLY' || ackFixture.base_url !== config.base_url ||
      !/^NOC_PERF_[a-f0-9]{32}$/.test(ackFixture.marker) || !ackFixture.records.length || ackFixture.records.length > 100)
    throw new Error('Only an exported, verified staging fixture can enable acknowledgment writes');
  metrics.ack = {duration:new Trend('endpoint_ack',true),errors:new Rate('errors_ack'),requests:new Counter('requests_ack')};
  thresholds.endpoint_ack = ['p(95)<' + config.p95_ms];
  thresholds.errors_ack = ['rate<' + config.error_rate];
}
const phases = type === 'stress'  ? [10,20,50,100,200,400].map((users, index) => ({
  users, duration: new Trend('stress_phase_' + index, true), errors: new Rate('stress_errors_' + index)
})) : [];
export const options = {scenarios: {dashboard: profile(type, config)}, thresholds,
  discardResponseBodies: false, maxRedirects: 0, summaryTrendStats: ['avg','min','max','p(90)','p(95)','p(99)']};
const headers = {};
if (__ENV.NOC_PERF_TOKEN) headers.Authorization = 'Bearer ' + __ENV.NOC_PERF_TOKEN;
let cookiesSet = false;
function ensureCookies() {
  if (cookiesSet) return;
  for (const part of (__ENV.NOC_PERF_COOKIE || '').split(';')) {
    const split = part.indexOf('=');
    if (split > 0) http.cookieJar().set(base,part.slice(0,split).trim(),part.slice(split+1).trim());
  }
  cookiesSet = true;
}
if (ackFixture) options.scenarios.acknowledge = {executor:'shared-iterations',exec:'acknowledge',
  vus:2,iterations:ackFixture.records.length,maxDuration:'2m',startTime:'5s'};

export function setup() {
  ensureCookies();
  // 302/login pages do not count as a successful dashboard response.
  const endpoint = config.endpoints.find(e => e.name === 'summary');
  const response = http.get(base + endpoint.path, {headers, redirects:0, timeout:'15s', tags:{name:'preflight'}});
  if (response.status !== 200 || !response.body.includes(endpoint.marker))
    throw new Error('Staging preflight failed: endpoint, login, or response marker');
  return {started: Date.now()};
}
export default function (data) {
  ensureCookies();
  const started = Date.now();
  const endpoints = config.endpoints.filter(e => e.poll || __ITER % 6 === 0);
  const responses = http.batch(endpoints.map(e => ['GET',base+e.path,null,
    {headers, redirects:0, timeout:'15s',tags:{name:e.name}}]));
  responses.forEach((response,index) => {
    const endpoint = endpoints[index];
    const good = response.status === 200 && response.body !== null && response.body.includes(endpoint.marker);
    check(response, {[endpoint.name + ' returns expected content']: () => good});
    metrics[endpoint.name].duration.add(response.timings.duration);
    metrics[endpoint.name].errors.add(!good);
    metrics[endpoint.name].requests.add(1);
    if (phases.length) {
      const stage = Math.min(5,Math.floor((Date.now()-data.started)/60000));
      phases[stage].duration.add(response.timings.duration); phases[stage].errors.add(!good);
    }
  });
  // Request time is included; a slow request never starts overlapping polls in this VU.
  sleep(Math.max(0, config.poll_seconds-(Date.now()-started)/1000));
}
export function acknowledge() {
  ensureCookies();
  const record = ackFixture.records[execution.scenario.iterationInTest];
  const page = http.get(base+'/',{headers,redirects:0,timeout:'20s',tags:{name:'ack_csrf'}});
  const token = page.html().find('meta[name="csrf-token"]').attr('content');
  if (page.status !== 200 || !token) {
    metrics.ack.errors.add(true);check(page,{'ack CSRF session ready':()=>false});return;
  }
  const response = http.post(base+'/alarms/acknowledge',{
    id:record.id,source:'tct',username:'NOC_PERF',note:ackFixture.marker+' k6 acknowledgment',
    tt_inc_wo_id:'',csrf_token:token,
  },{headers:{...headers,Referer:base+'/'},redirects:0,timeout:'20s',tags:{name:'ack'},
     responseCallback:http.expectedStatuses(302)});
  const good = response.status === 302;
  check(response,{'ack returns expected redirect':()=>good});
  metrics.ack.duration.add(response.timings.duration);metrics.ack.errors.add(!good);metrics.ack.requests.add(1);
}
export function handleSummary(data) {
  data.noc = {test_type:type, normal_users:config.normal_users, peak_users:config.peak_users,
    poll_seconds:config.poll_seconds,p95_ms:config.p95_ms,error_rate:config.error_rate,
    endpoints:[...config.endpoints.map(e=>e.name),...(ackFixture?['ack']:[])],stress_targets:phases.map(p=>p.users)};
  const result = {}; result[__ENV.PERF_OUT || '../results/k6-summary.json'] = JSON.stringify(data,null,2);
  return result;
}
