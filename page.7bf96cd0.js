// Scenene: kollasjen med filmen i midten, og nedlastingen
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)], D = GRABBIT, { still } = Grain, { wait } = Heist, clamp = (x, a = 0, b = 1) => Math.min(Math.max(x, a), b), mix = (a, b, t) => a + (b - a) * t, ease = t => t * t * (3 - 2 * t), part = (x, a, b) => clamp((x - a) / (b - a));
  const haul = $('.haul'), pin = $('.pin'), board = $('.board'), rooms = $$('.t').filter(t => !t.matches('.t-film')), slot = $('.t-film'), screen = $('.screen'), movie = $('#movie');

  // ---------- titlene brennes inn ----------
  if (!still) { const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target) } }), { rootMargin: '0px 0px -8% 0px' }); $$('h2').filter(h => !h.closest('.board')).forEach(h => { h.classList.add('burn'); io.observe(h) }) }

  // ---------- filmen: den er stor når kollasjen begynner, så spilles den der ----------
  const roll = () => { screen.classList.add('playing'); scrollTo({ top: zoom ? haul.offsetTop : slot.getBoundingClientRect().top + scrollY - (innerHeight - slot.offsetHeight) / 2, behavior: still ? 'auto' : 'smooth' }); movie.controls = true; movie.play().catch(() => {}) };
  movie.controls = false; $('#play').onclick = roll; movie.addEventListener('ended', () => { screen.classList.remove('playing'); movie.controls = false; movie.load() });
  $$('[data-film]').forEach(a => a.addEventListener('click', e => { e.preventDefault(); roll() }));

  // ---------- et bilde lagt inn i en ramme som ikke er helt rett ----------
  function fit(el, w, h, q) {                                               // matrisen som legger w×h på fire hjørner
    const [[x0, y0], [x1, y1], [x2, y2], [x3, y3]] = q, dx1 = x1 - x2, dx2 = x3 - x2, dx3 = x0 - x1 + x2 - x3, dy1 = y1 - y2, dy2 = y3 - y2, dy3 = y0 - y1 + y2 - y3, n = dx1 * dy2 - dx2 * dy1, g = (dx3 * dy2 - dx2 * dy3) / n, k = (dx1 * dy3 - dx3 * dy1) / n;
    const m = [[x1 - x0 + g * x1, x3 - x0 + k * x3, x0], [y1 - y0 + g * y1, y3 - y0 + k * y3, y0], [g, k, 1]];
    el.style.transform = `matrix3d(${m[0][0] / w},${m[1][0] / w},0,${m[2][0] / w},${m[0][1] / h},${m[1][1] / h},0,${m[2][1] / h},0,0,1,0,${m[0][2]},${m[1][2]},0,1)`;
    return (x, y) => { x /= w; y /= h; const d = g * x + k * y + 1; return [(m[0][0] * x + m[0][1] * y + m[0][2]) / d, (m[1][0] * x + m[1][1] * y + m[1][2]) / d] };
  }
  const COLS = 7, ROWS = 4, CELL = 272, tiles = $('.tiles'), wall = $('.cleaning'); const narrow = matchMedia('(max-width: 820px), (max-width: 1100px) and (orientation: portrait)'); let onWall, pics = [], zoom = false, big = 0, far = .28, film = null, rest = [];
  function layout() {
    zoom = !still && !narrow.matches && innerHeight >= 560; haul.classList.toggle('zoom', zoom);
    for (const [sel, name] of [['.load', 'carriers'], ['.ride', 'car']]) {
      const s = $(sel), p = $('.panel', s), w = s.offsetWidth, d = D.fig[name], h = w * d.h / d.w, e = w * .004, q = d.quad.map(([x, y], i) => [x * w + (i % 3 ? e : -e), y * h + (i < 2 ? -e : e)]);
      const pw = Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]), ph = Math.hypot(q[3][0] - q[0][0], q[3][1] - q[0][1]); p.style.width = pw + 'px'; p.style.height = ph + 'px'; fit(p, pw, ph, q);
    }
    const W = wall.offsetWidth, H = wall.offsetHeight; onWall = fit({ style: {} }, COLS * CELL - 22, ROWS * CELL - 22, [[.41, .40], [1.05, .19], [1.05, 1.28], [.41, .93]].map(([x, y]) => [x * W, y * H])); paintWall();
    const box = el => ({ x: el.offsetLeft + el.offsetWidth / 2, y: el.offsetTop + el.offsetHeight / 2, w: el.offsetWidth, h: el.offsetHeight }); film = box(slot); rest = rooms.map(box);
    big = Math.min(innerWidth - 48, 1280, (innerHeight - 60 - 48) * film.w / film.h);
    const M = big / film.w; far = Math.max(.28, (innerWidth / 2 + 70 + rest[0].w * M / 2) / (Math.abs(rest[0].x - film.x) * M) - 1);          // rommene venter utenfor skjermen, også på de brede
  }

  // ---------- veggen, og støvsugeren som tar alt i kollasjen ----------
  const own = ['frog', 'flamingo', 'chameleon', 'orangutan', 'jellyfish', 'parrot', 'beetle', 'llama', 'angry-fish'].map(n => `img/${n}.webp`), pool = [...Array(39)].map((_, i) => `vegg/${String(i).padStart(2, '0')}.webp`);
  const list = [...Array(COLS * ROWS)].map((_, i) => i % 3 === 1 ? own[(i * 5 + (i / COLS | 0)) % 9] : pool[(i * 17 + 3) % 39]);
  new IntersectionObserver((e, o) => { if (e[0].isIntersecting) { o.disconnect(); pics = list.map(s => { const i = new Image(); i.onload = paintWall; i.src = s; return i }) } }, { rootMargin: '900px' }).observe(haul);
  let due = 0;
  function paintWall() { if (!due) due = requestAnimationFrame(() => {                  // veggen tegnes, rute for rute, så perspektivet blir likt i alle nettlesere
    due = 0; const W = wall.offsetWidth, H = wall.offsetHeight, x = tiles.getContext('2d'); tiles.width = W * 2; tiles.height = H * 2;
    pics.forEach((im, i) => {
      if (!im.naturalWidth) return; const u = i % COLS * CELL, v = (i / COLS | 0) * CELL, [a, b, d, e] = [onWall(u, v), onWall(u + 250, v), onWall(u, v + 250), onWall(u + 250, v + 250)].map(p => p.map(q => q * 2)), m = Math.min(im.naturalWidth, im.naturalHeight);
      x.save(); x.beginPath(); for (const p of [a, b, e, d]) x.lineTo(...p); x.clip(); x.setTransform((b[0] - a[0]) / m, ((b[1] - a[1]) + (e[1] - d[1])) / 2 / m, (d[0] - a[0]) / m, (d[1] - a[1]) / m * 1.03, a[0], a[1]); x.drawImage(im, (im.naturalWidth - m) * (im.src.includes('angry-fish') ? .88 : .5), (im.naturalHeight - m) / 2, m, m, 0, 0, m, m); x.restore();
    }) }) }
  const tip = () => { const r = $('.cleaning .fig').getBoundingClientRect(), [x, y] = D.fig.cleaner.tip[Grain.frame('cleaner')] || [1, .3]; return [r.left + x * r.width, r.top + y * r.height] };
  $('#all').onclick = async () => {
    if (wall._busy) return; wall._busy = true; const b = $('#all'), [tx, ty] = tip(), seen = r => r.bottom > 60 && r.top < innerHeight && r.width > 6;
    const all = [...$$('.t .panel, .t-pull .loot, .still, .swag').filter(e => !e._busy).map(e => ({ e, hide: () => e.classList.add('gone'), back: () => { e.classList.remove('gone'); e.classList.add('dusted') } })), ...$$('.cards img').filter(i => i.style.visibility !== 'hidden').map(e => ({ e, hide: () => e.style.opacity = 0, back: () => { e.style.opacity = ''; e.classList.add('dusted') } }))]
      .map(o => ({ ...o, r: o.e.getBoundingClientRect() })).filter(o => seen(o.r)).sort((p, q) => Math.hypot(p.r.left - tx, p.r.top - ty) - Math.hypot(q.r.left - tx, q.r.top - ty));
    for (const o of all) (o.e.closest('.loot'))._busy = true; b.disabled = true;
    const r = wall.getBoundingClientRect(), one = Heist.snap(pics[1], 260, 260), src = o => { const m = o.e.matches('img') ? o.e : $('img, video', o.e); return Heist.snap(m, o.r.width, o.r.height) };
    const jobs = [Heist.dissolve(tiles, r, tip, { front: .9, dur: .7, sway: 120, size: 2, dir: [-1, 0] })]; tiles.classList.add('gone');
    for (const o of all) { await wait(130); const s = src(o); o.hide(); jobs.push(Heist.dissolve(s, o.r, tip, { front: .75, dur: 1, sway: 240, size: 2.1 })) }
    await Promise.all(jobs); Heist.open(); await wait(420); Heist.receive(one, all.length + list.length, 'picture');
    await wait(2600); tiles.classList.remove('gone'); tiles.classList.add('dusted'); all.forEach(o => o.back()); await wait(460); tiles.classList.remove('dusted'); all.forEach(o => { o.e.classList.remove('dusted'); o.e.closest('.loot')._busy = false }); b.disabled = false; wall._busy = false;
  };

  // ---------- det som følger rullingen ----------
  const post = $('.t-post'), bag = $('.t-post .fig'), cards = $$('.cards img'), load = $('.load'), ride = $('.ride'), cat = $('#cat'), wire = $('.t-frame .fig'), one = $('.still'), crawl = $('.crawl');
  const SPOT = [[.115, .49], [.875, .47], [.075, .71], [.835, .68], [.925, .86], [.20, .87], [.745, .90]], turn = [-9, 8, -5, -7, 6, 8, -6], ORDER = [0, 1, 3, 2, 5, 4, 6]; let landed = 0, was = -1;
  function scene() {
    const vh = innerHeight, r = haul.getBoundingClientRect(); if (r.top > vh * 1.6 || r.bottom < -60) { if (!cat.paused) cat.pause(); return }
    const Z = r.height - vh, p = zoom ? clamp(-r.top / Z) : still ? 1 : clamp((vh - r.top) / vh), e = zoom ? ease(part(p, .05, .88)) : 1, out = still ? 0 : clamp((vh - r.bottom) / vh);          // e: hvor langt filmen er på vei inn i kollasjen. out: kollasjen er på vei ut av skjermen
    if (zoom && e < 1) {
      const m = Math.pow(big / film.w, 1 - e), push = 1 + far * (1 - e), cx = mix(board.offsetWidth / 2, film.x, e), cy = mix(board.offsetHeight / 2, film.y, e); haul.classList.add('moving');
      screen.style.cssText = `width:${big}px;height:${big * film.h / film.w}px;transform:translate(${cx - film.w * m / 2 - (film.x - film.w / 2)}px,${cy - film.h * m / 2 - (film.y - film.h / 2)}px) scale(${film.w * m / big})`;
      rooms.forEach((t, i) => { const b = rest[i]; t.style.transform = `translate(${cx + (b.x - film.x) * m * push - b.x}px,${cy + (b.y - film.y) * m * push - b.y}px) scale(${m})` });
    } else if (haul.classList.contains('moving') || was < 0) { haul.classList.remove('moving'); screen.style.cssText = ''; rooms.forEach(t => t.style.transform = '') }
    was = e; if (still) { place(1, 0); return }
    const gang = el => { if (zoom) return [e, out]; const b = el.closest('.t').getBoundingClientRect(); return [clamp((vh - b.top) / Math.max(vh * .3, b.height * 1.15)), clamp((vh * .16 - b.top) / (vh * .5))] };
    let [inn, ut] = gang(load); load.style.transform = `translateX(${mix(-70, 0, ease(part(inn, .1, 1))) + ut * 26}%)`;
    [inn, ut] = gang(ride); const q = part(inn, .3, 1); ride.style.transform = `translateX(${mix(-125, 0, 1 - (1 - q) ** 3) + ut * ut * 260}%)`;
    [inn, ut] = gang(wire); const w = part(inn, .3, .78), up = ease(part(inn, .8, 1)), H = wire.offsetHeight, dip = H * .12, away = ut * H * .6;          // tyven fires ned til stripen, tar ruten og heises litt opp igjen
    wire.style.transform = `translateY(${mix(-H * 1.1, dip, 1 - (1 - w) ** 3) - up * dip - away}px)`; one.style.transform = `translateY(${(1 - up) * dip * .75 - away}px) rotate(${mix(-3, 5, up)}deg) scale(${mix(.875, 1, up)})`;
    [inn, ut] = gang(crawl); crawl.style.transform = `translateX(${mix(-75, 0, 1 - (1 - inn) ** 2) + ut * 45}%)`;
    place(...gang(post)); const on = r.bottom > 0 && r.top < vh * .6; if (on && cat.paused) cat.play().catch(() => {}); else if (!on && !cat.paused) cat.pause();
  }
  function place(inn, out) {
    const W = post.offsetWidth, H = post.offsetHeight, bh = bag.offsetHeight, cw = cards[0].offsetWidth, ch = cw * 1.25, lip = H - bh * (1 - .612); let n = 0;
    cards.forEach((c, i) => {
      const k = ORDER.indexOf(i), q = clamp((out - .06 - k * .07) / .16), e = q * q * (3 - 2 * q), x0 = SPOT[i][0] * W, y0 = SPOT[i][1] * H, x = mix(x0, W / 2, Math.pow(e, .8)), y = mix(y0, lip + ch * .3, Math.pow(e, 1.7)) - Math.sin(Math.PI * Math.min(q * 1.15, 1)) * H * (.12 + (SPOT[i][1] - .4) * .5), s = mix(1, .8, e), bot = y + ch * s / 2, cut = q > .45 ? clamp((bot - lip) / (ch * s)) : 0;
      c.style.transform = `translate(${x - cw / 2}px,${y - ch / 2}px) rotate(${turn[i] * (1 - e)}deg) scale(${s})`; c.style.clipPath = cut > 0 ? `inset(0 0 ${cut * 100}% 0)` : ''; c.style.visibility = q >= 1 ? 'hidden' : ''; c.style.zIndex = q > 0 ? 9 : 1; if (q >= 1) n++;
    });
    if (n > landed && !still) bag.animate([{ transform: 'translateX(-50%) scale(1.035,.955)' }, { transform: 'translateX(-50%) scale(.99,1.015)', offset: .5 }, { transform: 'translateX(-50%)' }], { duration: 340, easing: 'ease-out' }); landed = n;
  }
  let q = false; addEventListener('scroll', () => { if (!q) { q = true; requestAnimationFrame(() => { q = false; scene() }) } }, { passive: true });
  const again = () => { screen.style.cssText = ''; rooms.forEach(t => t.style.transform = ''); was = -1; layout(); scene() }; addEventListener('resize', again); again(); addEventListener('load', again);

  // ---------- sirenen ----------
  const player = $('.player'), wave = $('canvas', player), wx = wave.getContext('2d'), au = $('audio', player), cone = $('.cone'), E = D.siren, stops = [[21, 201, 233], [58, 92, 255], [150, 48, 255], [255, 44, 150], [255, 110, 30]];
  const hue = t => { t = clamp(t) * 4; const i = Math.min(3, t | 0), f = t - i; return `rgb(${stops[i].map((v, j) => Math.round(mix(v, stops[i + 1][j], f)))})` };
  const DOT = [...Array(5200)].map(() => [Math.random(), Math.random() ** .8 * (Math.random() < .5 ? -1 : 1), 2.6 + Math.random() * 3]), level = () => E[Math.min(239, au.currentTime / (au.duration || 4.24) * 240 | 0)] || 0;
  let on = false;
  function paint() {
    const p = au.currentTime / (au.duration || 4.24), W = wave.width, H = wave.height; wx.clearRect(0, 0, W, H);
    for (const [x, y, s] of DOT) { const e = E[x * 239 | 0]; wx.fillStyle = x < p || !on && !p ? hue(x) : '#8a8a8a'; wx.fillRect(x * W, H / 2 + y * e * H * .46, s, s) }
    if (on || p) { wx.fillStyle = '#fff'; wx.fillRect(p * W - 3, 0, 7, H) }
  }
  function bars(t) {                                                        // fargene blir i høyttaleren, aldri over hånden
    const r = cone.getBoundingClientRect(); if (r.bottom < 0 || r.top > innerHeight) return; const dpr = Math.min(devicePixelRatio || 1, 2), w = Math.round(cone.offsetWidth * dpr), h = Math.round(cone.offsetHeight * dpr); if (cone.width !== w) { cone.width = w; cone.height = h }
    const x = cone.getContext('2d'), k = w / 1820, beat = (t / 706) % 1, a = on ? .35 + .65 * level() : .42 + .40 * Math.exp(-beat * 2.8), T = Math.floor(t / 80); x.clearRect(0, 0, w, h); if (still && !on) return;
    const at = (th, q) => { const cx = mix(1380, 1344, q), cy = mix(757, 764, q), X = Math.cos(th) * mix(38, 118, q), Y = Math.sin(th) * mix(54, 174, q), v = -.052; return [(X * Math.cos(v) - Y * Math.sin(v) + cx) * k, (X * Math.sin(v) + Y * Math.cos(v) + cy) * k] };
    for (let i = 0; i < 60; i++) { const th = i / 60 * 6.28318, n = Math.sin(i * 12.9898 + T * 78.233) * 43758.5453, l = clamp(a * (.45 + .75 * (n - Math.floor(n))), .06, .98), [x0, y0] = at(th, 0), [x1, y1] = at(th, l); x.strokeStyle = hue(1 - Math.abs(1 - ((i / 60 + .62) % 1) * 2)); x.lineWidth = Math.hypot(...at(th + .052, l * .6).map((v, j) => v - at(th - .052, l * .6)[j])) * .66; x.beginPath(); x.moveTo(x0, y0); x.lineTo(x1, y1); x.stroke() }
  }
  let lt = 0; (function run(t) { requestAnimationFrame(run); if (t - lt < 38 || document.hidden) return; lt = t; if (on) paint(); bars(t) })(0);
  const stop = () => { on = false; player.classList.remove('on'); $('#siren').setAttribute('aria-label', 'Play siren, getting closer.wav'); paint() };
  $('#siren').onclick = () => { if (on) { au.pause(); return stop() } if (au.ended) au.currentTime = 0; movie.pause(); on = true; player.classList.add('on'); $('#siren').setAttribute('aria-label', 'Pause'); au.volume = .8; au.play().catch(stop) };
  movie.addEventListener('play', () => { if (on) { au.pause(); stop() } });
  au.addEventListener('ended', () => { au.currentTime = 0; stop() }); player.addEventListener('grabbed', () => { au.pause(); stop() }); paint();

  // ---------- klokka i menylinjen ----------
  const clock = $('.macbar time'), tikk = () => { const d = new Date(); clock.textContent = d.toLocaleDateString('en-US', { weekday: 'short' }) + ' ' + d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); setTimeout(tikk, 60100 - d % 60000) }; tikk();

  // ---------- bagasjerommet ----------
  $('.pile').append(...['llama', 'jellyfish', 'parrot', 'frog', 'angry-fish', 'chameleon', 'orangutan', 'beetle', 'flamingo'].map((n, i) => { const m = new Image(); m.src = `img/${n}.webp`; m.alt = ''; m.loading = 'lazy'; m.draggable = false; m.style.cssText = `left:${i * 11 - (n === 'angry-fish' ? 3 : .5)}%;z-index:${[1, 3, 2, 4, 5, 3, 4, 2, 1][i]};transform:translateY(${[12, 22, 8, 26, 44, 18, 6, 24, 10][i]}%) rotate(${[-8, 5, -4, 7, -3, 9, -6, 4, 8][i]}deg)`; if (n === 'angry-fish') m.className = 'wide'; return m }));

  // ---------- trykk på Download: siden går til det som skjer videre, for der står det at Mac-en stopper appen. Vanlig rulling, for et sidebytte kan avbryte nedlastingen ----------
  if (navigator.maxTouchPoints > 1 && navigator.share) {          // på mobil er filen til ingen nytte. Samme knapp som på de andre sidene
    const send = () => navigator.share({ title: 'Grabbit for Mac', url: location.href.split('#')[0] }).catch(() => {}), top = $('#bar [data-get]');
    for (const p of $$('.actions')) p.replaceChildren(Object.assign(document.createElement('button'), { className: 'btn', type: 'button', textContent: 'Send this to your Mac', onclick: send }), ...$$('[data-film]', p));
    top.href = '#get'; delete top.dataset.get;
  }
  $$('[data-get]').forEach(a => a.addEventListener('click', e => { if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return; setTimeout(() => $('#install').scrollIntoView({ behavior: still ? 'auto' : 'smooth' }), 800) }));

  // ---------- siste versjon: lenkene peker rett på filen ----------
  fetch('https://api.github.com/repos/wiltrus/grabbit/releases/latest').then(r => r.ok ? r.json() : null).then(j => { if (!j) return; for (const a of $$('[data-get]')) { const f = j.assets.find(f => f.name.endsWith(a.dataset.get + '.dmg')); if (f) a.href = f.browser_download_url } $('#version').textContent = j.tag_name.replace(/^v/, '') }).catch(() => {});
})();
