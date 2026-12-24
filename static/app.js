// Copyright 2026 Joe Glenn
'use strict';
const $ = q => document.querySelector(q);
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`);
const short = id => id.split('/').pop();
const num = n => Number(n).toLocaleString('en-US');
const safe = u => /^https:\/\//.test(u || '') ? esc(u) : '';
const ext = (url, html, cls = '') => safe(url) ? `<a href="${safe(url)}" class="${cls}" target="_blank" rel="noopener">${html}</a>` : html;
const PAGES = {today: 'Today', discover: 'Discover', engines: 'Engines', stars: 'Stars', saved: 'Saved'};
const SHELVES = ['Try', 'Watch', 'Keep'];
const OUTCOMES = {kept: 'Kept it', works: 'Works, but not for me', failed: "Didn't work"};
const REACH = 'Check that the server is reachable.';
const MACHINES = {
  halo: {on: 'the Inference Provider', gb: 110, room: "the Inference Provider's 110 GB", none: 'Strix Halo engines', also: 'Others for Strix Halo', mention: 'Strix Halo', theme: '#0d1a1e', forum: ['https://www.reddit.com/r/StrixHalo/', 'Open r/StrixHalo']},
  cuda: {on: 'the 4090', gb: 16, room: "the card's 16 GB", none: 'Engines for your 4090', also: 'Engines', mention: 'RTX 40 cards', theme: '#0e0f11', forum: ['https://www.reddit.com/r/LocalLLaMA/', 'Open r/LocalLLaMA']}
};

let who = document.documentElement.dataset.machine, M = MACHINES[who];
let pg, day, days = [], starred, stars, cats = [], saved = [], hidden = [], results = [], settings, tests = {}, trouble = '';
const ui = {seg: 'repos', mine: true, cat: -1, lang: '', sort: 'at', show: 'all', find: '', lim: 30, shelf: '', fold: false, moving: '', all: {}};
const opened = new Set(), cards = {};

async function api(method, path, body) {
  const r = await fetch('/api/' + path, {method, keepalive: method !== 'GET', headers: body ? {'Content-Type': 'application/json'} : {}, body: body && JSON.stringify(body)});
  const got = await r.json();
  if (!r.ok) throw Object.assign(new Error(got.error), {status: r.status});
  return got;
}

// Dates arrive as YYYY-MM-DD and mean a calendar day, so they are read as local noon
const at = d => new Date(d + 'T12:00');
const nice = (d, o = {month: 'short', day: 'numeric'}) => at(d).toLocaleDateString('en-US', o);
const isoDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const daysAgo = n => isoDay(new Date(Date.now() - n * 864e5));
function ago(d) {
  const n = Math.round((at(past() ? day.date : isoDay()) - at(d)) / 864e5);
  return n < 1 ? 'today' : n < 2 ? 'yesterday' : n < 60 ? n + ' days ago' : n < 730 ? Math.round(n / 30.4) + ' months ago' : Math.floor(n / 365) + ' years ago';
}
const view = () => day.machines[who];
const past = () => day && days.length && day.date !== days[0];

const isSaved = (kind, id) => saved.find(s => s.kind === kind && s.id === id);
const resultOf = (kind, id) => results.find(r => r.kind === kind && r.id === id);
const isHidden = (kind, id) => hidden.some(h => h.kind === kind && h.id === id);
const ref = (kind, id) => `data-kind="${kind}" data-id="${esc(id)}"`;

function chart(a) {
  const max = Math.max(...a, 1), w = 100 / a.length;
  return `<svg class="chart" viewBox="0 0 100 40" preserveAspectRatio="none" role="img" aria-label="New stars per day over ${a.length} days">${a.map((v, i) => {
    const h = Math.max(.7, v / max * 40);
    return `<rect x="${i * w}" y="${40 - h}" width="${w * .74}" height="${h}" class="${i >= a.length - 7 ? 'g' : 'd'}"/>`;
  }).join('')}</svg>`;
}
function actions(kind, id, extra = '') {
  if (past() && kind !== 'star' && pg !== 'saved') return '';
  const s = isSaved(kind, id), r = ref(kind, id);
  return `<div class="act">${s ? `<div class="seg" role="group" aria-label="Shelf for ${esc(short(id))}">${SHELVES.map(x =>
    `<button data-do="shelf" data-v="${x}" ${r} aria-pressed="${s.shelf === x}">${x}</button>`).join('')}</div><button class="quiet" data-do="unsave" ${r}>Remove</button>`
    : `<button class="btn pri" data-do="save" ${r}>Save</button>${kind === 'repo' || kind === 'model' ? `<button class="quiet" data-do="hide" ${r}>Not for me</button>` : ''}`}${extra}</div>`;
}
const card = (kind, id, data) => { cards[kind + '|' + id] = data; };
const verdict = (cls, bold, rest) => `<p class="ver"><b class="${cls}">${esc(bold)}</b>${rest ? ` <span class="mut">· ${esc(rest)}</span>` : ''}</p>`;
const details = (id, html) => `<details data-id="${esc(id)}" ${opened.has(id) ? 'open' : ''}><summary>Details</summary><p class="s mut">${html}</p></details>`;
const tried = (kind, id) => {
  const r = resultOf(kind, id);
  return r ? `<p class="s"><b>You tried this:</b> ${lower(OUTCOMES[r.outcome])}${r.speed ? `, ${num(r.speed)} tokens per second` : ''}.</p>` : '';
};
const empty = t => `<p class="mut">${t}</p>`;
const lower = t => t.charAt(0).toLowerCase() + t.slice(1);
const count = (n, one) => `${num(n)} ${one}${n === 1 ? '' : 's'}`;

const fit = r => ({runs: ['yes', `Runs on ${M.on}`], likely: ['yes', `Likely runs on ${M.on}`], unclear: ['', 'Unclear'], no: ['nope', `Won't run on ${M.on}`]}[r.fit]);
const fitLine = r => verdict(...fit(r), r.why);
const pace = r => r.p7 < 10 ? 'up from almost nothing' : r.rate >= 1.2 ? `${r.rate.toFixed(1)} times the week before` : r.rate >= .95 ? 'holding steady' : 'slowing down';
function keepRepo(r) { card('repo', r.n, {name: short(r.n), by: r.n.split('/')[0], desc: r.desc, why: fit(r)[1] + '. ' + r.why, url: 'https://github.com/' + r.n}); }
function repo(r, graph = true) {
  keepRepo(r);
  return `<article class="row"><div class="top"><h3>${ext('https://github.com/' + r.n, esc(short(r.n)))}</h3><div class="num">+${num(r.d7)}<span class="s">this week</span></div></div>${fitLine(r)}${tried('repo', r.n)}${r.taste ? `<p class="s mut">Moved ${r.taste > 0 ? 'up because you save' : 'down because you hide'} repos like this (${esc(r.topic)}).</p>` : ''}
<p>${esc(r.desc) || 'No description.'}</p>${graph ? chart(r.days) : ''}${actions('repo', r.n)}${details(r.n, `By ${esc(r.n.split('/')[0])}. ${count(r.stars, 'star')}, ${pace(r)}. ${count(r.authors, 'contributor')} in the last four weeks${r.released ? `, released ${esc(r.tag)} ${ago(r.released)}` : ', no releases'}. Found on ${esc(r.seen_on)}.${r.trending ? ' On GitHub Trending now.' : ''}`)}</article>`;
}
const KIND = k => ({'text-generation': 'Text', 'image-text-to-text': 'Text and images'}[k] || (k ? k.charAt(0).toUpperCase() + k.slice(1).replaceAll('-', ' ') : 'Model'));
const speeds = m => (m.speeds || []).slice(0, 3).map(s => s.day ? `<b>${num(Math.round(s.speed))}</b> tokens per second in your test on ${nice(s.day)}`
  : `${ext(s.url, esc(s.engine) + ' reports')} <b>${num(Math.round(s.speed))}</b>${who === 'cuda' ? ' on ' + esc(s.card) : ''}`).join('. ');
