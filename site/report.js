import {estimateApiCost, API_PRICES} from './api-cost.js';
import {loadPenaltyMetadata} from './penalty-cards.js';
import {sourceEvidence, loadSourceContext} from './source-viewer.js';
import {catalogNotice, inconsistentConditions} from './result-catalog.js';
import {checkCount, comparisonReason, fromCommunity, fromLocal, reportURL, penaltyPoints, stale, scoreLabel, numeric, number, limitLabel} from './comparison.js';
import {num, points, chargeCount, plural, verdict, chargeGroups, explainCharge} from './report-data.js';

const $ = id => document.getElementById(id);
const node = (tag, text, cls) => { const n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n; };
const agents = {cursor: 'Cursor', codex: 'Codex', claude: 'Claude Code'};
const tokens = n => n == null ? '—' : n >= 1e6 ? number((n / 1e6).toFixed(1)) + ' млн' : n >= 1e3 ? Math.round(n / 1e3) + ' тыс.' : String(n);
const periodNames = {Year: 'год', Quarter: 'квартал', Month: 'месяц', Day: 'день', Second: 'секунда', Nonperiodical: 'непериодический', RecorderPosition: 'позиция регистратора'};
const readableReason = text => String(text).replace(/периодичность регистра (policies|specification) — (\w+), ожидается (\w+)/g,
  (_, role, actual, expected) => `периодичность регистра ${role === 'policies' ? 'учётной политики' : 'состава'} — ${periodNames[actual] || actual}, ожидается ${periodNames[expected] || expected}`);
const minutes = s => s == null ? '—' : `${Math.floor(Math.round(s) / 60)}:${String(Math.round(s) % 60).padStart(2, '0')}`;
const harnessName = h => !h || h === 'none' ? 'Без дополнений' : h;
const systems = {Darwin: 'macOS', Windows: 'Windows', Linux: 'Linux'};
const arch = a => ({amd64: 'x64', x86_64: 'x64', arm64: 'arm64', aarch64: 'arm64'})[String(a).toLowerCase()] || a;
const isolation = {'dedicated-host': 'без песочницы', macos: 'песочница macOS', bubblewrap: 'песочница Linux'};
const REGRADE = {grader_changed: r => 'Оценено прежней версией грейдера; изменились: ' + (r.files || []).join(', ') + '.',
  adapter_not_in_repository: () => 'Привязки адаптированы кодом, которого нет в репозитории.',
  original_submission_refused: () => 'Исходная сдача агента не прошла приёмку; оценены привязки без доказательства адаптера.'};
async function showLog(r) {
  const dialog = node('dialog', null, 'ask prompt-dialog log-dialog');
  const close = node('button', 'Закрыть', 'btn');
  close.addEventListener('click', () => { dialog.close(); dialog.remove(); });
  dialog.addEventListener('cancel', () => dialog.remove());
  const body = node('div', 'Загружаем…', 'log');
  dialog.append(node('h2', `Лог агента · ${r.model}`), body, close);
  document.body.append(dialog); dialog.showModal();
  try {
    const response = await fetch('api/results/log?id=' + encodeURIComponent(r.id), {cache: 'no-store'});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    body.replaceChildren(...data.steps.map(s => {
      if (s.kind === 'message') return node('p', s.text, 'log-message');
      const d = node('details', null, 'log-step');
      d.append(node('summary', (s.kind === 'command' ? '$ ' : '⚙ ') + s.text + (s.exit_code ? `  · код ${s.exit_code}` : '')));
      const out = [s.output, s.result].filter(Boolean).join('\n— ответ —\n');
      if (out) d.append(node('pre', out, 'review'));
      return d;
    }));
  } catch (error) { body.textContent = error.message || 'Лог недоступен'; }
}

