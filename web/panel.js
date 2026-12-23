// Panel: charts, sheets, search and live updates. No dependencies.
(() => {
  const root = document.documentElement, base = pageData.baseURL, page = pageData.slug;
  const $ = (s, c = document) => c.querySelector(s), $$ = (s, c = document) => [...c.querySelectorAll(s)];
  const el = (n, p = {}, ...f) => { const x = Object.assign(document.createElement(n), p); x.append(...f); return x; };
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ── language ──
  const lang = root.lang.startsWith('pt') ? 'pt-BR' : 'en';
  // English is the source text; add the Portuguese version here for every new T()
  const PT = {
    "B": " bi",
    "M": " mi",
    "k": " mil",
    "${}": "US$ {}",
    "Sun": "dom",
    "Mon": "seg",
    "Tue": "ter",
    "Wed": "qua",
    "Thu": "qui",
    "Fri": "sex",
    "Sat": "sáb",
    "When": "Quando",
    "Previous period": "Período anterior",
    "100% used": "100% usado",
    "ideal pace": "ritmo ideal",
    "renews {}": "renova {}",
    "used": "usado",
    "Total": "Total",
    "{} days before": "{} dias antes",
    "Same day last month": "Mesmo dia do mês passado",
    "now": "agora",
    "{} months": "{} meses",
    "{} ago": "há {}",
    "person": "pessoa",
    "people": "pessoas",
    "Close": "Fechar",
    "Go to…": "Ir para…",
    "Search the dashboard": "Buscar no painel",
    "Nothing by that name.": "Nada com esse nome.",
    "Search": "Buscar",
    "not updating": "sem atualizar",
    "in {}": "em {}",
    "now, until {}": "agora, até {}",
    "ended": "terminou",
    "Remind me": "Me avise",
    "Reminders on": "Avisos ligados",
    "Reminders blocked in the browser": "Avisos bloqueados no navegador",
    "You will be told before each event, while the dashboard is open in a tab.": "Você será avisado antes de cada evento, enquanto o painel estiver aberto em uma aba.",
    "Starts at {}, {}": "Começa às {}, {}",
    "Join": "Entrar",
    "Since your last visit": "Desde sua última visita",
    "In the last 24 hours": "Nas últimas 24 horas",
    "Got it": "Já vi",
    "No answer yet": "Ainda sem resposta",
    "Try again": "Tentar de novo",
    "Trying again every 5 seconds.": "Tentando de novo a cada 5 segundos.",
    "The collector stopped {}. See why with:": "O coletor parou {}. Veja o motivo com:",
    "The page is taking longer than usual.": "A página está demorando mais que o normal.",
    "This device lost contact with the dashboard. Check the network or Tailscale.": "Este aparelho perdeu contato com o painel. Confira a rede ou o Tailscale.",
  };
  const T = (s, ...a) => { let i = 0; return ((lang !== 'en' && PT[s]) || s).replace(/\{\}/g, () => a[i++]); };

  // ── numbers ──
  const nf = (a, b = a) => new Intl.NumberFormat(lang, { minimumFractionDigits: a, maximumFractionDigits: b });
  const n0 = nf(0), n1 = nf(1), n2 = nf(2), n01 = nf(0, 1);
  const compact = (v) => { for (const [l, s] of [[1e9, T('B')], [1e6, T('M')], [1e3, T('k')]]) if (Math.abs(v) >= l) return (v / l >= 100 ? n0 : n01).format(v / l) + s; return n01.format(v); };
  const FMT = { int: (v) => n0.format(v), tok: compact, usd: (v) => T('${}', n2.format(v)), pct: (v) => `${n1.format(v)}%`, pos: (v) => n1.format(v) };
  const AXIS = { ...FMT, int: compact, usd: (v) => T('${}', n01.format(v)), pct: (v) => `${n01.format(v)}%` };
  const rate = (b) => b >= 1048576 ? `${n1.format(b / 1048576)} MB/s` : `${n0.format(b / 1024)} KB/s`;
  const DOW = [T('Sun'), T('Mon'), T('Tue'), T('Wed'), T('Thu'), T('Fri'), T('Sat')];
  const dayTime = (t) => { const d = new Date(t * 1000); return `${DOW[d.getDay()]} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`; };

  // ── choices (period, site, metric): remembered across visits ──
  let chosen = {};
  try { chosen = JSON.parse(localStorage.getItem('panel-choices')) || {}; } catch { /* no storage: use the default */ }
  if (/^\d+d$/.test(chosen.period)) chosen.period = chosen.period.slice(0, -1); // saved as "7d" before the shared selector
  const visit = Object.fromEntries(new URLSearchParams(location.search)); // /seo?site=…&part=…&days=… opens with these, only for this visit
  const choice = (g) => { const v = [...g.children].map((b) => b.dataset.v); return [visit[g.dataset.op], chosen[g.dataset.op], g.dataset.p, v[0]].find((x) => v.includes(x)); };
  function applyChoices(c = document) {
    const cache = new Map();
    $$('[data-op]', c).forEach((g) => { const v = choice(g); [...g.children].forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === v)); });
    $$('[data-se]', c).forEach((e) => {
      const i = e.dataset.se.indexOf('='), k = e.dataset.se.slice(0, i), zone = e.closest('[data-zone]') || document;
      let m = cache.get(zone); if (!m) cache.set(zone, m = {});
      if (!(k in m)) { const g = zone.querySelector(`[data-op="${k}"]`) || $(`[data-op="${k}"]`); m[k] = g && choice(g); }
      e.hidden = m[k] != null && m[k] !== e.dataset.se.slice(i + 1);
    });
    $$('a[data-carry]', c).forEach((a) => { const [to, from] = a.dataset.carry.split(':'), g = $(`[data-op="${from}"]`); if (g) a.search = `?${to}=${choice(g)}`; });
  }
  const periodOf = (g) => { const c = $(`[data-op="${g.op || 'days'}"]`); return c ? choice(c) : '28'; };
  // a daily series cut to the chosen period, and the one it is compared with: same rules as `span` in core.py
  function cutDays(v, end, p) {
    if (p !== 'mtd') { const d = Math.min(+p, v.length); return [v.slice(-d), v.slice(-2 * d, -d)]; }
    const e = new Date(`${end}T12:00`), d = e.getDate(), before = new Date(e.getFullYear(), e.getMonth(), 0).getDate(), a = Math.max(0, v.length - d - before);
    return [v.slice(-d), v.slice(a, a + Math.min(d, before))];
  }

  // ── charts ──
  const memo = new WeakMap();
  const data = (f) => { let m = memo.get(f); if (!m || m.raw !== f.dataset.g) memo.set(f, m = { raw: f.dataset.g, g: JSON.parse(f.dataset.g) }); return m; };
  const roundUp = (v) => { const p = 10 ** Math.floor(Math.log10(v || 1)), r = v / p; return (r <= 1 ? 1 : r <= 2 ? 2 : r <= 2.5 ? 2.5 : r <= 5 ? 5 : 10) * p; };
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  let gradients = 0;
  const shortDate = (d) => { const p = [d.getMonth() + 1, d.getDate()].map((v) => String(v).padStart(2, '0')); return (lang === 'en' ? p : p.reverse()).join('/'); };
  const daysUntil = (end, q) => Array.from({ length: q }, (_, i) => { const d = new Date(`${end}T12:00`); d.setDate(d.getDate() - (q - 1 - i)); return d; });

  function draw(f) {
    const w = f.clientWidth, h = f.clientHeight;
    if (!w || !h) return;
    const m = data(f), g = m.g, pe = 24, bottom = h - pe, top = 16;
    if (g.t === 'burn') return burn(f, m, w, bottom);
    let x = g.x, s = g.s, prev = null, xl = null;
    if (g.days) {
      const [v, before] = cutDays(s[0].v, g.u, periodOf(g)), ds = daysUntil(g.u, v.length);
      x = ds.map(shortDate); xl = ds.map((q) => `${DOW[q.getDay()]} ${shortDate(q)}`); s = [{ ...s[0], v }]; prev = g.cmp ? before : null;
    }
    const n = x.length, tot = g.t === 'bars' ? x.map((_, i) => s.reduce((a, q) => a + (q.v[i] || 0), 0)) : null;
    const vals = (tot || [...s.flatMap((q) => q.v), ...(prev || [])]).filter((v) => v != null && (g.f !== 'pos' || v > 0));
    let lo = 0, hi = Math.max(...vals, g.f === 'pct' ? .1 : g.f === 'usd' ? .1 : 1), step;
    if (g.f === 'pos') { lo = Math.max(1, Math.floor(Math.min(...vals) - .5)); hi = Math.ceil(hi + .3); step = Math.max(.5, roundUp((hi - lo) / 3)); }
    else { step = roundUp(hi / 3.2); if (g.f === 'int') step = Math.max(1, Math.round(step)); hi = Math.max(hi * 1.02, step); }
    const Y = (v) => { const p = (v - lo) / (hi - lo || 1); return top + (bottom - top) * (g.inv ? p : 1 - p); };
    let o = '';
    for (let v = g.f === 'pos' ? Math.ceil(lo / step) * step : step; v <= hi + 1e-9; v += step) o += `<line class="gr" x1="0" x2="${w}" y1="${Y(v)}" y2="${Y(v)}"/>`;
    o += `<line class="gr" x1="0" x2="${w}" y1="${bottom}" y2="${bottom}"/>`;
    const band = w / n, X = g.t === 'bars' ? (i) => band * (i + .5) : (i) => (n > 1 ? 5 + (w - 10) * i / (n - 1) : w / 2);
    if (g.t === 'bars') {
      const lb = Math.max(2, Math.min(30, band - Math.max(2, band * .26)));
      x.forEach((_, i) => {
        let y = bottom, c = '';
        const filled = s.filter((q) => q.v[i] > 0);
        filled.forEach((q, k) => {
          const a = Math.max(k === filled.length - 1 ? 2 : 1, (bottom - top) * q.v[i] / hi), last = k === filled.length - 1, r = last ? Math.min(4, a, lb / 2) : 0, ago = Math.max(1, a - (k ? 2 : 0));
          y -= a; const x0 = X(i) - lb / 2;
          c += `<path style="fill:${esc(q.c)}" d="M${x0} ${y + ago}V${y + r}Q${x0} ${y} ${x0 + r} ${y}H${x0 + lb - r}Q${x0 + lb} ${y} ${x0 + lb} ${y + r}V${y + ago}Z"/>`;
        });
        o += `<g class="col" data-i="${i}">${c}</g>`;
      });
    } else {
      const line = (v) => { let d = '', on = false; v.forEach((y, i) => { if (y == null || (g.f === 'pos' && !y)) { on = false; return; } d += `${on ? 'L' : 'M'}${X(i).toFixed(1)} ${Y(y).toFixed(1)}`; on = true; }); return d; };
      if (prev) o += `<path class="an" d="${line(prev)}"/>`;
      s.forEach((q) => {
        if (q.tr) { o += `<path class="an" d="${line(q.v)}"/>`; return; }
        const id = `gr${++gradients}`, l = line(q.v), ii = q.v.map((v, i) => v == null ? -1 : i).filter((i) => i >= 0), u = ii.at(-1);
        if (!g.inv && l) o += `<defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" style="stop-color:${esc(q.c)};stop-opacity:.42"/><stop offset="1" style="stop-color:${esc(q.c)};stop-opacity:0"/></linearGradient></defs><path fill="url(#${id})" d="${l}L${X(u).toFixed(1)} ${bottom}L${X(ii[0]).toFixed(1)} ${bottom}Z"/>`;
        o += `<path class="ln" style="stroke:${esc(q.c)}" d="${l}"/>`;
        if (u != null) o += `<circle class="pt" style="fill:${esc(q.c)}" cx="${X(u)}" cy="${Y(q.v[u])}" r="5.5"/>`;
      });
    }
    for (let v = g.f === 'pos' ? Math.ceil(lo / step) * step : step; v <= hi + 1e-9; v += step) o += `<text class="label" x="0" y="${Y(v) - 5}">${esc((AXIS[g.f] || n0.format)(v))}</text>`;
    const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(w / (Math.max(...x.map((t) => t.length)) * 7 + 26)))));
    for (let i = n - 1; i >= 0; i -= every) { const px = X(i); o += `<text y="${h - 5}" x="${px}" text-anchor="${px > w - 22 ? 'end' : px < 22 ? 'start' : 'middle'}">${esc(x[i])}</text>`; }
    o += `<line class="cu" y1="${top - 8}" y2="${bottom}"/>`;
    f.innerHTML = `<svg width="${w}" height="${h}" aria-hidden="true">${o}</svg>`;
    Object.assign(m, { X, Y, n, x: xl || x, s, prev, tot, w, bottom, i: null });
    // the same numbers as a table, for screen readers
    const t = el('table');
    t.innerHTML = `<caption>${esc(f.getAttribute('aria-label') || '')}</caption><tr><th>${T('When')}</th>${s.map((q) => `<th>${esc(q.n)}</th>`).join('')}${prev ? `<th>${T('Previous period')}</th>` : ''}</tr>` + x.map((r, i) => `<tr><td>${esc(r)}</td>${s.map((q) => `<td>${q.v[i] == null ? '' : FMT[g.f](q.v[i])}</td>`).join('')}${prev ? `<td>${FMT[g.f](prev[i] || 0)}</td>` : ''}</tr>`).join('');
    f.append(el('div', { className: 'sr-only' }, t));
  }

  function burn(f, m, w, bottom) { // measured use vs ideal pace, from start to end of the window
    const g = m.g, h = bottom + 24, top = 10, X = (t) => 5 + (w - 10) * (t - g.t0) / (g.t1 - g.t0), Y = (p) => top + (bottom - top) * (1 - p / 100), u = g.pts.at(-1), p0 = g.pts[0];
    let o = [0, 50, 100].map((p) => `<line class="gr" x1="0" x2="${w}" y1="${Y(p)}" y2="${Y(p)}"/>`).join('');
    o += `<path class="an" d="M${X(g.t0)} ${Y(0)}L${X(g.t1)} ${Y(100)}"/>`;
    o += `<path class="ln" style="stroke:var(--c);opacity:.4;stroke-dasharray:1 6" d="M${X(g.t0)} ${Y(0)}L${X(p0[0])} ${Y(p0[1])}"/>`;
    o += `<path class="ln" style="stroke:var(--c)" d="${g.pts.map((p, i) => `${i ? 'L' : 'M'}${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join('')}"/>`;
    if (g.runs_out) o += `<path class="ln" style="stroke:var(--crit);stroke-dasharray:2 7" d="M${X(u[0])} ${Y(u[1])}L${X(g.runs_out)} ${Y(100)}"/><circle class="pt" style="fill:var(--crit)" cx="${X(g.runs_out)}" cy="${Y(100)}" r="5"/>`;
    o += `<circle class="pt" style="fill:var(--c)" cx="${X(u[0])}" cy="${Y(u[1])}" r="6"/>`;
    o += `<text class="label" x="0" y="${Y(100) + 15}">${T('100% used')}</text><text class="label" x="0" y="${Y(50) + 15}">50%</text>`;
    const middle = X((g.t0 + g.t1) / 2 + (g.t1 - g.t0) * .22);
    o += `<text class="label" x="${middle}" y="${Y(72) + 26}">${T('ideal pace')}</text><text y="${h - 5}" x="0">${esc(dayTime(g.t0))}</text><text y="${h - 5}" x="${w}" text-anchor="end">${T('renews {}', esc(dayTime(g.t1)))}</text><line class="cu" y1="0" y2="${bottom}"/>`;
    f.innerHTML = `<svg width="${w}" height="${h}" aria-hidden="true">${o}</svg>`;
    Object.assign(m, { X: (i) => X(g.pts[i][0]), n: g.pts.length, x: g.pts.map((p) => dayTime(p[0])), i: null, w, bottom });
  }

  const resizer = new ResizeObserver((es) => es.forEach((e) => (e.target.matches('.g') ? draw : paintLive)(e.target)));
  const observe = (c = document) => $$('figure.g, figure.live', c).forEach((f) => resizer.observe(f));

  // ── hint ──
  const hint = el('div', { className: 'hint', popover: 'manual' }); // popover: stays above an open sheet
  const reveal = () => hint.matches(':popover-open') || hint.showPopover(), conceal = () => hint.matches(':popover-open') && hint.hidePopover();
  const place = (x, y) => { const r = hint.getBoundingClientRect(); hint.style.transform = `translate(${Math.max(6, Math.min(innerWidth - r.width - 6, x - r.width / 2))}px, ${y - r.height - 16 < 4 ? y + 22 : y - r.height - 16}px)`; };
  const swatch = (c) => { const i = el('i', { className: 'swatch' }); i.style.background = c; return i; };
  let current = null;
  function pointAt(f, i, y) {
    const m = data(f), g = m.g;
    if (!m.X) return;
    if (current && current !== f) release();
    current = f; i = Math.max(0, Math.min(m.n - 1, i)); m.i = i;
    f.classList.add('on');
    const c = $('.cu', f), px = m.X(i), r = f.getBoundingClientRect();
    c.setAttribute('x1', px); c.setAttribute('x2', px);
    if (g.t === 'bars') $$('.col', f).forEach((k) => k.classList.toggle('me', +k.dataset.i === i));
    const t = el('table', {}, el('caption', { textContent: m.x[i] })), addRow = (a, b, k) => t.append(el('tr', {}, el('td', {}, ...(k ? [swatch(k)] : []), a), el('td', { textContent: b })));
    if (g.t === 'burn') addRow(T('used'), `${n1.format(g.pts[i][1])}%`);
    else {
      const F = FMT[g.f];
      m.s.forEach((q) => q.v[i] != null && (g.t !== 'bars' || q.v[i] || m.s.length === 1) && addRow(q.n, F(q.v[i]), m.s.length > 1 ? q.c : null));
      if (g.t === 'bars' && m.s.length > 1) addRow(T('Total'), F(m.tot[i]));
      if (m.prev?.[i] != null) { const p = periodOf(g); addRow(p === 'mtd' ? T('Same day last month') : T('{} days before', p), F(m.prev[i])); }
    }
    hint.replaceChildren(t); reveal();
    place(r.left + px, y ?? r.top + 20);
  }
  function release() { current?.classList.remove('on'); current = null; conceal(); }
  const track = (e) => {
    const f = e.target.closest?.('figure.g');
    if (f) { const m = data(f); if (!m.X) return; const x = e.clientX - f.getBoundingClientRect().left; let k = 0, d = 1e9; for (let i = 0; i < m.n; i++) { const q = Math.abs(m.X(i) - x); if (q < d) { d = q; k = i; } } return pointAt(f, k, e.clientY); }
    if (current) release();
    const a = e.target.closest?.('[data-d]');
    if (!a) return conceal();
    hint.textContent = a.dataset.d; reveal(); place(e.clientX, e.clientY);
  };
  addEventListener('pointermove', track, { passive: true });
  addEventListener('pointerdown', track, { passive: true });
  addEventListener('scroll', release, { passive: true, capture: true });
  document.addEventListener('pointerleave', release);
  document.addEventListener('focusin', (e) => { const f = e.target.closest?.('figure.g'); if (f?.matches(':focus-visible')) pointAt(f, data(f).n - 1); });
  document.addEventListener('focusout', release);

  // ── live ──
  const liveSeries = {};
  function paintLive(f) {
    const k = f.dataset.live, v = liveSeries[k] ||= (f.dataset.s || '').split(',').filter(Boolean).map(Number), w = f.clientWidth, h = f.clientHeight;
    if (!w || v.length < 2) return;
    const hi = k === 'ram' ? 100 : Math.max(k === 'cpu' ? 12 : 20480, ...v) * 1.12, n = Math.max(24, v.length), x = (i) => w * (n - v.length + i) / (n - 1), y = (q) => h - 2 - (h - 6) * q / hi;
    const l = v.map((q, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(q).toFixed(1)}`).join('');
    f.innerHTML = `<svg aria-hidden="true"><path d="${l}L${w} ${h}L${x(0).toFixed(1)} ${h}Z"/><path d="${l}"/></svg>`;
  }
  const setText = (s, t) => $$(s).forEach((e) => { if (e.textContent !== t) e.textContent = t; });
  let clockEl;
  function tick() {
    const a = new Date(), hh = `${String(a.getHours()).padStart(2, '0')}:${String(a.getMinutes()).padStart(2, '0')}`;
    if (clockEl) clockEl.textContent = hh;
    $$('[data-now]').forEach((e) => { e.style.setProperty('--x', ((a.getHours() * 60 + a.getMinutes()) / 14.4).toFixed(3)); $('.now-line b', e).textContent = hh; });
    const now = Date.now() / 1000;
    $$('time[data-t]').forEach((e) => {
      const s = now - e.dataset.t, m = Math.floor(s / 60), h = Math.floor(s / 3600), d = Math.floor(s / 86400);
      const t = s < 60 ? T('now') : T('{} ago', m < 60 ? `${m} min` : h < 24 ? `${h}h` : d < 10 && h % 24 ? `${d}d ${h % 24}h` : d < 60 ? `${d}d` : T('{} months', Math.floor(d / 30)));
      if (e.textContent !== t) e.textContent = t;
    });
    $$('time[data-in]').forEach((e) => { const t = countdown(+e.dataset.in, +e.dataset.out); if (e.textContent !== t) e.textContent = t; });
  }
  const hhmm = (t) => new Date(t * 1000).toTimeString().slice(0, 5);
  function countdown(s, end) {
    const now = Date.now() / 1000;
    if (now >= s) return now < end ? T('now, until {}', hhmm(end)) : T('ended');
    const m = Math.max(1, Math.ceil((s - now) / 60)), h = Math.floor(m / 60);
    return T('in {}', h ? (m % 60 ? `${h}h ${String(m % 60).padStart(2, '0')}min` : `${h}h`) : `${m} min`);
  }

  // ── reminders: a system notification before each event, while the dashboard is open in some tab ──
  const store = { get: (k) => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* goes on without saving */ } } };
  const canRemind = 'Notification' in window && 'serviceWorker' in navigator && isSecureContext;
  const reminding = () => canRemind && Notification.permission === 'granted' && store.get('panel-reminders') === true;
  let upcoming = [], heard = 0; // events from live.json and when it was last read
  const worker = async () => { await navigator.serviceWorker.register(`${base}/assets/sw.js`); const r = await navigator.serviceWorker.getRegistration(`${base}/assets/`); if (!r.active) await new Promise((ok) => { const w = r.installing || r.waiting; w.addEventListener('statechange', () => w.state === 'activated' && ok()); }); return r; };
  const notify = async (title, body, tag, data, actions = []) => (await worker()).showNotification(title, { body, tag, data, actions, icon: `${base}/assets/icon.png`, lang });
  function paintBell() {
    $$('[data-bell]').forEach((b) => {
      const on = reminding(), blocked = canRemind && Notification.permission === 'denied', t = blocked ? T('Reminders blocked in the browser') : on ? T('Reminders on') : T('Remind me');
      b.hidden = !canRemind; b.disabled = blocked; b.setAttribute('aria-pressed', on); if (b.textContent !== t) b.textContent = t;
    });
  }
  async function toggleReminders() {
    const on = !reminding();
    if (on && Notification.permission !== 'granted') await Notification.requestPermission();
    store.set('panel-reminders', on && Notification.permission === 'granted'); paintBell();
    if (reminding()) notify(T('Reminders on'), T('You will be told before each event, while the dashboard is open in a tab.'), 'panel-on', { url: `${base}/today` });
  }
  async function remind() {
    if (!reminding()) return;
    if (Date.now() - heard > 240000) try { upcoming = (await get('/assets/data/live.json', 'json')).ev || []; heard = Date.now(); } catch { /* tries again on the next turn */ } // a hidden tab does not pulse
    const now = Date.now() / 1000, told = Object.fromEntries(Object.entries(store.get('panel-reminded') || {}).filter(([, t]) => t > now - 86400));
    for (const [id, title, s, , before, where, link] of upcoming) {
      if (told[id + s] || now < s - before * 60 || now > s + 60) continue;
      told[id + s] = now; store.set('panel-reminded', told);
      notify(title || T('now'), `${now < s ? T('Starts at {}, {}', hhmm(s), countdown(s, s)) : T('now')}${where ? `\n${where}` : ''}`, `event-${id}`, { url: `${base}/today#event-${id}`, link }, link ? [{ action: 'join', title: T('Join') }] : []);
    }
  }
  if (canRemind) navigator.serviceWorker.addEventListener('message', (e) => { if (e.data?.go) location.href = e.data.go; });

  // ── updates: the page is fetched only when its content changed, and only what differs is swapped ──
  function morph(a, b) {
    if (a.nodeType !== b.nodeType || a.nodeName !== b.nodeName) return a.replaceWith(b);
    if (a.nodeType === 3) { if (a.data !== b.data) a.data = b.data; return; }
    if (a.nodeType !== 1) return;
    if (a.dataset?.away != null) return; // filled here, from news.json
    const g = a.dataset?.g, mine = [...(a.dataset?.se ? ['hidden'] : []), ...(a.parentElement?.dataset.op ? ['aria-pressed'] : []), ...(a.matches('figure.g') ? ['class'] : [])];
    for (const t of [...b.attributes]) if (!mine.includes(t.name) && a.getAttribute(t.name) !== t.value) a.setAttribute(t.name, t.value);
    for (const t of [...a.attributes]) if (!mine.includes(t.name) && !b.hasAttribute(t.name)) a.removeAttribute(t.name);
    if (a.nodeName === 'TEMPLATE') { if (a.innerHTML !== b.innerHTML) a.innerHTML = b.innerHTML; return; }
    if (a.matches('figure.g')) { if (g !== a.dataset.g) draw(a); return; }
    if (a.matches('figure.live, span[data-v], [data-rt]')) return; // live values
    let at = a.firstChild;
    for (const n of [...b.childNodes]) {
      if (n.id) { const m = [...a.children].find((c) => c.id === n.id); if (m && m !== at) { a.insertBefore(m, at); at = m; } }
      if (!at) { a.append(n); continue; }
      const px = at.nextSibling; morph(at, n); at = px;
    }
    while (at) { const px = at.nextSibling; at.remove(); at = px; }
  }
  const get = async (u, kind) => { const r = await fetch(base + u, { cache: 'no-store', signal: AbortSignal.timeout(12000) }); if (!r.ok) throw new Error(r.status); return r[kind](); };
  async function fetchPage() {
    try {
      const r = await fetch(`${base}/assets/data/${page}.gz`, { cache: 'no-store', signal: AbortSignal.timeout(12000) });
      if (r.ok) return await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).text();
    } catch { /* older browser: take the full version */ }
    return get(`/api/pages/${page}/content/`, 'text');
  }

  // ── since the last visit: the server lists a week of events, the browser knows when it was last here ──
  const AWAY = 1800; // half an hour without looking starts a new visit
  let since = 0, first = false;
  function arrive() {
    const v = store.get('panel-visit') || {}, now = Date.now() / 1000;
    first = !v.seen; since = v.since || now - 86400;
    if (v.seen && now - v.seen > AWAY) since = v.seen;
    store.set('panel-visit', { since, seen: now });
  }
  const seen = () => { const v = store.get('panel-visit') || {}, now = Date.now() / 1000; if (now - (v.seen || 0) > AWAY) { arrive(); paintAway(); } else store.set('panel-visit', { since: v.since ?? since, seen: now }); };
  let newsHash = '';
  async function paintAway() {
    const box = $('[data-away]');
    if (!box) return;
    let x; try { x = await get('/assets/data/news.json', 'json'); } catch { return; }
    const ev = x.ev.filter((v) => v[0] > since), sums = {};
    for (const [, k, q] of ev) sums[k] = (sums[k] || 0) + q;
    const kinds = Object.keys(x.kinds).filter((k) => sums[k]), key = `${since}|${JSON.stringify(sums)}`;
    if (key === newsHash) return;
    newsHash = key; box.hidden = !kinds.length;
    if (!kinds.length) return;
    const when = el('time'); when.dataset.t = Math.floor(since);
    const ok = el('button', { type: 'button', textContent: T('Got it') });
    ok.onclick = () => { since = Date.now() / 1000; first = false; store.set('panel-visit', { since, seen: since }); paintAway(); };
    const chips = el('ul', {}, ...kinds.map((k) => { const [area, one, many, href, bad] = x.kinds[k], a = el('a', { href: base + href }, el('b', { textContent: n0.format(sums[k]) }), el('span', { textContent: sums[k] === 1 ? one : many })), li = el('li', {}, a); li.dataset.area = area; if (bad) li.className = 'bad'; return li; }));
    // what went wrong first, then the newest of each kind
    const told = ev.filter((v) => v[3]), worth = [...told.filter((v) => x.kinds[v[1]][4]), ...kinds.filter((k) => !x.kinds[k][4]).map((k) => told.find((v) => v[1] === k)).filter(Boolean)].slice(0, 4);
    const list = el('ol', {}, ...worth.map(([t, k, , html, detail]) => { const li = el('li'), p = el('p'); p.innerHTML = html; li.dataset.area = x.kinds[k][0]; const c = el('time', { textContent: dayTime(t) }); li.append(el('i'), el('div', {}, p, el('small', {}, c, ` · ${detail}`))); return li; }));
    box.replaceChildren(el('header', {}, el('h2', { textContent: first ? T('In the last 24 hours') : T('Since your last visit') }), ...(first ? [] : [when]), ok), chips, list);
    tick();
  }

  let failures = 0, busy = false;
  async function pulse() {
    const screen = $('.screen');
    if (document.hidden || busy || !screen) return;
    busy = true;
    try {
      const v = await get('/assets/data/live.json', 'json');
      if (Date.now() / 1000 - v.t > 90) throw new Error('collector stopped');
      if (v.h[page] && v.h[page] !== screen.dataset.h) {
        const fresh = new DOMParser().parseFromString(await fetchPage(), 'text/html').querySelector('.screen');
        if (fresh) { morph(screen, fresh); applyChoices(); observe(); refreshSheet(); paintBell(); }
      }
      upcoming = v.ev || []; heard = Date.now(); seen(); paintAway();
      const m = v.m;
      if (m) {
        setText('[data-v="cpu"]', n0.format(m.cpu)); setText('[data-v="ram"]', n0.format(m.ram)); setText('[data-v="rx"]', rate(m.rx)); setText('[data-v="tx"]', rate(m.tx));
        $$('.per_core i').forEach((e, i) => e.style.setProperty('--v', (m.per_core[i] || 0) / 100));
        for (const k of ['cpu', 'ram', 'rx']) { $$(`[data-live="${k}"]`).forEach((f) => { liveSeries[k] || paintLive(f); }); if (liveSeries[k]) { const c = Math.floor(Date.now() / 30000); if (liveSeries[k].c !== c) { liveSeries[k].push(m[k]); liveSeries[k].c = c; } else liveSeries[k][liveSeries[k].length - 1] = m[k]; if (liveSeries[k].length > 120) liveSeries[k].shift(); $$(`[data-live="${k}"]`).forEach(paintLive); } }
      }
      for (const [s, x] of Object.entries(v.rt || {})) {
        setText(`[data-rt="${s}"]`, n0.format(x.n)); const tp = Math.max(...x.min, 1);
        $$(`[data-rtm="${s}"]`).forEach((c) => [...c.children].forEach((e, i) => { e.style.setProperty('--v', (x.min[i] / tp).toFixed(2)); e.dataset.d = `${T('{} ago', `${29 - i} min`)}, ${x.min[i]} ${x.min[i] === 1 ? T('person') : T('people')}`; }));
      }
      failures = 0;
    } catch { failures++; }
    root.classList.toggle('offline', failures >= 3);
    busy = false; tick();
  }

  // ── side sheet ──
  const sheet = el('dialog', { className: 'sheet' }), search = el('dialog', { className: 'finder' });
  let openId = null, raw = '', opener = null;
  sheet.tabIndex = -1;
  const sheetTemplate = (id) => { const t = id && document.getElementById(id); return t?.nodeName === 'TEMPLATE' ? t : null; };
  const fill = (t) => {
    const b = el('button', { className: 'close', type: 'button', textContent: '✕' }); b.setAttribute('aria-label', T('Close')); b.onclick = () => sheet.close();
    sheet.dataset.area = t.dataset.area; raw = t.innerHTML; sheet.replaceChildren(b, t.content.cloneNode(true)); applyChoices(sheet); observe(sheet); tick();
  };
  function refreshSheet() {
    const t = openId && sheetTemplate(openId);
    if (!t || !sheet.open || raw === t.innerHTML) return;
    raw = t.innerHTML; const fresh = t.content.cloneNode(true);
    for (const s of ['header', '.inner']) { const a = $(s, sheet), b = $(s, fresh); if (a && b) morph(a, b); }
    applyChoices(sheet); observe(sheet);
  }
  function goToHash() {
    const id = decodeURIComponent(location.hash.slice(1)), t = sheetTemplate(id);
    if (t) { openId = id; fill(t); if (!sheet.open) sheet.showModal(); sheet.focus({ preventScroll: true }); sheet.scrollTop = 0; sheet.setAttribute('aria-label', $('h2', sheet)?.textContent || ''); return; }
    if (sheet.open) sheet.close();
    const e = id && (document.getElementById(id) || $(`section[id^="${CSS.escape(id)}-"]`));
    if (e) {
      // the target may be in a hidden part: open that part before scrolling
      for (let h = e.closest('[data-se][hidden]'); h; h = e.closest('[data-se][hidden]')) { const [k, v] = h.dataset.se.split('='); visit[k] = v; applyChoices(); if (h.hidden) break; }
      e.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'start' }); e.classList.add('blink'); setTimeout(() => e.classList.remove('blink'), 1700);
    }
  }
  sheet.addEventListener('close', () => { if (opener?.isConnected) opener.focus({ preventScroll: true }); openId = null; if (sheetTemplate(decodeURIComponent(location.hash.slice(1)))) history.replaceState(null, '', location.pathname + location.search); });
  for (const d of [sheet, search]) d.addEventListener('click', (e) => { if (e.target === d) { const r = d.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) d.close(); } });
  addEventListener('hashchange', goToHash);
  document.addEventListener('click', (e) => {
    const b = e.target.closest?.('[data-op] > button');
    if (e.target.closest?.('[data-bell]')) return void toggleReminders();
    if (b) { const k = b.parentElement.dataset.op; chosen[k] = b.dataset.v; if (k === 'cal') delete chosen.day; if (k in visit) { delete visit[k]; const u = new URL(location); u.searchParams.delete(k); history.replaceState(null, '', u); } store.set('panel-choices', { ...chosen, day: undefined }); applyChoices(); // the calendar always opens on today
      $$('figure.g').forEach((f) => data(f).g.days && draw(f)); return; }
    const a = e.target.closest?.('a[href*="#"]');
    if (a?.hash && !sheet.contains(a)) opener = a; // focus goes back to it when the sheet closes
    if (a && a.pathname === location.pathname && a.hash === location.hash && a.hash) { e.preventDefault(); goToHash(); }
  });

  // ── search ──
  const plain = (s) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const field = el('input', { type: 'search', placeholder: T('Go to…'), autocomplete: 'off', spellcheck: false }), list = el('ul');
  field.setAttribute('aria-label', T('Search the dashboard')); list.setAttribute('role', 'listbox'); search.append(field, list);
  let items = [], sel = 0;
  const highlight = (i) => { const l = [...list.children]; if (!l.length) return; sel = (i + l.length) % l.length; l.forEach((x, k) => x.setAttribute('aria-selected', k === sel)); l[sel].scrollIntoView({ block: 'nearest' }); };
  function filterItems() {
    const q = plain(field.value).trim(), ps = q.split(/\s+/).filter(Boolean);
    const ok = items.map((i) => { const t = plain(`${i[0]} ${i[3]}`); return [ps.every((p) => t.includes(p)) ? (plain(i[0]).startsWith(q) ? 0 : 1) + (q && i[2].includes('#session-') ? 2 : 0) : 9, i]; }).filter((x) => x[0] < 9).sort((a, b) => a[0] - b[0] || (q ? a[1][0].length - b[1][0].length : 0)).slice(0, 40);
    list.replaceChildren(...ok.map(([, [t, area, href, sub]]) => { const li = el('li', {}, el('a', { href: base + href }, el('span', { textContent: t }), el('small', { textContent: sub }))); li.dataset.area = area; li.setAttribute('role', 'option'); return li; }));
    if (!ok.length) list.append(el('li', { className: 'empty', textContent: T('Nothing by that name.'), style: 'padding:12px 18px' }));
    highlight(0);
  }
  async function openSearch() { if (search.open) return; search.showModal(); field.value = ''; try { items = await get('/assets/data/search.json', 'json'); } catch { items = []; } filterItems(); }
  field.addEventListener('input', filterItems);
  field.addEventListener('keydown', (e) => { if (e.key === 'ArrowDown') { e.preventDefault(); highlight(sel + 1); } else if (e.key === 'ArrowUp') { e.preventDefault(); highlight(sel - 1); } else if (e.key === 'Enter') { const a = $('a', list.children[sel]); if (a) { search.close(); a.click(); } } });
  list.addEventListener('click', () => search.close());
  addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); return openSearch(); }
    const f = document.activeElement?.closest?.('figure.g');
    if (f && ['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) { const m = data(f); e.preventDefault(); return pointAt(f, e.key === 'Home' ? 0 : e.key === 'End' ? m.n - 1 : (m.i ?? m.n - 1) + (e.key === 'ArrowLeft' ? -1 : 1)); }
    if (e.metaKey || e.ctrlKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.nodeName) || sheet.open || search.open) return;
    if (e.key === '/') { e.preventDefault(); openSearch(); } else if (/^[1-7]$/.test(e.key)) $$('.desktop-navigation .nav-item')[e.key - 1]?.click();
  });

  // ── start ──
  const mac = /Mac|iP(hone|ad)/.test(navigator.platform), bt = el('button', { type: 'button', onclick: openSearch }, T('Search'), ' ', el('kbd', { textContent: mac ? '⌘K' : 'Ctrl K' }));
  clockEl = el('time');
  $('.header')?.append(el('div', { className: 'tool' }, el('span', { className: 'stalled', textContent: T('not updating') }), bt, clockEl));
  document.body.append(sheet, search, hint);
  tick();
  let ready = false;

  // ── while the page does not come: its outline, then what is wrong and a way out ──
  const waiting = el('div', { className: 'waiting', ariaHidden: 'true' }, el('div', { className: 'w-hero' }, el('i'), el('i'), el('i')), el('div', { className: 'w-grid' }, ...Array.from({ length: 6 }, () => el('i'))));
  if (!$('.screen')) $('#page')?.append(waiting);
  async function stuck() {
    if (ready) return;
    let why = T('The page is taking longer than usual.'), cmd = '';
    try { const v = await get('/assets/data/live.json', 'json'), s = Date.now() / 1000 - v.t; if (s > 60) { why = T('The collector stopped {}. See why with:', T('{} ago', s < 3600 ? `${Math.floor(s / 60)} min` : s < 86400 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 86400)}d`)); cmd = 'journalctl --user -u personal-panel -n 50'; } }
    catch { why = T('This device lost contact with the dashboard. Check the network or Tailscale.'); }
    if (ready) return;
    const box = $('.stuck') || el('div', { className: 'stuck' }); box.setAttribute('role', 'status');
    box.replaceChildren(el('h1', { textContent: T('No answer yet') }), el('p', { textContent: why }), ...(cmd ? [el('code', { textContent: cmd })] : []), el('div', {}, el('button', { type: 'button', textContent: T('Try again'), onclick: () => location.reload() }), el('small', { textContent: T('Trying again every 5 seconds.') })));
    waiting.remove(); $('#page')?.append(box);
    try { if ((await get(`/api/pages/${page}/content/`, 'text')).includes('class="screen"')) return location.reload(); } catch { /* still down */ }
    setTimeout(stuck, 5000);
  }
  if (!$('.screen')) setTimeout(stuck, 9000);
  function headline(h) { // the headline comes in word by word; at the end the text is back to how it was sent
    const before = [...h.childNodes].map((n) => n.cloneNode(true)); let k = 0;
    const wrap = (x) => { const p = el('span', { className: 'word-in' }, x); p.style.setProperty('--k', k++); return p; };
    h.replaceChildren(...before.flatMap((n) => (n.nodeType === 3 ? n.data.split(/(\s+)/).filter(Boolean).map((t) => (t.trim() ? wrap(el('span', { textContent: t })) : t)) : [wrap(n.cloneNode(true))])));
    setTimeout(() => $('.word-in', h) && h.replaceChildren(...before), 1900);
  }
  const begin = () => {
    if (ready || !$('.screen')) return;
    ready = true; waiting.remove(); $('.stuck')?.remove();
    applyChoices(); arrive(); paintAway();
    whenVisible();
  };
  const whenVisible = () => { // Glance builds the page hidden: animation and scrolling only count once it shows
    if (!$('.screen').offsetHeight) return void requestAnimationFrame(whenVisible);
    if (!calm) { $$('.hero h1').forEach((h) => h.closest('[hidden]') || headline(h)); $$('.tasks li, .p, .b, .lane').forEach((e, i) => e.style.setProperty('--i', Math.min(i, 14))); root.classList.add('entering'); setTimeout(() => root.classList.remove('entering'), 2300); }
    observe(); tick(); paintBell(); goToHash(); pulse(); setInterval(pulse, 5000); setInterval(remind, 15000);
  };
  begin();
  if (!ready) { const o = new MutationObserver(() => { begin(); if (ready) o.disconnect(); }); o.observe($('#page-content') || document.body, { childList: true, subtree: true }); }
  document.addEventListener('visibilitychange', () => { pulse(); });
})();
