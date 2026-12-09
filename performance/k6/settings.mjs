// Pure helpers, also tested with Node. No application configuration is loaded.
export function validate(config, env) {
  if (env.NOC_PERF_CONFIRM_STAGING !== 'I_CONFIRM_ISOLATED_STAGING' ||
      config.environment !== 'staging' || config.safety.databases_isolated !== true)
    throw new Error('Verified isolated staging confirmation is required');
  const match = /^(https?):\/\/([^/?#@]+)\/?$/.exec(config.base_url);
  if (!match || match[2].includes('\\')) throw new Error('Use a staging origin without credentials');
  const host = match[2].split(':')[0].toLowerCase();
  const denied = [...config.safety.production_hosts, '172.16.8.145', '172.16.101.185'];
  if (!config.safety.allowed_hosts.includes(host) || denied.includes(host))
    throw new Error('Host is not staging-allowlisted or is protected production');
  if (config.base_url.replace(/\/$/, '') !== (env.NOC_PERF_BASE_URL || '').replace(/\/$/, ''))
    throw new Error('NOC_PERF_BASE_URL must match the staging origin');
  for (const endpoint of config.endpoints) {
    if (!endpoint.path.startsWith('/') || endpoint.path.startsWith('//') || endpoint.path.includes('\\'))
      throw new Error('Endpoint leaves the staging origin');
    if (!/^[a-z][a-z0-9_]*$/.test(endpoint.name)) throw new Error('Invalid endpoint metric name');
  }
  if (!(config.poll_seconds > 0)) throw new Error('Polling period must be positive');
}

export function profile(type, config) {
  const base = { gracefulStop: '30s' };
  if (type === 'load') return {...base, executor: 'constant-vus', vus: config.normal_users, duration: '5m'};
  if (type === 'soak') return {...base, executor: 'constant-vus', vus: config.normal_users, duration: '1h'};
  if (type === 'spike') return {...base, executor: 'ramping-vus', startVUs: 10,
    stages: [{duration:'30s',target:10},{duration:'1s',target:200},{duration:'2m',target:200},{duration:'30s',target:10}]};
  if (type === 'stress') return {...base, executor: 'ramping-vus', startVUs: 10,
    stages: [10,20,50,100,200,400].map(target => ({duration:'1m',target}))};
  if (type === 'smoke') return {...base, executor: 'constant-vus', vus: 1, duration: '20s'};
  throw new Error('Unknown TEST_TYPE');
}