function renderConditions(r, resultCatalog) {
  const conditions = $('environment');
  if (r.e.grade_ms != null) conditions.append(node('p', 'Независимая проверка заняла ' + minutes(r.e.grade_ms / 1000)));
  const demo = {present:'есть документы', missing:'нет документов', shared_only:'только общие документы', not_assessed:'не установлено'};
  for (const [section, state] of Object.entries(r.e.demo_sections || {})) {
    conditions.append(node('p', 'Демонстрация · ' + ({BU:'БУ', OU:'ОУ', PR:'ПР'}[section] || section) + ' · ' + (demo[state] || state)));
  }
  if (catalogNotice(r, resultCatalog)) conditions.append(node('p', catalogNotice(r, resultCatalog), 'catalog-explanation'));
  const mismatches = inconsistentConditions(r);
  if (mismatches.length) conditions.append(node('p', `Условия не совпадают в данных запуска и оценки: ${mismatches.join(', ')}. Проверьте исходный пакет.`, 'catalog-explanation'));
  const env = r.env || {}, hw = env.hardware || {};
  const list = node('dl', null, 'run-facts');
  for (const [label, value] of [['Модель', r.model], ['Агент', [agents[r.agent] || r.agent, r.agentVersion].filter(Boolean).join(' ')],
    ['Инструменты', harnessName(r.harness)], ['Лимит решения', limitLabel(r.limit)],
    ['Время решения', minutes(r.e.solve_seconds)], ['Автор', r.author.name || r.author.github], ['Источник оценки', r.local ? 'Локальная попытка' :
      ({repository_owner: 'Проверил владелец проекта', repository_owner_incomplete:'Частичная проверка владельцем',
        contributor_reported:'Оценка участника'})[r.verification] || r.verification],
    ['Режим рассуждения', r.effort], ['Изоляция', isolation[env.isolation] || env.isolation],
    ['Сеть', r.conditions?.network_profile || env.network_profile], ['Архитектура', arch(env.os?.architecture)],
    ['Потоки процессора', hw.logical_cpus], ['Платформа исходного замера', env.platform_version && '1С ' + env.platform_version],
    ['Версия 1С при проверке', r.e.platform], ['Компьютер', [systems[env.os?.system] || env.os?.system, hw.cpu, hw.ram_bytes && Math.round(hw.ram_bytes / 1073741824) + ' ГБ RAM'].filter(Boolean).join(' · ')],
    ['Токены', `новый вход ${tokens(r.tokens.fresh_input)}, кешированный вход ${tokens(r.tokens.cached_input)}, выход ${tokens(r.tokens.output)}`],
    ...(API_PRICES[r.model]?.cacheWrite ? [['Запись кеша', tokens(r.tokens.cache_creation_input)]] : []),
    ['Оценка API', estimateApiCost(r.model, r.tokens) == null ? 'Нет данных для расчёта' : `≈ $${number(estimateApiCost(r.model, r.tokens).toFixed(2))} · условный расчёт`]]) {
    const row = node('div');
    row.append(node('dt', label), node('dd', value == null || value === '' ? '—' : value));
    list.append(row);
  }
  conditions.append(list);
  const rate = API_PRICES[r.model];
  let explanation = 'Оценка по стандартным тарифам API на 27.10.2026. Это не счёт за подписку; длинный контекст, режим обработки и дополнительные услуги не учтены. ';
  if (rate?.cacheWrite) explanation += r.tokens.cache_creation_input == null
    ? 'Количество записанных в кеш токенов не сохранено: оценка не учитывает доплату за запись и может быть занижена. '
    : 'Запись кеша включена в новый вход и рассчитывается отдельно по тарифу на 5 минут; фактический срок хранения не подтверждён и может быть иным. ';
  if (r.model === 'grok-4.7-high') explanation += 'Для Grok High использован обычный тариф Grok 4.7, не Fast. ';
  const pricing = node('p', explanation, 'why');
  if (rate) {
    pricing.append(document.createTextNode(`Тариф за миллион токенов: вход $${rate.input}, чтение кеша $${rate.cached}, ${rate.cacheWrite ? `запись кеша (5 мин) $${rate.cacheWrite}, ` : ''}выход $${rate.output}. `));
    const pricingLink = node('a', `Тарифы ${rate.provider}`); pricingLink.href = rate.source; pricingLink.target = '_blank'; pricingLink.rel = 'noopener noreferrer'; pricing.append(pricingLink);
  }
  conditions.append(pricing);
  if (r.tools?.mcp_calls != null) conditions.append(node('p', `Вызовов MCP — ${r.tools.mcp_calls}, с ошибками — ${r.tools.failed_calls ?? '—'}.`, 'caption'));
  if (r.local) {
    const log = node('button', 'Журнал агента', 'btn small');
    log.onclick = () => showLog(r);
    $('local-actions').append(log);
  }
}

