import assert from 'node:assert/strict';
import {test} from 'node:test';
import {fromCommunity, reportURL} from '../site/comparison.js';
import {chargeCount, chargeGroups, explainCharge, num, points, requirementId, verdict} from '../site/report-data.js';

test('A negative upper bound can rule out a pass even with many successful checks', () => {
  const view = verdict({score: null, score_upper_bound: '-2.75', deductions: '7.75',
    counts: {pass: 64, fail: 1}, not_assessed: 13});
  assert.equal(view.final, false);
  assert.equal(view.formula, true);
  assert.equal(view.state, 'failed');
  assert.match(view.note, /13 пунктов/);
  assert.equal(num(view.score), '−2,75');
});

test('An upper bound at or above the pass threshold does not confirm a pass', () => {
  for (const bound of [2.2, 4.5, 5]) {
    const view = verdict({score_upper_bound: bound, infrastructure_errors: true});
    assert.equal(view.state, '');
    assert.match(view.note, /ошибок стенда/);
  }
  assert.equal(verdict({score: 2.2, grade: 'satisfactory'}).state, 'passed');
  assert.equal(verdict({score: 3, grade: 'unsatisfactory'}).state, 'failed');
  assert.equal(verdict({score: 3}).state, '');
});

test('An explicit zero is distinct from a missing total or an inconsistent calculation', () => {
  const perfect = verdict({deductions: 0, charges: [], score: 5, grade: 'excellent'});
  assert.equal(perfect.formula, true);
  assert.equal(perfect.final, true);
  assert.equal(perfect.state, 'passed');
  assert.equal(verdict({charges: []}).total, null);
  assert.equal(verdict({score: 0, score_upper_bound: 5}).score, 0);
  assert.equal(verdict({score: 2, deductions: 2}).formula, false);
  assert.equal(chargeGroups({deductions: 1, charges: [{points: .5}]}).consistent, false);
  assert.equal(chargeGroups({deductions: 1, charges: [{points: null}]}).sum, null);
  assert.equal(num(null), '—');
  assert.equal(points(1.25), '1,25 балла');
  assert.equal(chargeCount(11), '11 штрафов');
  assert.equal(chargeCount(21), '21 штраф');
});

test('Groups retain the original evidence index, including repeated rule IDs', () => {
  const charges = Object.freeze([
    {id:'F1C-GEN01', points: .25, reason:'из каркаса удалены объекты: Reports/Отчёт'},
    {id:'F1C-GEN01', points: .5, reason:'не выполнено требование: F03 — expected a reference to the chart Свойства'},
    {id:'F1C-GEN29', points: '1.50', reason:'управляемой блокировки этих регистров нет нигде: Остатки'},
  ].map(Object.freeze));
  const {groups, sum, consistent} = chargeGroups({charges, deductions: 2.25});
  assert.equal(sum, 2.25);
  assert.ok(consistent);
  assert.deepEqual(groups.map(g => g.items.map(c => c.index)), [[1], [2,0]]);
  assert.deepEqual(groups.map(g => g.total), [.5, 1.75]);
  assert.match(explainCharge(groups[0].items[0]).summary, /«Свойства»/);
  assert.equal(explainCharge(groups[1].items[0]).caption, 'Остатки');
  assert.equal(explainCharge(groups[1].items[1]).caption, 'Reports/Отчёт');
});

test('A penalty number alone does not identify a failed ticket check', () => {
  assert.equal(requirementId({id:'F1C-BU07'}), undefined);
  assert.equal(requirementId({defect_id:'requirement.PR13'}), 'PR13');
  assert.equal(requirementId({reason:'Ведомость не прошла проверку группировки по значениям характеристик.'}), 'OU20');
  assert.equal(requirementId({reason:'отчёт не соответствует заданию: PR19 — нет данных'}), 'PR19');
  const unknown = {id:'F1C-NEW', reason:'Новая диагностика', points:.5};
  const {groups} = chargeGroups({charges:[unknown]});
  assert.equal(groups[0].label, 'Другие нарушения');
  assert.ok(explainCharge(groups[0].items[0]).original.includes(unknown.reason));
});

test('An archived evaluation has its own URL and its own source context', () => {
  const current = fromCommunity({id:'a', result:{}, run_id:'attempt', source_context:'new.json',
    previous_evaluations:[{id:'a#1&b', result:{}, run_id:'attempt', source_context:'old.json'}]});
  assert.equal(reportURL(current), 'report.html?id=a');
  assert.equal(reportURL(current.history[0]), 'report.html?id=a%231%26b');
  assert.equal(current.history[0].sourceContext, 'old.json');
  assert.equal(reportURL({local:true,id:'a?b'}), 'report.html?local=a%3Fb');
});