const versus = v => v ? v.upgrade ? verdict('yes', 'Likely better than what you have', `beats every model on the Inference Provider in ${v.won} of ${v.of} shared tests`)
  : `<p class="s mut">Beats your best model in ${v.won} of ${v.of} shared ${v.of === 1 ? 'test' : 'tests'}.</p>` : '';
function model(m) {
  card('model', m.id, {name: short(m.id), by: m.by, desc: KIND(m.kind) + (m.size_gb ? `, ${m.size_gb} GB` : ''), why: m.why, url: 'https://huggingface.co/' + m.id});
  const size = m.size_gb ? `, ${m.size_gb} GB${m.quant && m.quant !== 'full' ? ' at ' + esc(m.quant) : ''}` : '';
  return `<article class="row"><h3>${ext('https://huggingface.co/' + m.id, esc(short(m.id)))}</h3>${m.fit === 'unclear' ? verdict('', 'Unclear', m.why) : verdict(m.fit === 'runs' ? 'yes' : 'nope', m.why, m.on_provider ? 'Already on the Inference Provider' : '')}${versus(m.versus)}${tried('model', m.id)}
<p>${esc(KIND(m.kind))}${size}</p>${m.speeds?.length ? `<p class="s">${speeds(m)}${m.speeds[0].day ? '' : ' tokens per second'}.</p>` : ''}${m.size_gb ? `<svg class="meter" viewBox="0 0 100 6" preserveAspectRatio="none" role="img" aria-label="${m.size_gb} GB of ${M.room}"><rect width="100" height="6" class="track"/><rect width="${Math.min(100, m.size_gb / M.gb * 100)}" height="6" class="${m.size_gb > M.gb && m.fit !== 'runs' ? 'over' : 'fit'}"/></svg>` : ''}
${actions('model', m.id)}${details(m.id, `${m.versus ? m.versus.tests.map(t => `${esc(t.test)}: ${t.score}, your best ${t.best} (${esc(short(t.by))}).`).join(' ') + ' Scores are mostly the makers\' own claims. ' : ''}By ${esc(m.by)}. ${m.licence ? `Licence: ${esc(m.licence)}. ` : ''}Added ${ago(m.added)}. ${m.versions > 1 ? `${m.versions} versions trending. ` : ''}Trend score ${num(m.trend)}.${m.size_gb ? ` The bar is its share of ${M.room}${m.size_gb > M.gb && who === 'cuda' ? '; the rest would sit in system memory' : ''}.` : ''}`)}</article>`;
}
function engine(e) {
  card('engine', e.name, {name: e.name, by: e.repo.split('/')[0], desc: e.summary, why: 'Version ' + e.version, url: 'https://github.com/' + e.repo});
  const you = {update: `Update ready. You have ${esc(e.installed)}`, current: e.name === 'llama.cpp' ? `On the Inference Provider: ${esc(e.installed)}` : 'Up to date on the Inference Provider', none: who === 'halo' ? 'Not on the Inference Provider' : ''}[e.status];
  return `<article class="row"><div class="top"><div><h3>${ext('https://github.com/' + e.repo, esc(e.name))}</h3><span class="s ${e.status === 'none' ? 'mut' : 'yes'}">${you}</span></div><div class="num pl">${esc(e.version)}<span class="s">${e.date ? ago(e.date) : ''}</span></div></div>${tried('engine', e.name)}
<p>${esc(e.summary) || 'No release notes.'}</p>${e.url ? `<p class="s">${ext(e.url, 'Read the release notes', 'mut')}</p>` : ''}${actions('engine', e.name)}</article>`;
}
function newModels(list) {
  const groups = {};
  // The makers' own models first; the list already runs newest to oldest
  [...list].sort((a, b) => b.official - a.official).forEach(a => (groups[a.engine] ??= []).push(a));
  return Object.entries(groups).map(([name, l]) => {
    const all = ui.all[name], more = l.length - 3;
    return `<div class="eng"><h3>${esc(name)}</h3><ul>${(all ? l : l.slice(0, 3)).map(a => `<li><div>${ext(a.url, esc(a.name))}<div class="s mut">${a.official ? 'From the makers' : 'Community'}${a.size_gb ? `, ${a.size_gb} GB` : ''}</div></div><span class="s mut">${ago(a.added || a.day)}</span></li>`).join('')}</ul>${more > 0 ? `<button class="link" data-do="all" data-v="${esc(name)}">${all ? 'Show fewer' : `Show ${more} more`}</button>` : ''}</div>`;
  }).join('');
}
function star(x) {
  card('star', x.n, {name: short(x.n), by: x.n.split('/')[0], desc: x.d, why: '', url: 'https://github.com/' + x.n});
  const where = x.k === null ? 'Not sorted yet' : esc(cats[x.k]) + (x.by === 'you' ? ' (you chose this)' : '');
  const move = ui.moving === x.n
    ? `<select class="move" data-move="${esc(x.n)}" aria-label="Move ${esc(short(x.n))} to">${x.k === null ? '<option value="" selected>Choose a category</option>' : ''}${cats.map((c, i) => `<option value="${i}" ${i === x.k ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select>`
    : `<button class="quiet" data-do="move" ${ref('star', x.n)}>Move to…</button>`;
  return `<article class="row"><div class="top"><div><h3>${ext('https://github.com/' + x.n, esc(short(x.n)))}</h3><span class="s mut">${esc(x.n.split('/')[0])}</span></div><div class="num pl">${x.s >= 1e4 ? Math.round(x.s / 1e3) + 'k' : x.s >= 1e3 ? (x.s / 1e3).toFixed(1) + 'k' : x.s}<span class="s">stars</span></div></div>
${x.d ? `<p>${esc(x.d)}</p>` : ''}${x.swap ? `<p class="s"><b class="yes">Possible replacement:</b> ${ext('https://github.com/' + x.swap.n, esc(short(x.swap.n)))}${stars.some(s => s.n === x.swap.n) ? ' (already starred)' : ''} <span class="mut">${esc(x.swap.d)}</span></p>` : ''}<div class="end"><p class="s mut">${where}${x.l ? ', ' + esc(x.l) : ''}. ${x.a ? '<span class="nope">Archived.</span> ' : ''}Updated ${ago(x.p)}. Starred in ${x.at.slice(0, 4)}.</p>${actions('star', x.n, move)}</div></article>`;
}

function stale(...names) {
  if (past()) return `<div class="note"><p>You're looking at ${nice(day.date)}.</p><button class="link" data-do="day" data-v="latest">Back to today</button></div>`;
  const label = {speeds: 'Speeds', repos: 'Repos', models: 'Models', engines: 'Engines', stars: 'Stars', spotted: 'New projects'};
  return names.filter(n => day?.sources[n]?.error).map(n => {
    const s = day.sources[n], ok = s.ok_at && isoDay(new Date(s.ok_at));
    return `<div class="note"><p class="s">${ok === day.date ? `${label[n]}: part of today's update didn't work.` : `${label[n]} couldn't be updated. ${ok ? 'Last updated ' + nice(ok) + '.' : 'Rising will try again tomorrow.'}`} <span class="mut">${esc(s.error)}</span></p></div>`;
  }).join('');
}
const shown = (kind, list, id) => list.filter(x => !isHidden(kind, x[id]));
function outcome(s) {
  const r = resultOf(s.kind, s.id), name = esc(short(s.id));
  return `<div class="pick"><select data-result ${ref(s.kind, s.id)} aria-label="How ${name} went"><option value="">Not tried yet</option>${Object.entries(OUTCOMES).map(([k, t]) => `<option value="${k}" ${r?.outcome === k ? 'selected' : ''}>${t}</option>`).join('')}</select>${r && s.kind !== 'star' ? `<input data-speed ${ref(s.kind, s.id)} type="number" inputmode="decimal" min="0.1" step="any" aria-label="Tokens per second for ${name}" placeholder="Tokens per second" value="${r.speed ?? ''}">` : ''}</div>`;
}
const more = (n, total) => total > n ? `<div class="act"><button class="btn" data-do="more">Show more (${num(total - n)} left)</button></div>` : '';

const VIEW = {
  today() {
    const t = view().today, l = t.lead;
    if (l) keepRepo(l);
    const go = {update: 'engines', model: 'engines', stars: 'stars'};
    const news = t.changed.map(c => {
      const inner = `<b>${esc(c.title)}</b><span class="mut">${esc(c.text)}</span>`;
      return go[c.kind] ? `<button class="news" data-pg="${go[c.kind]}" ${c.kind === 'stars' ? 'data-show="new"' : ''}>${inner}</button>` : ext(c.url, inner, 'news');
    }).join('');
    return `${stale('repos')}<div class="two"><div class="big">${l ? `<h1>${esc(l.headline)}</h1>${fitLine(l)}<p>${esc(l.desc) || 'No description.'}</p>${actions('repo', l.n, ext('https://github.com/' + l.n, 'GitHub', 'quiet'))}${chart(l.days)}<p class="s mut">New stars per day. The bright bars are the last 7 days.</p>`
      : `<h1>No standout repo today</h1><p class="mut">Nothing new both grew fast and looks likely to run on ${M.on}.</p>`}</div>
<div><section><div class="sh"><h2>What changed</h2></div>${news || empty('Nothing new since yesterday.')}</section></div></div>
${t.runners.length ? `<section><div class="sh"><h2>Also worth a look</h2><button class="link" data-pg="discover">See all</button></div><div class="grid">${shown('repo', t.runners, 'n').map(r => repo(r, false)).join('')}</div></section>` : ''}`;
  },
  discover() {
    const d = view().discover, repos = ui.seg === 'repos';
    const all = repos ? shown('repo', d.repos, 'n') : shown('model', d.models, 'id');
    const list = ui.mine ? all.filter(x => x.fit !== 'no' && !x.on_provider) : all;
    return `${repos ? stale('repos') : stale('models', 'speeds')}<h1>${repos ? 'Repos gaining ground' : 'Models people are trying'}</h1><div class="chips">
${[['repos', 'Repos'], ['models', 'Models']].map(a => `<button data-do="seg" data-v="${a[0]}" aria-pressed="${ui.seg === a[0]}">${a[1]}</button>`).join('')}<button data-do="mine" aria-pressed="${ui.mine}">Could run on ${M.on}</button></div>
<div class="grid">${list.slice(0, ui.lim).map(x => repos ? repo(x) : model(x)).join('') || empty(all.length ? `Nothing new could run on ${M.on}. Turn off the filter to see the rest.` : 'Nothing here yet. Rising collects every morning at 6.')}</div>${more(ui.lim, list.length)}
${repos && d.left_out.length ? `<section><div class="sh"><h2>Left out this week</h2></div>${d.left_out.map(r => `<div class="news"><b>${ext('https://github.com/' + r.n, esc(short(r.n)))}</b><span class="mut">${esc(r.why)}</span></div>`).join('')}</section>` : ''}`;
  },
  engines() {
    const e = view().engines, on = e.engines.filter(x => x.status !== 'none'), off = e.engines.filter(x => x.status === 'none');
    const up = e.engines.filter(x => x.status === 'update').map(x => x.name);
    const title = up.length ? `${up.join(' and ')} ${up.length > 1 ? 'have updates' : 'has an update'}` : on.length ? 'Your engines are up to date' : M.none;
    return `${stale('engines', 'spotted')}<h1>${esc(title)}</h1>
<section><div class="sh"><h2>New models</h2></div>${newModels(e.additions) || empty("No engine has added a model in the last 30 days.")}</section>
${on.length ? `<section><div class="sh"><h2>On the Inference Provider</h2></div><div class="grid">${on.map(engine).join('')}</div></section>` : ''}
${off.length ? `<section><div class="sh"><h2>${on.length ? M.also : 'Engines'}</h2></div><div class="grid">${off.map(engine).join('')}</div></section>` : ''}
${e.spotted.length ? `<section><div class="sh"><h2>Newly spotted</h2></div><p class="s mut">Unverified. These mention ${M.mention}, but nobody has checked them.</p><div class="grid">${e.spotted.map(s => {
      card('engine', s.repo, {name: short(s.repo), by: s.repo.split('/')[0], desc: s.desc, why: 'Unverified', url: 'https://github.com/' + s.repo});
      return `<article class="row"><div class="top"><h3>${ext('https://github.com/' + s.repo, esc(short(s.repo)))}</h3>${s.stars ? `<div class="num pl">${num(s.stars)}<span class="s">stars</span></div>` : ''}</div><p>${esc(s.desc) || 'No description.'}</p>${actions('engine', s.repo)}</article>`;
    }).join('')}</div></section>` : ''}<section><p>${ext(...M.forum)}</p></section>`;
  },
  stars() {
    if (!starred) return '<h1>Stars aren\'t set up</h1><p class="mut">Set GITHUB_LOGIN to a GitHub user name in the server\'s settings and restart Rising. Everything else works without it.</p>';
    const words = ui.find.toLowerCase().split(/\s+/).filter(Boolean), month = daysAgo(30), year = daysAgo(365);
    const base = stars.filter(x => ({all: true, new: x.r[1] >= month, old: x.p < year, arch: x.a, swap: x.swap})[ui.show] && (!ui.lang || x.l === ui.lang)
      && words.every(w => `${x.n} ${x.d} ${x.t.join(' ')}`.toLowerCase().includes(w)));
    const by = {at: (a, b) => b.at.localeCompare(a.at), s: (a, b) => b.s - a.s, sl: (a, b) => a.s - b.s, c: (a, b) => b.c.localeCompare(a.c), co: (a, b) => a.c.localeCompare(b.c), p: (a, b) => b.p.localeCompare(a.p)};
    const list = base.filter(x => ui.cat < 0 || x.k === ui.cat).sort(by[ui.sort]);
    const cs = cats.map((c, i) => [i, c, base.filter(x => x.k === i).length]), langs = {};
    stars.forEach(x => { if (x.l) langs[x.l] = (langs[x.l] || 0) + 1; });
    const opts = (o, v) => o.map(a => `<option value="${esc(a[0])}" ${String(a[0]) === String(v) ? 'selected' : ''}>${esc(a[1])}</option>`).join('');
    const side = [[-1, 'All', base.length], ...cs].map(c => `<button data-do="cat" data-v="${c[0]}" aria-pressed="${ui.cat === c[0]}"><span>${esc(c[1])}</span><span>${c[2]}</span></button>`).join('');
    const on = (ui.show !== 'all') + (ui.lang !== '') + (ui.sort !== 'at'), f = ui.fold ? '' : 'fold';
    return `<h1>Your ${num(stars.length)} stars, sorted</h1><div class="lib"><div class="side" role="group" aria-label="Category">${side}</div><div><div class="tools">
<input id="q" type="search" aria-label="Search your stars" placeholder="Search your stars" value="${esc(ui.find)}">
<select id="ca" aria-label="Category">${opts([[-1, `All categories (${base.length})`], ...cs.map(c => [c[0], `${c[1]} (${c[2]})`])], ui.cat)}</select>
<button class="btn more" data-do="fold" aria-expanded="${ui.fold}">Sort and filter${on ? ` (${on})` : ''}</button>
<select id="so" class="${f}" aria-label="Sort">${opts([['at', 'Recently starred'], ['s', 'Most stars'], ['sl', 'Fewest stars'], ['c', 'Newest repo'], ['co', 'Oldest repo'], ['p', 'Recently updated']], ui.sort)}</select>
<select id="sh" class="${f}" aria-label="Status">${opts([['all', 'Any status'], ['new', 'Released this month'], ['old', 'Quiet for a year'], ['arch', 'Archived'], ['swap', 'Has a replacement']], ui.show)}</select>
<select id="la" class="${f}" aria-label="Language">${opts([['', 'Any language'], ...Object.entries(langs).sort((a, b) => b[1] - a[1]).map(a => [a[0], `${a[0]} (${a[1]})`])], ui.lang)}</select></div>
${on || ui.find || ui.cat >= 0 ? `<div class="act"><span class="s mut">${count(list.length, 'repo')}</span><button class="link" data-do="clear">Clear filters</button></div>` : ''}
${list.slice(0, ui.lim).map(star).join('') || empty(stars.length ? 'No stars match. Try clearing the filters.' : 'Your stars will appear after the first morning update.')}${more(ui.lim, list.length)}</div></div>`;
  },
  saved() {
    const n = s => saved.filter(x => x.shelf === s).length, label = {repo: 'Repo', model: 'Model', engine: 'Engine', star: 'From your stars'};
    const list = saved.filter(s => !ui.shelf || s.shelf === ui.shelf).sort((a, b) => SHELVES.indexOf(a.shelf) - SHELVES.indexOf(b.shelf));
    const chips = [['', `All ${saved.length}`], ...SHELVES.map(s => [s, `${s} ${n(s)}`]), ...(results.length ? [['Tried', `Tried ${results.length}`]] : []), ...(hidden.length ? [['Hidden', `Hidden ${hidden.length}`]] : [])];
    const why = {Try: 'If the optional Hermes job is set up, it messages you a safe way to test each of these.', Watch: 'Rising notes when these have a release or an engine adds support, and the optional Hermes job messages you.', Keep: 'Just remembered.'}[ui.shelf];
    const site = r => (r.kind === 'model' ? 'https://huggingface.co/' : 'https://github.com/') + r.id;
    const body = ui.shelf === 'Tried' ? results.map(r => `<article class="row"><h3>${r.id.includes('/') ? ext(site(r), esc(short(r.id))) : esc(r.id)}</h3><span class="s mut">${label[r.kind]}, ${ago(isoDay(new Date(r.at)))}</span>${tried(r.kind, r.id)}</article>`).join('')
      : ui.shelf === 'Hidden' ? hidden.map(h => `<article class="row"><div class="top"><div><h3>${esc(short(h.id))}</h3><span class="s mut">${label[h.kind]} by ${esc(h.id.split('/')[0])}</span></div><button class="btn" data-do="unhide" ${ref(h.kind, h.id)}>Show again</button></div></article>`).join('')
      : list.map(s => {
        card(s.kind, s.id, s.data);
        return `<article class="row"><h3>${ext(s.data.url, esc(s.data.name || short(s.id)))}</h3><span class="s mut">${label[s.kind]}${s.data.by ? ' by ' + esc(s.data.by) : ''}, saved ${ago(isoDay(new Date(s.saved_at)))}</span>${s.data.why ? `<p class="s">${esc(s.data.why)}</p>` : ''}<p>${esc(s.data.desc)}</p>
<textarea rows="1" data-note ${ref(s.kind, s.id)} aria-label="Note about ${esc(short(s.id))}" placeholder="Add a note">${esc(s.note)}</textarea>${outcome(s)}${actions(s.kind, s.id)}</article>`;
      }).join('');
    return `<h1>Saved for later</h1><div class="chips">${chips.map(c => `<button data-do="shelfview" data-v="${c[0]}" aria-pressed="${ui.shelf === c[0]}">${c[1]}</button>`).join('')}</div>${why ? `<p class="s mut">${why}</p>` : ''}
${body || empty(saved.length ? 'Nothing on this shelf.' : 'Nothing saved yet. Tap Save on anything you want to come back to.')}`;
  },
  settings() {
    if (!settings) return '<h1>Settings</h1><p class="mut">Asking the Inference Provider which models it has…</p>';
    const off = !settings.provider_reachable, pick = (key, title, text) => {
      const now = settings[key], list = settings.models.includes(now) ? settings.models : [now, ...settings.models], t = tests[key];
      return `<section><label for="${key}">${title}</label><p class="s mut">${text}</p><div class="pick"><select id="${key}" ${off ? 'disabled' : ''}>${list.map(m => m ? `<option ${m === now ? 'selected' : ''}>${esc(m)}</option>` : '<option value="" selected disabled>Choose a model</option>').join('')}</select>
<button class="btn" data-do="test" data-v="${key}" ${off || !now || t?.busy ? 'disabled' : ''}>${t?.busy ? 'Testing…' : 'Test'}</button></div>${now ? '' : '<p class="s">No model is chosen, so this work is skipped until you pick one.</p>'}${t && !t.busy ? `<p class="s">${t.ok ? `<span class="yes">Works, ${t.seconds} seconds.</span>` : '<span class="nope">That didn\'t work.</span>'} <span class="mut">${esc(t.text)}</span></p>` : ''}</section>`;
    };
    return `<h1>Settings</h1><div class="set">${off ? '<div class="note"><p>The Inference Provider isn\'t answering, or INFERENCE_URL isn\'t set, so its models can\'t be changed right now. Everything else still works.</p></div>' : ''}
${pick('summary_model', 'Model for summaries', 'Sums up engine releases, describes repos that have no description, and translates to English. A change applies to new ones.')}
${pick('category_model', 'Model for categories', 'Sorts new stars into categories each morning. A test can take a minute if the Inference Provider has to load the model.')}
<section><h2>Sort my stars again</h2><p class="s mut">Uses the categories model on every star. Any you moved yourself stay where you put them.</p><div class="act"><button class="btn" data-do="resort" ${off || !settings.category_model || settings.sorting ? 'disabled' : ''}>${settings.sorting ? 'Sorting…' : 'Sort again'}</button></div></section></div>`;
  }
};

function draw() {
  const a = document.activeElement, focus = a && a !== document.body && (a.id ? '#' + CSS.escape(a.id)
    : a.dataset.id ? `[data-id="${CSS.escape(a.dataset.id)}"]${a.dataset.do ? `[data-do="${a.dataset.do}"]` : ''}${a.dataset.v ? `[data-v="${a.dataset.v}"]` : ''}` : a.dataset.do ? `[data-do="${a.dataset.do}"]${a.dataset.v ? `[data-v="${CSS.escape(a.dataset.v)}"]` : ''}` : '');
  const near = a?.dataset?.id;
  $('nav').innerHTML = Object.entries(PAGES).map(([i, l]) => `<button data-pg="${i}" ${pg === i ? 'aria-current="page"' : ''}>${l}</button>`).join('');
  document.querySelectorAll('.swap button').forEach(b => b.setAttribute('aria-pressed', b.dataset.v === who));
  $('.gear').toggleAttribute('aria-current', pg === 'settings');
  $('#day').hidden = !day;
  if (day) $('#day').textContent = nice(day.date, {weekday: 'short', month: 'short', day: 'numeric'}) + ' ▾';
  $('#hist').innerHTML = `<p class="s mut">Look back up to 14 days</p><div class="days">${days.map(d => `<button data-do="day" data-v="${d}" aria-pressed="${day?.date === d}">${nice(d)}</button>`).join('')}</div>`;
  const y = scrollY, needsDay = ['today', 'discover', 'engines'].includes(pg);
  $('#m').innerHTML = trouble ? `<h1>Rising can't be reached</h1><p class="mut">${esc(trouble)}</p><div class="act"><button class="btn pri" data-do="retry">Try again</button></div>`
    : needsDay && !day ? '<h1>The first update is still running</h1><p class="mut">It takes a few minutes. After that, Rising updates every morning at 6.</p><div class="act"><button class="btn pri" data-do="retry">Check again</button></div>' : VIEW[pg]();
  document.title = (PAGES[pg] || 'Settings') + ' · Rising';
  scrollTo(0, y);
  if (focus) (document.querySelector(focus) || (near && document.querySelector(`button[data-id="${CSS.escape(near)}"]`)))?.focus({preventScroll: true});
}

let toastTimer;
function toast(text, undo) {
  clearTimeout(toastTimer);
  $('#toast').innerHTML = `<div><span>${esc(text)}</span>${undo ? '<button>Undo</button>' : ''}</div>`;
  const close = () => { $('#toast').innerHTML = ''; };
  if (undo) $('#toast button').onclick = () => { close(); undo(); };
  toastTimer = setTimeout(close, 6000);
}
// Show the change at once, then put it back if the server didn't accept it
async function change(apply, revert, ...call) {
  apply(); draw();
  try { await api(...call); return true; } catch (e) {
    revert(); draw(); toast(e.status ? e.message : `Couldn't save. ${REACH}`);
    return false;
  }
}

async function load(quiet) {
  if (!quiet) trouble = '';
  try {
    const [d, list, st, sv] = await Promise.all([api('GET', 'day/latest').catch(e => { if (e.status === 404) return null; throw e; }), api('GET', 'days'), api('GET', 'stars'), api('GET', 'saved')]);
    if (quiet && saved.some(s => s.sent !== s.note)) return; // you started typing while this loaded
    trouble = '';
    day = d; days = list; stars = st.stars; starred = st.login; cats = st.categories; saved = sv.saved.map(s => ({...s, sent: s.note})); hidden = sv.hidden; results = sv.results;
  } catch (e) {
    if (quiet) return; // keep what's on screen; the next tap will say so
    trouble = e.status ? e.message : REACH;
  }
  draw();
}
async function loadSettings() {
  try { settings = await api('GET', 'settings'); } catch { settings = {summary_model: '', category_model: '', models: [], provider_reachable: false, sorting: false}; }
  if (pg === 'settings') draw();
  if (settings.sorting) setTimeout(async () => {
    await loadSettings();
    if (!settings.sorting) { await load(); toast('Your stars are sorted.'); }
  }, 3000);
}
const fromHash = () => { const h = location.hash.slice(1); return PAGES[h] || h === 'settings' ? h : 'today'; };
function show(page, y = 0) {
  pg = page; ui.lim = Math.max(30, history.state?.lim || 0); ui.moving = '';
  if (pg === 'settings') { settings = undefined; tests = {}; loadSettings(); }
  draw(); scrollTo(0, y);
}
const remember = () => history.replaceState({y: scrollY, lim: ui.lim}, '');

const DO = {
  machine(d) {
    if (d.v === who) return;
    who = d.v; M = MACHINES[who]; ui.lim = 30;
    localStorage.setItem('machine', who);
    document.documentElement.dataset.machine = who;
    $('meta[name=theme-color]').content = M.theme;
    draw(); scrollTo(0, 0);
  },
  save(d) {
    const s = {kind: d.kind, id: d.id, shelf: 'Keep', note: '', sent: '', data: cards[d.kind + '|' + d.id], saved_at: new Date().toISOString()};
    change(() => saved.unshift(s), () => { saved = saved.filter(x => x !== s); }, 'POST', 'save', {kind: s.kind, id: s.id, data: s.data});
  },
  shelf(d) {
    const s = isSaved(d.kind, d.id), old = s.shelf;
    change(() => { s.shelf = d.v; }, () => { s.shelf = old; }, 'PATCH', 'save', {kind: d.kind, id: d.id, shelf: d.v});
  },
  async unsave(d) {
    const s = isSaved(d.kind, d.id), i = saved.indexOf(s), key = {kind: d.kind, id: d.id}, back = () => saved.splice(i, 0, s);
    if (await change(() => saved.splice(i, 1), back, 'DELETE', 'save', key)) toast(`Removed ${short(d.id)}.`, () =>
      change(back, () => { saved = saved.filter(x => x !== s); }, 'POST', 'save', {...key, data: s.data, shelf: s.shelf, note: s.note}));
  },
  async hide(d) {
    const h = {kind: d.kind, id: d.id}, add = () => hidden.push(h), drop = () => { hidden = hidden.filter(x => x !== h); };
    if (await change(add, drop, 'POST', 'hide', h)) toast(`Hidden ${short(d.id)}.`, () => change(drop, add, 'DELETE', 'hide', h));
  },
  unhide(d) {
    const old = hidden, h = {kind: d.kind, id: d.id};
    change(() => { hidden = hidden.filter(x => !(x.kind === d.kind && x.id === d.id)); if (!hidden.length) ui.shelf = ''; }, () => { hidden = old; }, 'DELETE', 'hide', h);
  },
  move(d) { ui.moving = d.id; draw(); document.querySelector('.move').focus({preventScroll: true}); },
  seg(d) { ui.seg = d.v; ui.lim = 30; draw(); },
  mine() { ui.mine = !ui.mine; draw(); },
  cat(d) { ui.cat = +d.v; ui.lim = 30; draw(); },
  fold() { ui.fold = !ui.fold; draw(); },
  clear() { Object.assign(ui, {cat: -1, lang: '', sort: 'at', show: 'all', find: '', lim: 30}); draw(); },
  more() { ui.lim += 30; draw(); },
  all(d) { ui.all[d.v] = !ui.all[d.v]; draw(); },
  shelfview(d) { ui.shelf = d.v; draw(); },
  retry() { load(); },
  async day(d) {
    try { day = await api('GET', 'day/' + d.v); } catch (e) { return toast(e.status ? e.message : `Couldn't open that day. ${REACH}`); }
    $('#hist').hidden = true; $('#day').setAttribute('aria-expanded', false);
    if (!['today', 'discover', 'engines'].includes(pg)) { remember(); history.pushState(null, '', '#today'); pg = 'today'; }
    draw(); scrollTo(0, 0);
  },
  async test(d) {
    tests[d.v] = {busy: true}; draw();
    try { tests[d.v] = await api('POST', 'settings/test', {model: settings[d.v]}); } catch (e) { tests[d.v] = {ok: false, text: e.status ? e.message : REACH}; }
    if (pg === 'settings') draw();
  },
  async resort() {
    try { await api('POST', 'settings/resort', {}); } catch (e) { return toast(e.status ? e.message : `Couldn't start. ${REACH}`); }
    settings.sorting = true; draw(); loadSettings();
  }
};

document.addEventListener('click', e => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.id === 'day') { const h = $('#hist'); h.hidden = !h.hidden; b.setAttribute('aria-expanded', !h.hidden); return; }
  if (b.dataset.pg) {
    if (b.dataset.show) Object.assign(ui, {cat: -1, lang: '', find: '', show: b.dataset.show});
    remember();
    if (b.dataset.pg !== pg) history.pushState(null, '', '#' + b.dataset.pg);
    show(b.dataset.pg);
  } else DO[b.dataset.do]?.(b.dataset);
});
document.addEventListener('change', async e => {
  const t = e.target, key = {ca: 'cat', so: 'sort', sh: 'show', la: 'lang'}[t.id];
  if (key) { ui[key] = key === 'cat' ? +t.value : t.value; ui.lim = 30; draw(); }
  else if (t.dataset.move) {
    const x = stars.find(s => s.n === t.dataset.move), old = {k: x.k, by: x.by}, k = +t.value, put = v => () => Object.assign(x, v);
    ui.moving = '';
    if (await change(put({k, by: 'you'}), put(old), 'POST', 'category', {repo: x.n, category: k}))
      toast(`Moved ${short(x.n)} to ${cats[k]}.`, () => old.by === 'you'
        ? change(put(old), put({k, by: 'you'}), 'POST', 'category', {repo: x.n, category: old.k})
        : change(put(old), put({k, by: 'you'}), 'DELETE', 'category', {repo: x.n, category: old.k}));
  } else if (t.id === 'summary_model' || t.id === 'category_model') {
    const old = settings[t.id], v = t.value;
    if (await change(() => { settings[t.id] = v; delete tests[t.id]; }, () => { settings[t.id] = old; }, 'POST', 'settings', {[t.id]: v})) toast(`Saved. Rising will use ${v}.`);
  } else if ('result' in t.dataset || 'speed' in t.dataset) {
    const {kind, id} = t.dataset, was = results, old = resultOf(kind, id), pick = 'result' in t.dataset;
    const r = {kind, id, outcome: pick ? t.value || null : old.outcome, speed: pick ? old?.speed ?? null : +t.value || null, at: new Date().toISOString()};
    const rest = results.filter(x => x !== old);
    change(() => { results = r.outcome ? [r, ...rest] : rest; if (!results.length && ui.shelf === 'Tried') ui.shelf = ''; }, () => { results = was; }, 'POST', 'result', {kind, id, outcome: r.outcome, speed: r.speed});
  } else if ('note' in t.dataset) saveNote(t);
});
const noteTimers = {};
async function saveNote(t) {
  const {kind, id} = t.dataset, note = t.value, s = isSaved(kind, id);
  clearTimeout(noteTimers[kind + id]);
  if (!s || s.sent === note) return;
  s.note = s.sent = note;
  try { await api('PATCH', 'save', {kind, id, note}); } catch (e) { s.sent = undefined; toast(e.status ? e.message : `Couldn't save your note. ${REACH}`); }
}
document.addEventListener('input', e => {
  const t = e.target;
  if ('note' in t.dataset) {
    const s = isSaved(t.dataset.kind, t.dataset.id), k = t.dataset.kind + t.dataset.id;
    s.note = t.value; clearTimeout(noteTimers[k]); noteTimers[k] = setTimeout(() => saveNote(t), 600);
  } else if (t.id === 'q') {
    ui.find = t.value; ui.lim = 30;
    const p = t.selectionStart;
    draw(); $('#q').focus({preventScroll: true}); $('#q').setSelectionRange(p, p);
  }
});
document.addEventListener('toggle', e => { if (e.target.matches?.('details')) opened[e.target.open ? 'add' : 'delete'](e.target.dataset.id); }, true);
addEventListener('popstate', () => show(fromHash(), history.state?.y || 0));
// A tab can stay open for days or sit beside another device, so refresh whenever it comes back.
// Skipped while a note is unsent, because the refresh would throw it away.
document.addEventListener('visibilitychange', () => {
  if (document.hidden) document.querySelectorAll('[data-note]').forEach(saveNote);
  else if (day && !past() && saved.every(s => s.sent === s.note)) load(true);
});
history.scrollRestoration = 'manual';
$('meta[name=theme-color]').content = M.theme;
pg = fromHash();
load().then(() => { if (pg === 'settings') show('settings'); });