function renderVerification(r) {
  const verification = r.ownerVerification;
  if (verification) {
    const grader = verification.grader || {}, server = verification.server || {}, hw = server.hardware || {};
    const os = server.os || {};
    const review = node('details', null, 'raw');
    review.append(node('summary', verification.outcome === 'incomplete' ? 'Неполная проверка владельца' : 'Проверено владельцем репозитория'));
    review.append(node('p', `@${verification.operator?.github || "—"} · ${date(verification.completed_at) || 'Дата не указана'}`));
    if (verification.method === 'saved_platform_observations') review.append(node('p', 'Оценка пересчитана по сохранённым наблюдениям 1С. Исходное решение повторно не запускалось.', 'why'));
    if (verification.outcome === 'incomplete') review.append(node('p', 'Часть сценариев не завершилась; оценка неполная.', 'why'));
    review.append(node('p', `Грейдер: ${grader.profile || '—'} · коммит ${grader.commit || 'не указан'}${grader.working_tree_dirty ? ' (с локальными изменениями)' : ''}`));
    review.append(node('p', 'SHA-256 грейдера: ' + (grader.sha256 || '—'), 'why'));
    review.append(node('p', `Сервер: ${server.name || '—'} · ${os.system || '—'} ${os.release || ''} · ${os.architecture || ''}`));
    review.append(node('p', [hw.cpu, hw.logical_cpus && hw.logical_cpus + ' потоков', hw.ram_bytes && Math.round(hw.ram_bytes / 1073741824) + ' ГБ RAM'].filter(Boolean).join(' · ')));
    review.append(node('p', `Платформа перепроверки: 1С ${verification.platform_version || '—'} · ${isolation[server.isolation] || server.isolation || ''}`));
    review.append(node('p', 'Условия исходного запуска указаны в разделе «Условия». Отметка подтверждает перепроверку, а не успешное решение всех требований.', 'why'));
    $('verification').append(review);
  }
}

const published = document.documentElement.dataset.site === 'public';
const requested = new URLSearchParams(location.search);
const localId = requested.get('local');
const join = parts => parts.filter(Boolean).join(' · ');
const label = (n, words) => num(n) + ' ' + plural(n, ...words);
const signed = n => !numeric(n) ? '—' : Number(n) === 0 ? '0' : '−' + num(n);
const date = (value, long = false) => !value || !Number.isFinite(new Date(value).valueOf()) ? '' :
  new Date(value).toLocaleString('ru-RU', {timeZone:'Europe/Moscow', ...(long
    ? {day:'numeric', month:'long', year:'numeric'} : {day:'2-digit', month:'2-digit', year:'numeric', hour:'2-digit', minute:'2-digit'})});

function link(href, text) {
  const a = node('a', text);
  a.href = href;
  return a;
}

function download(url, text, sha) {
  const a = link(url, text);
  a.download = '';
  if (sha) a.title = 'SHA-256 ' + sha;
  return a;
}

function disclosure(title, content) {
  const box = node('details', null, 'raw');
  box.append(node('summary', title), content);
  return box;
}

async function get(path) {
  const res = await fetch(path, {cache:'no-store'});
  if (!res.ok) throw Error('Нет данных');
  return res.json();
}

async function findReport() {
  if (localId) {
    if (published) return;
    const {results} = await get('api/results');
    const item = results.find(item => item.job_id === localId && item.evaluation);
    if (item) {
      const current = fromLocal(item);
      return {current, entries:[current]};
    }
    return;
  }
  const id = requested.get('id');
  if (!id) return;
  const {results} = await get('community.json');
  const root = results.find(r => r.id === id || r.previous_evaluations?.some(old => old.id === id));
  if (!root) return;
  const latest = fromCommunity(root);
  const entries = [latest, ...latest.history];
  return {current:entries.find(r => r.id === id), entries};
}

