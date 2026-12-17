// Shared public and local comparison table. Each saved evaluation has its own report URL.
import {estimateApiCost} from './api-cost.js';
import {validResultCatalog, outsideCatalog, catalogNotice, inconsistentConditions} from './result-catalog.js';

import {fromCommunity, fromLocal, reportURL, scoreLabel, comparisonNote, comparisonReason, rankPlaces, compareRows,
  matchesLimit, limitLabel, limitOptions, stale, exact, numeric, number, penaltyPoints, penaltyLabel, checkCount} from './comparison.js';
export * from './comparison.js';

const $ = id => document.getElementById(id);
const node = (tag, text, cls) => { const n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n; };
const grades = {unsatisfactory: 'Неудовлетворительно', satisfactory: 'Удовлетворительно', good: 'Хорошо', excellent: 'Отлично'};
const agents = {cursor: 'Cursor', codex: 'Codex', claude: 'Claude Code'};
const tokens = n => n == null ? '—' : n >= 1e6 ? number((n / 1e6).toFixed(1)) + ' млн' : n >= 1e3 ? Math.round(n / 1e3) + ' тыс.' : String(n);
const minutes = s => s == null ? '—' : `${Math.floor(Math.round(s) / 60)}:${String(Math.round(s) % 60).padStart(2, '0')}`;
const harnessName = h => !h || h === 'none' ? 'Без дополнений' : h;
let rows = [], sort = {key: 'penalties', dir: 1}, local = null, submit = null, resultCatalog = null;

export function filtersMatch(r) {
  return ['agent', 'model', 'harness'].every(k => !$('f-' + k).value || String(r[k]) === $('f-' + k).value)
    && matchesLimit(r.limit, $('f-limit').value);
}

export function fillLimitFilter(values) {
  const select = $('f-limit'), current = select.value;
  const all = node('option', 'Все'); all.value = '';
  const options = limitOptions(values).map(({value, label}) => { const o = node('option', label); o.value = value; return o; });
  select.replaceChildren(all, ...options);
  if ([...select.options].some(o => o.value === current)) select.value = current;
}

function fillFilter(id, values, label) {
  const select = $(id), current = select.value;
  select.replaceChildren(node('option', 'Все'), ...[...new Set(values)].sort().map(v => { const o = node('option', label(v)); o.value = v; return o; }));
  select.firstChild.value = '';
  if ([...select.options].some(o => o.value === current)) select.value = current;
}

function sub(parent, text) { if (text) parent.append(node('small', text)); return parent; }

const chosen = new Set();
let choosing = false;
let unavailable = false;
const agentName = r => agents[r.agent] || r.agent;
const authorName = r => r.author.github ? '@' + r.author.github : r.author.name || 'Не указан';
const dateLabel = r => r.date ? new Date(r.date).toLocaleDateString('ru-RU') : '—';
const deduction = r => penaltyPoints(r.e) == null ? '—' : number(penaltyPoints(r.e));
const cost = r => {
  const dollars = estimateApiCost(r.model, r.tokens);
  return dollars == null ? '—' : '≈ $' + number(dollars.toFixed(2));
};
const limitText = r => r.limit && Number(r.limit) % 3600 === 0 ? (r.limit / 3600) + ' ч' : limitLabel(r.limit);

// Keep the table state on its own history entry. Also works when the browser
// evicts the document from its back-forward cache while viewing an assessment.
function reportLink(r, label, cls) {
  const link = node('a', label, cls);
  link.href = reportURL(r);
  link.addEventListener('click', () => {
    history.replaceState({board: {
      filters: filterIds.map(id => $(id).value), sort, choosing, chosen: [...chosen],
      expanded: $('toggle-filters').getAttribute('aria-expanded'), pair: !!link.closest('.pair'),
      scroll: window.scrollY
    }}, '');
  });
  return link;
}

