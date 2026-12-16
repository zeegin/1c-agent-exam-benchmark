import {inconsistentConditions} from './result-catalog.js';

export const number = v => String(v).replace('.', ',');
export function reportURL(r) {
  return 'report.html?' + (r.local ? 'local=' : 'id=') + encodeURIComponent(r.id);
}

export function fromCommunity(r) {
  const v = r.result, c = r.conditions || {}, m = r.measurement || {};
  return {id: r.id, local: false, conditions: c, revision: r.grader_revision_sha256, model: v.model, declaredModel: c.model, declaredHarness: c.harness, declaredAgent: c.client, agent: c.client || 'не указан',
    agentVersion: c.client_version, effort: c.reasoning_effort, harness: v.harness, e: v, limit: c.solve_timeout_seconds,
    tokens: c.tokens || {}, tools: c.tools || {}, env: m.environment || {}, author: m.operator || {}, date: v.created_at,
    download: r.download, sha: r.archive_sha256, verification: r.verification, ownerVerification: r.owner_verification, sourceContext: r.source_context, regrade: r.regrade_required || [],
    runId: r.run_id || v.run_id || r.id, history: (r.previous_evaluations || []).map(fromCommunity)};
}

export function fromLocal(item) {
  const e = item.evaluation, run = item.run || {}, m = item.measurement || {};
  return {id: item.job_id, local: true, item, conditions: run, runId: e.run_id, model: e.model || run.model, declaredModel: run.model, declaredHarness: run.harness, declaredAgent: run.client, agent: run.client || item.agent || 'не указан', agentVersion: run.client_version,
    effort: run.reasoning_effort, harness: item.harness, e, limit: run.solve_timeout_seconds, tokens: run.tokens || {},
    tools: run.tools || {}, env: m.environment || {}, author: m.operator || {}, date: e.created_at,
    sourceContext: 'api/source-context?id=' + encodeURIComponent(item.job_id)};
}

export const stale = r => (r.regrade || []).length > 0;
export const numeric = x => (typeof x === 'number' || typeof x === 'string' && x.trim() !== '') && Number.isFinite(Number(x));
export const exact = r => numeric(r.e.score);
const value = r => exact(r) ? Number(r.e.score) : numeric(r.e.score_upper_bound) ? Number(r.e.score_upper_bound) : -Infinity;

export function scoreLabel(e) {
  if (numeric(e.score)) return `${number(e.score)} из 5`;
  return numeric(e.score_upper_bound) ? `не выше ${number(e.score_upper_bound)} из 5` : '—';
}

function cohort(r) {
  const c = r.conditions || {};
  return [limitKey(r.limit), c.network_profile, r.env?.isolation, r.e.platform, c.statement_sha256,
    c.starter_dt_sha256, c.execution_policy_sha256, r.revision, c.time_series || limitKey(r.limit)];
}

export function comparisonReason(r) {
  if (r.local) return 'Локальная попытка';
  if (stale(r)) return 'Нужен пересчёт';
  if (r.e.infrastructure_errors !== false || r.e.not_assessed !== 0 || r.e.counts?.inconclusive ||
      r.verification === 'repository_owner_incomplete') return 'Проверка неполная';
  if (!exact(r)) return 'Точный балл не установлен';
  if (r.e.comparison_eligible !== true || r.verification !== 'repository_owner') return 'Нет подтверждённого допуска к сравнению';
  if (inconsistentConditions(r).length || (r.env?.network_profile && r.env.network_profile !== r.conditions?.network_profile))
    return 'Условия противоречат друг другу';
  if (cohort(r).some(x => !x || x === 'unknown')) return 'Указаны не все условия серии';
  return '';
}

export function rankPlaces(records) {
  const groups = new Map(), places = new Map();
  for (const r of records) {
    if (comparisonReason(r)) continue;
    const key = JSON.stringify(cohort(r));
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(r);
  }
  for (const group of groups.values()) {
    group.sort((a, b) => value(b) - value(a) || a.e.solve_seconds - b.e.solve_seconds);
    group.forEach((r, i) => places.set(r.id, i + 1));
  }
  return places;
}
const keys = {
  score: value,
  solve: r => r.e.solve_seconds,
  tokens: r => r.tokens.fresh_input,
  date: r => Date.parse(r.date),
};