function renderHeader(r, archived) {
  const e = r.e, summary = verdict(e);
  const model = (r.model || 'Модель не указана')
    .replace(/^claude-(\w+)-(\d+)-(\d+)$/, (_, family, a, b) => 'Claude ' + family[0].toUpperCase()+family.slice(1)+' '+a+'.'+b)
    .replace(/^(gpt|grok)-([\d.]+)-([a-z]+)$/, (_, brand, v, name) =>
      (brand === 'gpt' ? 'GPT-' : 'Grok ') + v + ' ' + name[0].toUpperCase()+name.slice(1));
  document.title = model + ' · Разбор попытки · 1С Бенчмарк';
  $('model').textContent = model;
  $('model').parentElement.dataset.model = r.model || '';
  const author = r.author.name || (r.author.github && '@' + r.author.github);
  const started = r.conditions?.started_at || (r.item?.mode === 'run' && r.item.started_unix * 1000);
  const seconds = Math.round(e.solve_seconds);
  const elapsed = numeric(e.solve_seconds) && [Math.floor(seconds/60)+' мин', seconds%60+' с'].join(' ');
  $('caption').textContent = join([agents[r.agent] || r.agent, author && 'Участник ' + author, date(started, true), elapsed]);
  const url = r.download || e.downloads?.find(d => d.url?.endsWith('solution.zip'))?.url;
  if (url) {
    $('download').href = url;
    $('download').hidden = false;
  }
  const status = archived ? 'Архивная оценка' : stale(r) ? 'Оценка устарела' : comparisonReason(r) || 'В рейтинге';
  $('status').textContent = status;
  $('status').parentElement.classList.toggle('current', !archived && !stale(r));
  const when = date(r.date, true);
  const context = [when && 'Проверка от ' + when.replace(/\.$/, '') + '.'];
  if (archived) context.push('Это предыдущая оценка. Последняя доступна в истории.');
  else if (stale(r)) context.push('Оценку нужно пересчитать. До пересчёта у попытки нет места в рейтинге.');
  else if (comparisonReason(r)) context.push('Место в рейтинге не присвоено.');
  else context.push('Попытку можно сравнивать в пределах её серии.');
  if (r.verification === 'contributor_reported') context.push('Оценку предоставил участник.');
  if (r.verification === 'repository_owner_incomplete') context.push('Владелец проекта не смог завершить проверку.');
  if (e.binding_compatibility) context.push('Для проверки потребовалась адаптация привязок объектов.');
  $('context').textContent = context.filter(Boolean).join(' ');
  $('verdict').textContent = summary.title;
  $('verdict-note').textContent = summary.note;
  const panel = $('points');
  if (summary.state) panel.parentElement.classList.add(summary.state);
  function term(value, caption, cls) {
    const part = node('div');
    part.append(node('b', num(value), cls), node('span', caption));
    return part;
  }
  if (summary.formula) {
    const count = e.charges?.length;
    panel.append(term(5, 'На старте'), node('i','−'), term(summary.total, count == null ? 'Снято' : chargeCount(count)), node('i','='));
  } else panel.classList.add('single');
  panel.append(term(summary.score, summary.final ? 'Балл из 5' : numeric(summary.score) ? 'Максимум' : 'Нет оценки','score'));
}

