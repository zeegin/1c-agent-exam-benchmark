import assert from 'node:assert/strict';
import {test} from 'node:test';
import {setImmediate} from 'node:timers/promises';

async function launcher(t) {
  const elements = new Map();
  function element() {
    return {
      dataset: {}, setAttribute() {}, append(...items) { this.children = items; }, replaceChildren(...items) { this.children = items; },
      addEventListener(name, fn) { this[name] = fn; }
    };
  }
  function getElementById(id) {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  }
  const agent = {
    id: 'agent', selected: 'claude', title: 'Агент', state: 'ok', actions: [],
    options: [{value: 'claude', label: 'Claude Code'}], default_model: 'supported',
    models: [{id: 'supported', warning: 'Доступность модели не подтверждена.'},
      {id: 'unsupported', issue: 'Обновите клиент.'}]
  };
  const endpoints = {'penalty-info.json': {}, 'api/readiness': {ready: true, busy: false, steps: [agent]},
    'api/demo': {enabled: true}, 'api/results': {results: []}, 'api/community': {}};
  let poll, offline = false;
  const globals = {
    document: {getElementById, createElement: element},
    setInterval(callback) { poll = callback; },
    fetch: async path => {
      if (offline) return {ok: false};
      assert.ok(Object.hasOwn(endpoints, path), path);
      return {ok: true, json: async () => structuredClone(endpoints[path])};
    }
  };
  for (const [key, value] of Object.entries(globals)) {
    const saved = Object.getOwnPropertyDescriptor(globalThis, key);
    t.after(() => saved ? Object.defineProperty(globalThis, key, saved) : delete globalThis[key]);
    globalThis[key] = value;
  }
  await import('../site/measure.js?test=' + encodeURIComponent(t.name));
  await setImmediate();
  return {getElementById, poll, endpoints, setOffline(value) { offline = value; }};
}

test('the launcher shows only solver time against the limit, including during grading', async t => {
  const {getElementById, poll, endpoints} = await launcher(t);
  getElementById('timeline').children = [];
  const job = endpoints['api/demo'].job = {mode: 'run', phase: 'preparing', timeout_seconds: 7200, elapsed_seconds: 15};
  async function fields() {
    poll();
    await setImmediate();
    return getElementById('job-kv').children.map(row => row.textContent + row.children[0].textContent).join(' ');
  }
  assert.match(await fields(), /Лимит решения: 2:00:00/);
  assert.doesNotMatch(await fields(), /Время решения|Прошло/);
  Object.assign(job, {phase: 'solving', solve_seconds: 0});
  assert.match(await fields(), /Время решения: 0:00/);
  job.solve_seconds = 2066;
  for (const phase of ['solving', 'checking_gates', 'grading', 'publishing', 'finished']) {
    Object.assign(job, {phase, elapsed_seconds: job.elapsed_seconds + 600});
    const text = await fields();
    assert.match(text, /Время решения: 34:26/);
    assert.doesNotMatch(text, /Прошло/);
  }
  Object.assign(job, {mode: 'regrade', phase: 'grading', solve_seconds: null});
  assert.doesNotMatch(await fields(), /Время решения|Лимит решения|Прошло/);
});

test('model change refreshes the agent step, warning and launch button before any run', async t => {
  const {getElementById, poll, endpoints, setOffline} = await launcher(t);
  const model = getElementById('model'), message = getElementById('start-message');
  assert.equal(message.hidden, false);
  assert.match(message.textContent, /не подтверждена/);
  assert.equal(message.className, 'message');
  assert.equal(getElementById('start').disabled, false);
  model.value = 'unsupported';
  model.change();
  assert.equal(getElementById('start').disabled, true);
  await setImmediate();
  assert.equal(getElementById('start').disabled, true);
  assert.match(message.textContent, /Обновите/);
  assert.equal(getElementById('model-choice').dataset.model, 'unsupported');
  assert.match(getElementById('ready-summary').textContent, /Агент/);
  model.value = 'supported';
  model.change();
  await setImmediate();
  assert.equal(getElementById('start').disabled, false);
  assert.match(message.textContent, /не подтверждена/);

  assert.equal(getElementById('model-choice').dataset.model, 'supported');
  const status = endpoints['api/readiness'];
  status.busy = true;
  poll();
  await setImmediate();
  assert.equal(getElementById('start').disabled, true);
  const steps = getElementById('steps').children;
  poll();
  await setImmediate();
  assert.equal(getElementById('steps').children, steps);
  status.busy = false;
  poll();
  await setImmediate();
  assert.equal(getElementById('start').disabled, false);
  setOffline(true);
  poll();
  await setImmediate();
  assert.equal(getElementById('offline').hidden, false);
  assert.equal(getElementById('launch-panel').hidden, true);
  setOffline(false);
  poll();
  await setImmediate();
  assert.equal(getElementById('offline').hidden, true);
  assert.equal(getElementById('ready-panel').hidden, false);
  assert.equal(getElementById('launch-panel').hidden, false);
  assert.equal(getElementById('job-panel').hidden, true);
});