export function compareRows(a, b, {key, dir}) {
  if (key === 'penalties') return comparePenalties(a, b, dir);
  const x = keys[key](a), y = keys[key](b);
  if (!numeric(x) || !numeric(y)) return !numeric(x) ? (!numeric(y) ? 0 : 1) : -1;
  return dir * (x - y || (key === 'score' ? Number(exact(a)) - Number(exact(b)) : 0));
}

// A Counter omits zeroes. Only infer them when the full verdict list is present.
export function checkCount(e, verdict) {
  if (numeric(e.counts?.[verdict])) return e.counts[verdict];
  if (!Array.isArray(e.rules) || !e.rules.length) return null;
  return e.rules.filter(rule => rule.verdict === verdict).length;
}

// Use the recorded deductions, never the clamped score or its upper bound.
export function penaltyPoints(e) {
  const parse = v => {
    if ((typeof v !== 'string' && typeof v !== 'number') || (typeof v === 'string' && !v.trim())) return null;
    const n = Number(v);
    return Number.isFinite(n) && n >= 0 ? n : null;
  };
  if (e?.deductions != null) return parse(e.deductions);
  if (!Array.isArray(e?.charges) || !e.charges.length) return null;
  const points = e.charges.map(c => parse(c?.points));
  return points.some(n => n == null) ? null : Number(points.reduce((a, b) => a + b, 0).toPrecision(12));
}

export function comparePenalties(a, b, direction = 1) {
  const x = penaltyPoints(a.e), y = penaltyPoints(b.e);
  if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1;
  return direction * (x - y);
}

export function penaltyLabel(e) {
  const n = penaltyPoints(e);
  if (n == null) return 'штрафные баллы: нет данных';
  const partial = e.infrastructure_errors || e.score == null || Number(e.not_assessed) > 0 || Number(e.counts?.inconclusive) > 0;
  return `штрафные баллы: ${number(n)}${partial ? ' · проверка неполная' : ''}`;
}

// The solve limit is distinct from actual execution time. Unknown is selectable, not zero.
export function limitKey(limit) {
  if (typeof limit === 'string' && !/^\d+$/.test(limit)) return 'unknown';
  if (typeof limit !== 'string' && typeof limit !== 'number') return 'unknown';
  const seconds = Number(limit);
  return Number.isSafeInteger(seconds) && seconds > 0 ? String(seconds) : 'unknown';
}

export function limitLabel(limit) {
  const key = limitKey(limit);
  if (key === 'unknown') return 'Не указан';
  const seconds = Number(key), minutes = Math.floor(seconds / 60), remainder = seconds % 60;
  return minutes ? `${minutes} мин${remainder ? ` ${remainder} сек` : ''}` : `${seconds} сек`;
}

export function limitOptions(values) {
  const keys = new Set(values.map(limitKey));
  const numeric = [...keys].filter(k => k !== 'unknown').sort((a, b) => Number(a) - Number(b));
  if (keys.has('unknown')) numeric.push('unknown');
  return numeric.map(value => ({value, label: limitLabel(value)}));
}

export function matchesLimit(limit, selection) {
  return !selection || limitKey(limit) === selection;
}

export function comparisonNote(left, right) {
  const reasons = [...new Set([left, right].map(comparisonReason).filter(Boolean))];
  const fields = ['лимит времени', 'сеть', 'изоляция', 'версия 1С', 'билет', 'исходная база',
    'правила запуска', 'версия проверки', 'серия'];
  const rightValues = cohort(right);
  const leftValues = cohort(left);
  const changes = fields.filter((_, i) => leftValues[i] !== rightValues[i]);
  if (changes.length) reasons.push('Различаются условия — ' + changes.join(', '));
  return reasons.length ? reasons.join('. ') + '. По этим результатам нельзя определить победителя.'
    : 'Обе попытки входят в одну серию. Их точные баллы можно сравнивать.';
}