function addSource(body, c, r) {
  if (!r.sourceContext) return;
  const slot = node('div');
  body.append(slot);
  // Only request source context once the user opens a charge. Never attach a
  // snippet to a different charge just because it has the same rule number.
  const row = body.closest('details');
  async function load() {
    if (!row.open || !slot.isConnected || slot.hasChildNodes()) return;
    slot.textContent = 'Проверяем наличие исходников…';
    try {
      const data = await loadSourceContext(r.sourceContext);
      const entry = data.charges?.[c.index];
      if (!entry || entry.id !== c.item.id || entry.reason !== c.item.reason) throw Error();
      if (!entry.contexts?.length) {
        slot.remove();
        return;
      }
      const evidence = sourceEvidence(c.item,c.index,r.sourceContext);
      evidence.querySelector('summary').textContent = entry.contexts[0].kind === 'bsl' ? 'Показать фрагмент кода' : 'Показать свойство в конфигурации';
      slot.replaceChildren(evidence);
    } catch {
      const retry = node('button','Повторить','link-button');
      retry.onclick = () => { slot.replaceChildren(); load(); };
      slot.replaceChildren('Не удалось загрузить исходники. ',retry);
    }
  }
  row.addEventListener('toggle', load);
}

function renderCharge(c, r, meta) {
  const info = explainCharge(c,meta);
  const row = node('details', null, 'entry');
  row.id = 'charge-' + c.index;
  const summary = node('summary'), label = node('div');
  const filename = info.locations[0]?.split('/');
  const place = filename && join([filename[1], 'Строка '+filename.at(-1).split(':').at(-1)]);
  const caption = c.requirement ? 'Требование ' + c.requirement : place || info.caption || info.rule?.title || c.item.id;
  label.append(node('b', info.title));
  if (caption && caption !== info.title) label.append(node('small', caption));
  summary.append(label, node('strong',signed(c.item.points)));
  const body = node('div',null,'detail');
  row.append(summary,body);
  if (info.summary) body.append(node('p', info.summary));
  if (info.comparisons.length) {
    const table = node('table',null,'penalty-comparison');
    const header = table.createTHead().insertRow();
    for (const text of ['Объект','Период','Получено','Ожидалось']) header.append(node('th',text));
    const data = table.createTBody();
    for (const pair of info.comparisons) {
      const line = data.insertRow();
      for (const key of ['subject','period','actual','expected']) line.append(node('td',pair[key]));
    }
    body.append(table);
  }
  if (info.advice) {
    const advice = node('p');
    advice.append(node('em','Что проверить'),node('br'),info.advice);
    body.append(advice);
  }
  for (const [entry,section] of [[info.rule,'rules'],[info.requirement,'ticket']]) {
    if (!entry) continue;
    const ref = node('p',null,'caption');
    const text = join([entry.number,entry.title,entry.id]);
    ref.append(!published && entry.number ? link('checks.html#'+section+':'+encodeURIComponent(entry.id),text) : text);
    body.append(ref);
  }
  if (info.locations.length > 1) body.append(disclosure('Места в решении',node('pre',info.locations.join('\n'))));
  addSource(body,c,r);
  body.append(disclosure('Исходное сообщение проверки',node('pre',info.original)));
  return row;
}

function renderCharges(r, meta) {
  const e = r.e, total = penaltyPoints(e), {groups,consistent} = chargeGroups(e);
  $('n-charges').textContent = e.charges?.length ?? '—';
  $('loss-title').textContent = total == null ? 'Штрафы' : total === 0 ? 'Штрафов нет' : 'За что сняли ' + points(total);
  const intro = $('explain');
  if ($('n-checks').textContent) intro.append('Пройдено проверок — ', link('#checks', $('n-checks').textContent), '. ');
  if (!groups.length) {
    intro.append(total === 0 ? 'Отсутствие штрафов не подтверждает выполнение непроверенных требований.' : 'В протоколе нет расшифровки штрафов.');
    return;
  }
  if (!consistent) intro.append('Сумму по отдельным штрафам нельзя сверить с протоколом. Показаны сохранённые значения.');
  else if (groups.length === 2) {
    const [ticket, other] = groups;
    const why = ticket.items.length === 1 ? 'невыполненное требование' : 'невыполненные требования';
    const extra = other.implementation
      ? label(other.items.length, ['ошибку','ошибки','ошибок'])+' в коде и настройках 1С' : 'другие нарушения';
    intro.append('За '+why+' сняли '+points(ticket.total)+'. Ещё '+points(other.total)+' — за '+extra+'.');
  } else if (groups[0].items[0].requirement) intro.append('Все штрафы связаны с требованиями билета.');
  else intro.append('Проверки билета и штрафы учитываются отдельно.');
  for (const group of groups) {
    const heading = node('div', null, 'pair-row group');
    heading.append(node('b',group.label+' · '+group.items.length),node('span',signed(group.total)));
    $('charges').append(heading,...group.items.map(c => renderCharge(c,r,meta)));
  }
  const errors = [...document.querySelectorAll('#losses .entry')];
  const button = $('expand');
  button.hidden = errors.length < 2;
  const update = () => button.textContent = errors.every(el => el.open) ? 'Свернуть все ошибки' : 'Раскрыть все ошибки';
  button.onclick = () => {
    const open = !errors.every(el => el.open);
    errors.forEach(el => el.open = open);
    update();
  };
  errors.forEach(el => el.addEventListener('toggle',update));
  update();
}

