import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

import {limitKey, limitLabel, limitOptions, matchesLimit, filtersMatch, fillLimitFilter, fromCommunity, fromLocal} from '../site/leaderboard.js';

const controls = Object.fromEntries(['agent', 'model', 'harness', 'limit'].map(k => ['f-' + k, {
  value: '', options: [], addEventListener() {},
  replaceChildren(...children) { this.options = children; this.value = children[0]?.value || ''; },
}]));
globalThis.document = {
  getElementById(id) { return controls[id] || {addEventListener() {}}; },
  querySelectorAll() { return []; },
  createElement(tag) { return {tag, value: '', textContent: ''}; },
};
assert.equal(limitKey(null), 'unknown');
assert.equal(limitKey(undefined), 'unknown');
assert.equal(limitKey(0), 'unknown');
assert.equal(limitKey(-1), 'unknown');
assert.equal(limitKey(''), 'unknown');
assert.equal(limitKey(' 1800'), 'unknown');
assert.equal(limitKey(1800), '1800');
assert.equal(limitKey('1800'), '1800');
assert.equal(limitLabel(1800), '30 мин');
assert.equal(limitLabel(3630), '60 мин 30 сек');
assert.equal(limitLabel(45), '45 сек');
assert.equal(limitLabel(null), 'Не указан');
assert.deepEqual(limitOptions([7200, 1800, null, 3600, 7200, 450, 30, '3600']), [
  {value:'30',label:'30 сек'}, {value:'450',label:'7 мин 30 сек'}, {value:'1800',label:'30 мин'},
  {value:'3600',label:'60 мин'}, {value:'7200',label:'120 мин'}, {value:'unknown',label:'Не указан'},
]);
assert.equal(matchesLimit(null, ''), true);
assert.equal(matchesLimit(null, 'unknown'), true);
assert.equal(matchesLimit(1800, 'unknown'), false);
assert.equal(matchesLimit(1800, '1800'), true);
assert.equal(matchesLimit(3600, '1800'), false);

const local = fromLocal({job_id:'demo-a', evaluation:{}, run:{solve_timeout_seconds:3600}, measurement:{}});
const community = fromCommunity({id:'demo-b', result:{}, conditions:{solve_timeout_seconds:1800}});
assert.equal(local.limit, 3600);
assert.equal(community.limit, 1800);
controls['f-limit'].value = '1800';
assert.equal(filtersMatch(community), true);
assert.equal(filtersMatch(local), false);
controls['f-agent'].value = 'claude';
assert.equal(filtersMatch(community), false);
controls['f-agent'].value = '';
fillLimitFilter([1800, 3600, null]);
assert.equal(controls['f-limit'].value, '1800');
fillLimitFilter([3600, null]);
assert.equal(controls['f-limit'].value, '');
controls['f-limit'].value = 'unknown';
fillLimitFilter([1800, null]);
assert.equal(controls['f-limit'].value, 'unknown');

const html = await readFile(new URL('../site/leaderboard.html', import.meta.url), 'utf8');
assert.match(html, /Лимит решения<select id="f-limit"/);
const css = await readFile(new URL('../site/style.css', import.meta.url), 'utf8');
assert.match(css, /\.filters \{ display: grid; grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)/);
assert.match(css, /\.filters \.mobile-sort \{ display: flex; grid-column: auto;/);
assert.match(css, /\.filters \.why \{ grid-column: auto;/);

const {rankPlaces, comparisonReason, scoreLabel} = await import('../site/leaderboard.js');
const {scoreText} = await import('../site/local.js');
for (const label of [scoreLabel,scoreText]) {
  assert.equal(label({score_upper_bound:'-1.5'}),'не выше -1,5 из 5');
  assert.equal(label({score:'-1.5'}),'-1,5 из 5');
  assert.equal(label({}),'—');
  assert.equal(label({score_upper_bound:0}),'не выше 0 из 5');
}
const candidate = (id,score,limit=1800) => fromCommunity({id,verification:'repository_owner',grader_revision_sha256:'rev',
  conditions:{solve_timeout_seconds:limit,network_profile:'open-book_shell',statement_sha256:'task',starter_dt_sha256:'starter',execution_policy_sha256:'policy'},
  measurement:{environment:{isolation:'macos'}},result:{score,comparison_eligible:true,not_assessed:0,platform:'8.3',infrastructure_errors:false}});
const a=candidate('a','3.5'), b=candidate('b','4'), c=candidate('c','3',3600);
assert.deepEqual([...rankPlaces([a,b,c])].sort(),[['a',2],['b',1],['c',1]]);
for (const diff of [{comparison_eligible:false},{comparison_eligible:undefined},{score:null},{score:''},{score:'bad'},{infrastructure_errors:true},{not_assessed:1}]) {
  const x={...a,e:{...a.e,...diff}};
  assert.ok(comparisonReason(x));
  assert.equal(rankPlaces([x]).size,0);
}
for (const x of [{...a,regrade:[{id:'grader_changed'}]},{...a,local:true},{...a,verification:'repository_owner_incomplete'}, {...a,env:{}}])
  assert.equal(rankPlaces([x]).size,0);
