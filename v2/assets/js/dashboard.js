(() => {
  'use strict';
  const main = document.querySelector('#main');
  const status = document.querySelector('#data-status');
  const snapshot = window.PC_HOT_DATA;
  if (!snapshot || !Array.isArray(snapshot.articles)) {
    main.innerHTML = '<div class="card empty-state" role="alert">数据文件尚未生成。请运行 python v2/build_data.py 后重新打开页面。</div>';
    status.textContent = '数据不可用';
    return;
  }

  const articles = snapshot.articles;
  const latest = snapshot.latest_published_at ? new Date(snapshot.latest_published_at) : null;
  const format = new Intl.NumberFormat('zh-CN');
  const dateFormat = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  });
  const day = value => dateFormat.format(new Date(value));
  const escape = value => String(value ?? '').replace(/[&<>"']/g, char =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
  const count = value => format.format(value);
  const costArticles = articles.filter(article => article.cost_signal);
  const components = [
    ['CPU / 处理器', /\bCPU\b|处理器|\bRyzen\b|酷睿|\bCore Ultra\b/i],
    ['GPU / 显卡', /\bGPU\b|显卡|\bRTX\b|\bGeForce\b|\bRadeon\b/i],
    ['DRAM / 内存', /\bDRAM\b|内存|\bDDR[345]\b|\bLPDDR\w*\b/i],
    ['SSD / 存储', /\bSSD\b|固态硬盘|\bNAND\b|闪存/i],
    ['面板 / 显示', /面板|屏幕|\bLCD\b|\bOLED\b|display panel/i],
    ['电池', /电池|battery|batteries/i],
  ];

  function matchComponent(article, pattern) {
    return pattern.test([article.title, article.title_en, article.summary].join(' '));
  }

  function withinDays(article, days) {
    const start = latest && day(new Date(latest.getTime() - (days - 1) * 86400000));
    return start && day(article.published_at) >= start;
  }

  function tally(items, key) {
    const result = new Map();
    items.forEach(item => {
      const value = item[key];
      if (value) result.set(value, (result.get(value) || 0) + 1);
    });
    return [...result.entries()].sort((a, b) => b[1] - a[1]);
  }

  function safeLink(value) {
    try {
      const url = new URL(value);
      return ['http:', 'https:'].includes(url.protocol) ? escape(url.href) : '';
    } catch {
      return '';
    }
  }

  const $ = selector => document.querySelector(selector);
  const dialog = $('#detail');
  function preference(key, value) {
    try {
      if (value !== undefined) localStorage.setItem('pc-hot-v2-' + key, value);
      return localStorage.getItem('pc-hot-v2-' + key);
    } catch {
      return null;
    }
  }
  let english = preference('lang') === 'en';
  let dark = preference('theme') === 'dark';
  const t = (zh, en) => english ? en : zh;
  const modules = {
    'industry-overview': ['行业总览', 'Overview'],
    'news-center': ['资讯中心', 'News Center'],
    'cost-intelligence': ['成本情报', 'Cost Intelligence'],
    'oem-odm': ['OEM 与 ODM 情报', 'OEM & ODM'],
    'ai-pc': ['AI PC 与芯片', 'AI PC & Chips'],
    'market-insights': ['市场洞察', 'Market Insights'],
  };
  const labels = new Map([
    ['IT之家', 'IT Home'],
    ['零售促销', 'Retail deals'], ['评测选购', 'Reviews & guides'],
    ['成本价格', 'Cost & pricing'], ['综合', 'General'], ['产品发布', 'Product launches'],
    ['市场出货', 'Shipments'], ['AI与芯片', 'AI & chips'], ['OEM品牌', 'OEM brands'],
    ['ODM代工', 'ODM manufacturing'], ['未知来源', 'Unknown source'],
    ...components.map(([key], i) => [key, ['CPU', 'GPU', 'DRAM', 'SSD', 'Panels', 'Batteries'][i]]),
  ]);
  const label = key => escape(english ? labels.get(key) || key : key);
  const articleTitle = item => english && item.title_en || item.title;
  const summary = item => english && item.summary_en || item.summary;
  const articleIndex = new Map(articles.map((item, index) => [item, index]));
  const filters = {};
  let active;
  let page = 1;
  let period = 7;
  let selectedDate = '';
  const pageSize = 15;
  let matches = [];
  let reading = null;
  const hasReader = () => ['news-center','oem-odm','ai-pc'].includes(active);

  function theme() {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    $('#theme').textContent = dark ? t('☀ 浅色', '☀ Light') : t('☾ 深色', '☾ Dark');
  }

  function shell() {
    theme();
    document.documentElement.lang = t('zh-CN', 'en');
    $('#language').textContent = t('EN', '中文');
    $('.skip-link').textContent = t('跳到主要内容', 'Skip to content');
    $('.brand').setAttribute('aria-label', t('PC-HOT 首页', 'PC-HOT home'));
    $('.topbar__context').textContent = t('PC 行业情报中心', 'PC Industry Intelligence');
    $('.mainnav__toggle span').textContent = t('模块导航', 'Menu');
    $('.mainnav').setAttribute('aria-label', t('主导航', 'Main navigation'));
    document.querySelectorAll('[data-nav]').forEach(link => {
      link.textContent = t(...modules[link.dataset.nav]);
      const current = link.dataset.nav === active;
      link.classList.toggle('is-active', current);
      if (current) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    status.textContent = latest ? t('收录截至 ', 'Through ') + day(latest) + ' CST' : t('暂无数据', 'No data');
    $('.site-footer__inner').textContent = 'PC-HOT 2.0   ·   ' +
      t('公开报道快照，时间按北京时间统计。', 'Public news snapshot. Dates use Beijing time.');
  }

  function metadata(item) {
    return `<div class="meta">
      <span class="badge ${item.cost_signal ? 'badge--cost' : 'badge--primary'}">${label(item.category)}</span>
      <span>${label(item.source)}</span><time>${day(item.published_at)}</time>
      ${item.brand ? '<b>' + escape(item.brand) + '</b>' : ''}
      <span class="reported">${t('媒体报道', 'Reported')}</span></div>`;
  }

  function details(index) {
    const item = articles[index];
    const url = safeLink(item.link);
    dialog.innerHTML = `<form method="dialog" class="card__header">
      <strong>${t('资讯详情', 'Article details')}</strong>
      <button class="btn btn--secondary" autofocus aria-label="${t('关闭', 'Close')}">✕</button></form>
      <div class="detail-body">${metadata(item)}
      <h2 id="detail-title">${escape(articleTitle(item))}</h2>
      <p>${escape(summary(item) || t('暂无摘要', 'No summary available'))}</p>
      <div class="evidence"><strong>${t('可信度 · 媒体报道', 'Confidence · Reported')}</strong>
      <p>${t('内容来自公开媒体，尚待独立核实。价格、预测和传闻请查阅原文。', 'Public reporting pending independent verification. Check the source for pricing, forecasts and rumors.')}</p></div>
      ${url ? `<a class="btn btn--primary" href="${url}" target="_blank" rel="noopener noreferrer">${t('查看原文', 'Open source')} ↗</a>` : ''}
      </div>`;
    dialog.showModal();
    dialog.scrollTop = 0;
  }

  function list(items) {
    if (!items.length) return `<div class="empty-state">${t('暂无匹配的资讯', 'No matching articles')}</div>`;
    return items.map(item => `<article>
      ${metadata(item)}
      <button class="headline" data-story="${articleIndex.get(item)}">${escape(articleTitle(item))}</button>
      <p>${escape(summary(item))}</p></article>`).join('');
  }

  const clock = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  });

  function newsFeed(items, lead) {
    if (!items.length) return list(items);
    const byline = item => `<span class="wire-meta">${label(item.source)}
      <time datetime="${escape(item.published_at)}">${day(item.published_at)} ${clock.format(new Date(item.published_at))}</time></span>`;
    const title = item => `<button class="headline" data-story="${articleIndex.get(item)}">${escape(articleTitle(item))}</button>`;
    const hero = lead ? `<article class="wire-lead">
      <div class="wire-kicker">${t('重点关注','Spotlight')}　/　${label(lead.category)}</div>
      ${title(lead)}
      ${summary(lead) ? '<p>' + escape(summary(lead)) + '</p>' : ''}
      ${byline(lead)}</article>` : '';
    const rest = items.filter(item => item !== lead);
    return hero + rest.map(item => `<article class="wire-row">
        <span class="badge ${item.cost_signal ? 'badge--cost' : 'badge--primary'}">${label(item.category)}</span>
        <div>${title(item)}${byline(item)}</div>
        ${summary(item) ? `<details><summary aria-label="${t('展开或收起摘要','Toggle summary')} · ${escape(articleTitle(item))}"></summary>
          <p>${escape(summary(item))}</p></details>` : ''}
      </article>`).join('');
  }

  function reader(items) {
    if (!items.length) return list(items);
    if (!items.includes(reading)) reading = items[0];
    const pos = matches.indexOf(reading);
    const url = safeLink(reading.link);
    const choices = items.map(item => `<button class="choice" data-read="${articleIndex.get(item)}"
      aria-pressed="${item === reading}"><strong>${escape(articleTitle(item))}</strong>
      <span class="wire-meta">${label(item.source)} · ${day(item.published_at).slice(5)}
      ${clock.format(new Date(item.published_at))} · ${label(item.category)}</span></button>`).join('');
    return `<div class="reader"><div class="choices">${choices}</div>
      <section class="reading" tabindex="-1" aria-label="${t('新闻阅读区','Reading pane')}">
        ${active === 'ai-pc' && pos === 0 ? `<div class="wire-kicker">${t('重点关注','Spotlight')}</div>` : ''}
        ${metadata(reading)}
        <h2>${escape(articleTitle(reading))}</h2>
        <p>${escape(summary(reading) || t('暂无摘要，请查看原文。','No summary. See source.'))}</p>
        <div class="read-actions">
        ${url ? `<a class="btn btn--primary" href="${url}" target="_blank" rel="noopener noreferrer">${t('查看原文','Open source')} ↗</a>` : ''}
        <button class="btn btn--secondary" data-story="${articleIndex.get(reading)}">${t('详情','Details')}</button>
        </div>
        <div class="read-actions steps">
          <button data-step="-1" ${pos === 0 ? 'disabled' : ''}>← ${t('上一篇','Previous')}</button>
          <span>${pos + 1} / ${matches.length}</span>
          <button data-step="1" ${pos === matches.length - 1 ? 'disabled' : ''}>${t('下一篇','Next')} →</button>
        </div>
      </section></div>`;
  }

  function card(title, content, action = '') {
    return `<section class="card"><div class="card__header"><h2 class="card__title">${title}</h2>${action}</div>${content}</section>`;
  }

  function bars(entries, field) {
    const max = Math.max(1, ...entries.map(entry => entry[1]));
    return `<div class="bars">${entries.map(([key, total]) => `
      <button data-field="${field}" data-value="${escape(key)}">
        <span>${label(key)}</span><i><b style="width:${total / max * 100}%"></b></i>
        <strong>${count(total)}</strong></button>`).join('')}</div>`;
  }

  function trend(items) {
    if (!latest) return '';
    const counts = new Map();
    for (const item of items) {
      const date = day(item.published_at);
      counts.set(date, (counts.get(date) || 0) + 1);
    }
    const dates = Array.from({length: period}, (_, i) => day(latest.getTime() - (period - 1 - i) * 86400000));
    const max = Math.max(1, ...dates.map(date => counts.get(date) || 0));
    const controls = [7, 14, 30].map(n => `<button class="pill" data-period="${n}" aria-pressed="${period === n}">${n}${t('天','D')}</button>`).join('');
    const columns = dates.map((date, i) => {
      const value = counts.get(date) || 0;
      const caption = period === 7 || i % Math.ceil(period / 6) === 0;
      return `<button data-date="${date}" aria-pressed="${date === selectedDate}" aria-label="${date} · ${value}" title="${date} · ${value}">
        <span>${period === 7 ? value : ''}</span><i style="height:${value / max * 110}px;min-height:${value ? 2 : 0}px"></i>
        <small>${caption ? date.slice(5) : ''}</small></button>`;
    }).join('');
    return card(t('报道趋势', 'Coverage trend'),
      `<div class="plot">${columns}</div><div class="chart-note">${t('点击日期查看报道', 'Select a date to explore coverage')}</div>`,
      `<div class="period">${controls}</div>`);
  }

  function sectionItems() {
    switch (active) {
      case 'cost-intelligence': return costArticles;
      case 'oem-odm': return articles.filter(item => item.oem_topic ?? ['OEM品牌', 'ODM代工'].includes(item.category));
      case 'ai-pc': return articles.filter(item => item.chip_topic ?? (item.category === 'AI与芯片'));
      case 'market-insights': return articles.filter(item => item.category === '市场出货');
      default: return articles;
    }
  }

  function analytics(items, timeline = items) {
    const cost = active === 'cost-intelligence';
    const recent = items.filter(item => withinDays(item, 7));
    const componentCounts = cost ? components.map(([key, pattern]) =>
      [key, items.filter(item => matchComponent(item, pattern)).length]) : [];
    const metrics = [
      [t('收录报道', 'Articles'), items.length],
      [t('近 7 日报道', 'Last 7 days'), recent.length],
      [t('新闻来源', 'Sources'), tally(items, 'source').length],
      cost ? [t('跟踪部件', 'Components'), components.length] :
        [t('成本相关报道', 'Cost signals'), items.filter(item => item.cost_signal).length],
    ];
    const overview = active === 'industry-overview';
    const field = cost ? 'component' : overview ? 'category' : 'brand';
    const distribution = cost ? componentCounts : tally(items, field).slice(0, overview ? Infinity : 6);
    const title = cost ? t('部件报道量', 'Component mentions') :
      overview ? t('分类分布', 'Topics') : t('品牌报道量', 'Brand coverage');
    return `<div class="kpi-grid dashboard-kpis">${metrics.map(([name, value]) =>
      `<div class="kpi-card"><span>${name}</span><strong>${count(value)}</strong></div>`).join('')}</div>
      <div class="panels">${trend(timeline)}
      ${distribution.length ? card(title, bars(distribution, field)) : card(t('新闻来源', 'Sources'), bars(tally(items, 'source'), 'source'))}</div>`;
  }

  function select(field, name, options) {
    return `<select class="control" name="${field}" aria-label="${name}"><option value="">${name}</option>
      ${options.map(([key, text]) => `<option value="${escape(key)}" ${filters[field] === key ? 'selected' : ''}>${text}</option>`).join('')}</select>`;
  }

  function toolbar(items) {
    const dropdown = (key, name) => select(key, name, tally(items, key).map(([value]) => [value, label(value)]));
    const search = t('搜索标题、摘要或来源', 'Search titles, summaries or sources');
    return `<form id="filters" class="filter-bar">
      <input type="search" class="control" name="query" aria-label="${search}" placeholder="${search}" value="${escape(filters.query)}">
      ${active === 'cost-intelligence' ? select('component', t('全部部件','All components'), components.map(([key]) => [key, label(key)])) : dropdown('category', t('全部分类','All categories'))}
      ${dropdown('source', t('全部来源','All sources'))}
      ${dropdown('brand', t('全部品牌','All brands'))}
      ${select('days', t('全部时间','All dates'), [7,30,90].map(n => [String(n), t('近 '+n+' 日','Last '+n+' days')]))}
      ${selectedDate ? `<button type="button" class="pill" data-date="${selectedDate}">${selectedDate} ×</button>` : ''}
      <button type="reset" class="btn btn--ghost">${t('重置','Reset')}</button></form>`;
  }

  function results() {
    const query = (filters.query || '').trim().toLowerCase();
    const component = components.find(([key]) => key === filters.component);
    const timeline = sectionItems().filter(item => {
      if (filters.days && !withinDays(item, Number(filters.days))) return false;
      if (component && !matchComponent(item, component[1])) return false;
      if (['brand','category','source'].some(key => filters[key] && filters[key] !== item[key])) return false;
      return !query || [item.title, item.title_en, item.summary, item.summary_en, item.source, item.brand].join(' ').toLowerCase().includes(query);
    });
    const items = timeline.filter(item => !selectedDate || day(item.published_at) === selectedDate);
    if ($('#analytics')) $('#analytics').innerHTML = analytics(items, timeline);
    matches = items;
    const pages = Math.max(1, Math.ceil(items.length / pageSize));
    page = Math.min(pages, Math.max(1, page));
    $('#result-count').textContent = count(items.length) + t(' 条', ' articles');
    const news = active === 'ai-pc';
    let lead;
    if (news && items.length) {
      // Move the spotlight before slicing so it never repeats on later pages.
      const recent = items.filter(item => withinDays(item, 2));
      lead = recent.find(item => item.category === 'AI与芯片') ||
        items.find(item => item.category !== '零售促销') || items[0];
      items.splice(items.indexOf(lead), 1);
      items.unshift(lead);
    }
    const visible = items.slice((page - 1) * pageSize, page * pageSize);
    $('#results').innerHTML = hasReader() ? reader(visible) : newsFeed(visible);
    $('#page-number').textContent = page + ' / ' + pages;
    $('#previous').disabled = page === 1;
    $('#next').disabled = page === pages;
  }

  function render() {
    shell();
    main.dataset.module = active;
    const items = sectionItems();
    const overview = active === 'industry-overview';
    const title = t(...modules[active]);
    document.title = title + ' · PC-HOT 2.0';
    const note = active === 'cost-intelligence'
      ? t('标题同时涉及部件和价格或供需信号。零售促销单列，部件可重复计数。','Component pricing and supply headlines. Retail deals are separate. Components may overlap.')
      : t('公开媒体报道 · 北京时间', 'Public media coverage · Beijing time');
    main.innerHTML = `<div class="page-header dashboard-heading">
      <h1 class="page-header__title">${title}</h1><span>${note} · ${latest ? day(latest) : '—'}</span></div>`;
    if (overview) {
      const lead = items.find(item => item.cost_signal && withinDays(item, 2)) || items[0];
      const costs = costArticles.filter(item => item !== lead).slice(0, 3);
      const wire = items.filter(item => item !== lead && !costs.includes(item)).slice(0, 7);
      main.insertAdjacentHTML('beforeend', `<div class="panels feed">
        <div class="stack">${lead ? newsFeed([lead], lead) : ''}
        ${card(t('最新行业动态','Latest coverage'), newsFeed(wire), `<a href="#news-center">${t('全部资讯','All news')} →</a>`)}</div>
        <div class="stack">${card(t('成本动态','Cost watch'), list(costs), `<a href="#cost-intelligence">${t('查看全部','View all')} →</a>`)}
        ${card(t('品牌报道量','Brand coverage'), bars(tally(items, 'brand').slice(0, 8),'brand'))}</div></div>
        ${analytics(items)}`);
      return;
    }
    const charts = ['cost-intelligence','oem-odm','market-insights'].includes(active);
    main.insertAdjacentHTML('beforeend', toolbar(items) + (charts ? '<div id="analytics"></div>' : '') +
      card(hasReader() ? t('新闻阅读台','Reader') : t('最新快讯','Latest news'),
      `<div id="results"></div><div class="pager">
       <button class="btn btn--secondary" id="previous">${t('上一页','Previous')}</button>
       <span id="page-number"></span><button class="btn btn--secondary" id="next">${t('下一页','Next')}</button></div>`,
      '<span id="result-count" aria-live="polite"></span>'));
    results();
  }

  function reset() {
    reading = null;
    for (const key of Object.keys(filters)) delete filters[key];
    page = 1;
    selectedDate = '';
  }

  function route() {
    const name = location.hash.slice(1);
    if (name === 'main' && active) return;
    dialog.close();
    reset();
    active = Object.hasOwn(modules, name) ? name : 'industry-overview';
    render();
    window.scrollTo(0, 0);
  }

  main.addEventListener('input', event => {
    const {name, value} = event.target;
    filters[name] = value;
    reading = null;
    page = 1;
    if (name === 'days' && selectedDate) {
      selectedDate = '';
      render();
    } else results();
  });
  main.addEventListener('submit', event => event.preventDefault());
  main.addEventListener('reset', event => {
    event.preventDefault();
    reset();
    render();
  });
  main.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    const {story, period: range, field, value, date} = button.dataset;
    const {read, step} = button.dataset;
    if (read !== undefined || step) {
      const pos = step ? matches.indexOf(reading) + Number(step) : matches.indexOf(articles[Number(read)]);
      if (!matches[pos]) return;
      reading = matches[pos];
      page = Math.floor(pos / pageSize) + 1;
      results();
      const mobile = matchMedia('(max-width: 767px)').matches;
      const choice = $('.choice[aria-pressed=true]');
      const target = mobile ? $('.reading') : step ? $(`[data-step="${step}"]:not(:disabled)`) || choice : choice;
      target.focus({preventScroll:true});
      (mobile ? target : choice).scrollIntoView({block:'nearest'});
      return;
    }
    if (story !== undefined) return details(Number(story));
    if (range) {
      period = Number(range);
      selectedDate = '';
      page = 1;
      render();
      $(`[data-period="${period}"]`).focus({preventScroll:true});
      return;
    }
    if (field || date) {
      if (active === 'industry-overview') {
        reset();
        history.pushState(null, '', '#news-center');
        active = 'news-center';
      }
      reading = null;
      page = 1;
      if (field) filters[field] = filters[field] === value ? '' : value;
      if (date) selectedDate = selectedDate === date ? '' : date;
      render();
    } else if (button.id === 'previous' || button.id === 'next') {
      page += button.id === 'next' ? 1 : -1;
      results();
    } else return;
    $('#filters').scrollIntoView({block: 'start'});
  });
  dialog.addEventListener('click', event => {
    if (event.target === dialog && event.clientX < dialog.getBoundingClientRect().left) dialog.close();
  });
  $('#theme').onclick = () => {
    dark = !dark;
    preference('theme', dark ? 'dark' : 'light');
    theme();
  };
  $('#language').onclick = () => {
    english = !english;
    preference('lang', english ? 'en' : 'zh');
    render();
  };
  window.addEventListener('hashchange', route);
  route();
})();