function renderChecks(e, meta) {
  const rules = e.rules || [];
  const count = key => checkCount(e,key);
  const total = rules.length || Object.values(e.counts || {}).filter(numeric).reduce((a,b)=>a+Number(b),0);
  $('n-checks').textContent = total ? num(count('pass')) + ' из ' + num(total) : '';
  $('coverage').textContent = total ? join(['Пройдено — '+num(count('pass')), 'Не пройдено — '+num(count('fail')),
    'Недостаточно данных — '+num(count('inconclusive'))]) : 'В протоколе нет результатов проверок.';
  const box = $('requirements');
  if (total && !rules.length) box.append(node('p','Подробности отдельных проверок не сохранены.','caption'));
  if (e.observation_errors?.length) {
    const list = node('ul');
    for (const error of e.observation_errors) {
      if (error?.scenario && error.reason) list.append(node('li',join([error.scenario,error.reason])));
    }
    if (list.childElementCount) box.append(disclosure('Причины неполной проверки',list));
  }
  const names = {F:'Управляемые формы', G:'Интерфейс', OU:'Оперативный учёт', BU:'Бухгалтерский учёт', PR:'Периодические расчёты'};
  const sections = new Map(Object.entries(names).map(([id,title]) => [title,[]]));
  for (const rule of rules) {
    const key = names[String(rule.id).replace(/\d+$/,'')] || 'Другие требования';
    if (!sections.has(key)) sections.set(key,[]);
    sections.get(key).push(rule);
  }
  const charges = chargeGroups(e).groups.flatMap(g=>g.items);
  for (const [name,items] of sections) {
    if (!items.length) continue;
    const section = node('details',null,'entry'), header = node('summary'), body = node('div',null,'detail');
    const passed = items.filter(item=>item.verdict==='pass').length;
    section.open = passed !== items.length;
    header.append(node('b',name),node('strong',passed+' из '+items.length));
    for (const rule of items.sort((a,b)=>a.id.localeCompare(b.id))) {
      const row = node('div',null,'rule');
      const status = rule.verdict === 'pass' ? 'Выполнено' : rule.verdict === 'fail' ? 'Не пройдено' : 'Нет ответа';
      const title = meta.requirements?.[rule.id]?.title || 'Требование билета';
      row.append(node('span',rule.id),node('div',title),node('span',status,rule.verdict==='fail'?'bad':''));
      if (rule.reason) row.append(disclosure('Пояснение проверки',node('pre',readableReason(rule.reason))));
      const refs = charges.filter(c=>c.requirement===rule.id);
      if (refs.length) {
        const links = node('div',null,'refs');
        for (const ref of refs) links.append(link('#charge-'+ref.index, 'К штрафу '+signed(ref.item.points)));
        row.append(links);
      }
      body.append(row);
    }
    section.append(header,body);
    box.append(section);
  }
}