function showComparison() {
  const pair = [...chosen].map(id => rows.find(r => r.id === id));
  if (pair.length !== 2 || !pair.every(Boolean)) return;
  const dialog = node('dialog', null, 'ask pair');
  dialog.setAttribute('aria-label', 'Сравнение попыток');
  const top = node('header');
  const close = node('button', 'Закрыть', 'btn small');
  close.onclick = () => dialog.close();
  top.append(node('h2', 'Сравнение попыток'), close);
  const table = node('table', null, 'data');
  const header = table.createTHead().insertRow();
  header.append(node('th', 'Показатель'));
  for (const r of pair) {
    const th = node('th');
    const model = node('span', r.model || 'Модель не указана');
    model.dataset.model = r.model || '';
    th.append(model);
    sub(th, authorName(r) + ' · ' + dateLabel(r));
    sub(th, harnessName(r.harness));
    header.append(th);
  }
  const body = table.createTBody();
  for (const [label, read] of [
    ['Балл', r => scoreLabel(r.e)], ['Штрафные баллы', deduction],
    ['Пройдено проверок', r => checkCount(r.e, 'pass')], ['Не пройдено', r => checkCount(r.e, 'fail')],
    ['Нет ответа', r => checkCount(r.e, 'inconclusive')],
    ['Пункты без оценки', r => r.e.not_assessed], ['Время (мин:с)', r => minutes(r.e.solve_seconds)],
    ['Лимит', limitText], ['Агент', r => [agentName(r), r.agentVersion].filter(Boolean).join(' ')],
    ['Инструменты', r => harnessName(r.harness)], ['Версия 1С при проверке', r => r.e.platform],
    ['Новые входные токены', r => tokens(r.tokens.fresh_input)], ['Токены ответа', r => tokens(r.tokens.output)],
    ['Стоимость по API', cost], ['Статус', r => comparisonReason(r) || 'В рейтинге']
  ]) {
    const line = body.insertRow();
    const key = node('th', label);
    key.scope = 'row';
    line.append(key, ...pair.map(r => node('td', read(r) ?? '—')));
  }
  const links = body.insertRow();
  links.append(node('th', 'Разбор'));
  for (const r of pair) {
    const b = reportLink(r, 'Открыть', 'link-button');
    links.insertCell().append(b);
  }
  dialog.append(top, node('p', comparisonNote(...pair), 'notice'), table);
  dialog.addEventListener('close', () => dialog.remove(), {once: true});
  document.body.append(dialog);
  dialog.showModal();
}

function syncSelection() {
  $('selection').hidden = !choosing;
  $('selection-label').textContent = ['Выберите две попытки', 'Выберите ещё одну попытку', 'Две попытки выбраны'][chosen.size];
  const hidden = rows.filter(r => chosen.has(r.id) && !filtersMatch(r));
  if (hidden.length) $('selection-label').textContent += ' · Скрыто фильтром — ' + hidden.map(r => r.model).join(', ');
  $('show-choice').disabled = chosen.size !== 2;
  $('clear-choice').disabled = chosen.size === 0;
  $('compare').setAttribute('aria-pressed', String(choosing));
  $('compare').querySelector('span').textContent = choosing ? 'Отменить' : 'Сравнить';
  for (const box of $('rows').querySelectorAll('input[type=checkbox]')) {
    box.checked = chosen.has(box.value);
    box.disabled = chosen.size === 2 && !box.checked;
    box.closest('tr').classList.toggle('selected', box.checked);
  }
}

