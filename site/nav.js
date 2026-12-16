// The public build sets its audience at export. Never probe local endpoints on GitHub Pages.
const nav = document.querySelector('nav.tabs');
const page = location.pathname.split('/').pop() || 'index.html';
const section = page === 'inputs.html' ? 'checks.html' : page;
const repository = 'https://github.com/zeegin/1c-agent-exam-benchmark';
const published = document.documentElement.dataset.site === 'public';

function link(href, text, cls = '') {
  const a = document.createElement('a');
  a.href = href;
  a.textContent = text;
  a.className = cls;
  if (href === section || (published && href === 'leaderboard.html')) a.setAttribute('aria-current', 'page');
  return a;
}

if (nav) {
  nav.setAttribute('aria-label', 'Разделы сайта');
  const brand = link('./', '1С Бенчмарк', 'brand');
  const mark = document.createElement('img');
  mark.src = document.querySelector('link[rel="icon"]').href;
  mark.alt = ''; mark.width = mark.height = 34;
  brand.prepend(mark);
  const items = document.createElement('div');
  items.className = 'nav-items';
  if (published) {
    items.append(link('leaderboard.html', 'Результаты'), link('#method', 'Методика'),
      link(repository, 'GitHub', 'external'));
  } else {
    items.append(link('index.html', 'Запуск'), link('results.html', 'Мои результаты'),
      link('leaderboard.html', 'Сравнение'), link('checks.html', 'Методика'));
  }
  nav.append(brand, items, published ? link(repository + '#readme', 'Как участвовать', 'btn primary')
    : link(repository, 'GitHub', 'external'));
}