function renderHistory(r, entries) {
  $('n-history').textContent = entries.length;
  $('history-summary').textContent = (entries.length > 1 ?
    'Все оценки одной попытки, начиная с последней. ' : '') + 'Время московское.';
  for (const item of entries) {
    const rev = node('div',null,'rev' + (r === item ? ' selected' : ''));
    const stamp = node('div', date(item.date) || 'Дата не указана');
    const files = node('div',null,'files');
    if (r === item) stamp.append(node('small','Открытая оценка'));
    else files.append(link(reportURL(item),'Открыть разбор'));
    if (item.download) files.append(download(item.download,'Скачать архив',item.sha));
    const author = item.local ? 'Локальная проверка' :
      ({repository_owner:'Владелец проекта',repository_owner_incomplete:'Неполная проверка владельцем',
        contributor_reported:'Участник'})[item.verification] || 'Источник не указан';
    rev.append(stamp,node('div',author),node('b',scoreLabel(item.e)),files);
    $('revisions').append(rev);
  }
  renderVerification(r);
  const hashes = [['Попытка',r.runId], ['Оценка',r.id], ['SHA-256 архива',r.sha],
    ['SHA-256 оценки',r.e.evaluation_sha256], ['Версия проверки',r.revision]];
  $('hashes').textContent = hashes.filter(([,v])=>v).map(([k,v])=>k+'\n'+v).join('\n\n');
  if (stale(r)) {
    const reasons = r.regrade.map(x=>REGRADE[x.id]?.(x) || x.id);
    $('verification').append(disclosure('Почему нужен пересчёт',node('p',reasons.join(' '))));
  }
}

function navigation() {
  const nav = [...document.querySelectorAll('.tabs-row a')];
  const mark = () => {
    const bottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight-4;
    const current = bottom ? nav.at(-1) : nav.filter(a=>$(a.hash.slice(1)).getBoundingClientRect().top<=76).at(-1) || nav[0];
    for (const a of nav) {
      if (a === current) a.setAttribute('aria-current','location');
      else a.removeAttribute('aria-current');
    }
  };
  function jump(hash) {
    const target = $(hash.slice(1));
    if (!target) return;
    if (target.matches('details')) target.open = true;
    target.scrollIntoView();
    if (target.matches('details')) target.querySelector('summary')?.focus({preventScroll:true});
  }
  // Section links should not force the reader through every section on Back.
  document.addEventListener('click', event => {
    const a = event.target.closest('a[href^="#"]');
    if (!a || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    history.replaceState(null,'',a.hash);
    jump(a.hash);
  });
  window.addEventListener('scroll',mark,{passive:true});
  window.addEventListener('hashchange',()=>jump(location.hash));
  if (location.hash) jump(location.hash);
  mark();
}

function backLink() {
  const back = $('back');
  if (localId && !published) {
    back.href = 'results.html';
    back.querySelector('span').textContent = 'Мои результаты';
  }
  if (!document.referrer || history.length <= 1) return;
  const ref = new URL(document.referrer);
  if (ref.origin !== location.origin) return;
  const from = ref.pathname.split('/').pop();
  if (!['','index.html','leaderboard.html','results.html','report.html'].includes(from)) return;
  back.querySelector('span').textContent = from === 'report.html' ? 'К предыдущей оценке'
    : from === 'results.html' ? 'Мои результаты' : !published && (!from || from === 'index.html') ? 'К запуску' : 'К результатам';
  back.onclick = event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    history.back();
  };
}

async function start() {
  backLink();
  const [report,meta,catalog] = await Promise.all([findReport(),loadPenaltyMetadata(),get('result-catalog.json').catch(()=>null)]);
  if (!report) {
    $('loading').textContent = localId && published ? 'Личные результаты доступны только на локальном стенде.'
      : 'Оценка не найдена. Проверьте ссылку или выберите попытку в списке результатов.';
    return;
  }
  const {current:r,entries} = report;
  renderHeader(r,entries[0] !== r);
  renderChecks(r.e,meta);
  renderCharges(r,meta);
  renderConditions(r,catalog);
  renderHistory(r,entries);
  $('loading').hidden = true;
  document.querySelector('article').hidden = false;
  navigation();
}

start().catch(error => {
  console.error(error);
  const retry = node('button','Повторить','link-button');
  retry.onclick = () => location.reload();
  $('loading').replaceChildren('Не удалось открыть оценку. ',retry);
});