function attemptRow(r, places) {
  const tr = node('tr', null, 'row-main' + (r.local ? ' mine' : ''));
  const name = [r.model, authorName(r), dateLabel(r), harnessName(r.harness), limitText(r)].join(', ');
  if (choosing) {
    const box = node('input');
    box.type = 'checkbox'; box.value = r.id;
    box.setAttribute('aria-label', 'Сравнить ' + name);
    box.onchange = () => {
      if (box.checked) chosen.add(r.id); else chosen.delete(r.id);
      syncSelection();
    };
    tr.insertCell().append(box);
    tr.cells[0].className = 'select-cell';
  }
  if (places.size) {
    const place = node('td', places.get(r.id) ?? '—', 'place');
    place.title = comparisonReason(r) || 'Место в своей серии';
    tr.append(place);
  }
  const who = node('td', null, 'who');
  const identity = node('div', null, 'identity');
  identity.dataset.model = r.model || '';
  const title = node('div');
  const more = reportLink(r, r.model || 'Модель не указана', 'open-run');
  more.setAttribute('aria-label', 'Открыть разбор — ' + name);
  title.append(more);
  sub(title, [agentName(r), r.agentVersion].filter(Boolean).join(' · '));
  const tools = node('td', harnessName(r.harness), 'equipment');
  if (outsideCatalog(r, resultCatalog).length) {
    const hint = node('small', 'Вне каталога', 'caution');
    hint.title = catalogNotice(r, resultCatalog);
    tools.append(hint);
  }
  if (inconsistentConditions(r).length) title.append(node('small', 'Условия расходятся', 'caution'));
  identity.append(title);
  who.append(identity);
  const score = node('td', null, 'assessment');
  const bound = !exact(r) && numeric(r.e.score_upper_bound);
  score.append(node('b', bound ? 'не выше ' + number(r.e.score_upper_bound) : exact(r) ? number(r.e.score) + ' из 5' : 'Нет оценки'));
  const reason = r.local ? 'Моя попытка' : comparisonReason(r);
  sub(score, stale(r) ? 'Ждёт пересчёта' : reason || grades[r.e.grade] || 'В рейтинге');
  const points = node('td', deduction(r), 'deductions');
  points.title = penaltyLabel(r.e);
  const time = node('td', minutes(r.e.solve_seconds), 'elapsed');
  time.title = 'Время решения в минутах и секундах';
  sub(time, 'лимит ' + limitText(r));
  const usage = node('td', tokens(r.tokens.fresh_input), 'usage');
  sub(usage, cost(r));
  usage.title = 'Новые входные токены. Ниже — примерная стоимость всего запроса и ответа по тарифам API.';
  const author = node('td', null, 'author');
  if (r.author.github) {
    const a = node('a', authorName(r));
    a.href = 'https://github.com/' + encodeURIComponent(r.author.github);
    a.title = r.author.name || authorName(r);
    author.append(a);
  } else author.append(node('span', authorName(r)));
  sub(author, dateLabel(r));
  const actions = node('td', null, 'row-actions');
  if (r.local && submit) {
    const box = node('div', null, 'actions');
    submit(box, r.item, local.community, local.githubReady, load);
    actions.append(box);
  } else if (r.download) {
    const download = node('a', null, 'download');
    download.href = r.download; download.download = '';
    download.title = 'Скачать решение и оценку — ' + name;
    download.setAttribute('aria-label', download.title);
    actions.append(download);
  }
  const arrow = reportLink(r, null, 'details-button');
  arrow.setAttribute('aria-label', 'Подробнее — ' + name);
  arrow.title = 'Разбор решения';
  actions.append(arrow);
  tr.append(who, tools, score, points, time, usage, author, actions);
  tr.addEventListener('click', event => {
    if (event.target.closest('button,a,input,details,.actions') || window.getSelection()?.toString()) return;
    if (choosing) tr.querySelector('input').click();
    else more.click();
  });
  return tr;
}

function render() {
  const visible = rows.filter(filtersMatch).sort((a, b) => compareRows(a, b, sort)
    || compareRows(a, b, {key: 'solve', dir: 1}));
  const places = rankPlaces(rows);
  for (const th of document.querySelectorAll('.sort')) {
    th.dataset.dir = th.dataset.key === sort.key ? (sort.dir > 0 ? 'asc' : 'desc') : '';
    th.parentElement.setAttribute('aria-sort', th.dataset.dir ? (sort.dir > 0 ? 'ascending' : 'descending') : 'none');
  }
  document.querySelector('th.place').hidden = !places.size;
  document.querySelector('th.select-cell').hidden = !choosing;
  $('rows').replaceChildren(...visible.map(r => attemptRow(r, places)));
  $('summary').textContent = visible.length + ' из ' + rows.length;
  $('compare').disabled = rows.length < 2 && !choosing;
  const count = filterIds.filter(id => $(id).value).length;
  $('reset').disabled = !count;
  $('model-choice').dataset.model = $('f-model').value;
  $('toggle-filters').querySelector('span').textContent = 'Фильтры и сортировка' + (count ? ' · ' + count : '');
  $('empty').hidden = visible.length > 0 || unavailable;
  $('empty').textContent = rows.length ? 'Таких попыток нет. Измените условия или сбросьте фильтры.' : 'Здесь появятся первые опубликованные попытки.';
  document.querySelector('.table-wrap').hidden = !visible.length;
  const note = $('regrade-note');
  const pending = visible.filter(stale).length;
  note.hidden = !pending;
  note.textContent = pending === visible.length
    ? 'Эти оценки ждут пересчёта после обновления проверки. Пока места не присвоены.'
    : 'Часть оценок ждёт пересчёта. Эти попытки пока без места.';
  syncSelection();
}

const filterIds = ['f-agent', 'f-model', 'f-harness', 'f-limit'];

async function load() {
  try {
    const response = await fetch('result-catalog.json', {cache: 'no-store'});
    if (!response.ok) throw new Error();
    const catalog = await response.json();
    if (!validResultCatalog(catalog)) throw new Error();
    resultCatalog = catalog;
  } catch { resultCatalog = null; }
  let community = [];
  unavailable = false;
  try {
    const response = await fetch('community.json', {cache: 'no-store'});
    if (!response.ok) throw new Error();
    community = (await response.json()).results.map(fromCommunity);
  } catch { unavailable = true; }
  const sent = new Set(community.flatMap(r => [r.runId, r.id, ...r.history.map(old => old.id)]));
  let mine = [];
  let offline = false;
  if (document.documentElement.dataset.site !== 'public') try {
    const [results, state, readiness] = await Promise.all(['api/results', 'api/community', 'api/readiness']
      .map(u => fetch(u, {cache: 'no-store'}).then(r => { if (!r.ok) throw new Error(); return r.json(); })));
    if (!submit) ({renderSubmit: submit} = await import('./submit.js'));
    local = {community: state, githubReady: readiness.steps.find(s => s.id === 'github')?.state === 'ok'};
    mine = results.results.filter(i => i.evaluation && i.mode === 'run' && !sent.has(i.job_id)).map(fromLocal);
  } catch { local = null; offline = true; }
  const warning = $('load-warning');
  const messages = [];
  if (unavailable) messages.push('Не удалось загрузить результаты сообщества.');
  if (!resultCatalog) messages.push('Каталог недоступен. Не удалось сверить модели и инструменты.');
  if (offline) messages.push('Нет связи со стендом. Личные попытки недоступны.');
  warning.hidden = !messages.length;
  warning.textContent = messages.join(' ') + ' ';
  if (!warning.hidden) {
    const retry = node('button', 'Повторить', 'link-button');
    retry.onclick = () => { retry.disabled = true; load(); };
    warning.append(retry);
  }
  rows = [...community, ...mine];
  for (const id of chosen) if (!rows.some(r => r.id === id)) chosen.delete(id);
  fillFilter('f-agent', rows.map(r => r.agent), v => agents[v] || v);
  fillFilter('f-model', rows.map(r => r.model), v => v);
  fillFilter('f-harness', rows.map(r => r.harness), harnessName);
  fillLimitFilter(rows.map(r => r.limit));
  const saved = history.state?.board;
  if (saved) {
    history.replaceState(null, '');
    filterIds.forEach((id, i) => { $(id).value = saved.filters[i]; });
    sort = saved.sort;
    choosing = saved.choosing;
    for (const id of saved.chosen) if (rows.some(r => r.id === id)) chosen.add(id);
    $('mobile-sort').value = sort.key;
    $('toggle-filters').setAttribute('aria-expanded', saved.expanded);
  }
  render();
  if (saved) {
    window.scrollTo(0, saved.scroll);
    if (saved.pair) showComparison();
  }
}

if (typeof document !== 'undefined') {
  $('toggle-filters').onclick = event => {
    const button = event.currentTarget;
    button.setAttribute('aria-expanded', String(button.getAttribute('aria-expanded') !== 'true'));
  };
  $('reset').onclick = () => { for (const id of filterIds) $(id).value = ''; render(); };
  $('compare').onclick = () => {
    choosing = !choosing;
    chosen.clear();
    render();
  };
  $('clear-choice').onclick = () => { chosen.clear(); syncSelection(); };
  $('show-choice').onclick = showComparison;
  for (const id of filterIds) $(id).addEventListener('change', render);
  $('mobile-sort').addEventListener('change', () => {
    const key = $('mobile-sort').value;
    sort = {key, dir: key === 'solve' || key === 'tokens' || key === 'penalties' ? 1 : -1};
    render();
  });
  for (const th of document.querySelectorAll('.sort')) th.addEventListener('click', () => {
    sort = {key: th.dataset.key, dir: sort.key === th.dataset.key ? -sort.dir : (th.dataset.key === 'solve' || th.dataset.key === 'tokens' || th.dataset.key === 'penalties' ? 1 : -1)};
    $('mobile-sort').value = sort.key;
    render();
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted && history.state?.board) history.replaceState(null, '');
  });
  load();
}
