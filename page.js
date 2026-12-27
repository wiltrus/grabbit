// Scenene: filmen, bilen, bagen, sirenen, veggen og nedlastingen
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)], D = GRABBIT, { still } = Grain, { wait } = Heist, clamp = (x, a = 0, b = 1) => Math.min(Math.max(x, a), b), mix = (a, b, t) => a + (b - a) * t;

  // ---------- titlene brennes inn ----------
  if (!still) { const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target) } }), { rootMargin: '0px 0px -8% 0px' }); $$('h2').forEach(h => { h.classList.add('burn'); io.observe(h) }) }

  // ---------- filmen ----------
  const movie = $('#movie'), screen = $('.screen'), roll = () => { screen.classList.add('playing'); screen.scrollIntoView({ behavior: still ? 'auto' : 'smooth', block: 'center' }); movie.controls = true; movie.play().catch(() => {}) };
  movie.controls = false; $('#play').onclick = roll; movie.addEventListener('ended', () => { screen.classList.remove('playing'); movie.controls = false; movie.load() });
  $$('[data-film]').forEach(a => a.addEventListener('click', e => { e.preventDefault(); roll() }));

  // ---------- et bilde lagt inn i en ramme som ikke er helt rett ----------
  function fit(el, w, h, q) {                                               // matrisen som legger w×h på fire hjørner
    const [[x0, y0], [x1, y1], [x2, y2], [x3, y3]] = q, dx1 = x1 - x2, dx2 = x3 - x2, dx3 = x0 - x1 + x2 - x3, dy1 = y1 - y2, dy2 = y3 - y2, dy3 = y0 - y1 + y2 - y3, n = dx1 * dy2 - dx2 * dy1, g = (dx3 * dy2 - dx2 * dy3) / n, k = (dx1 * dy3 - dx3 * dy1) / n;
    const m = [[x1 - x0 + g * x1, x3 - x0 + k * x3, x0], [y1 - y0 + g * y1, y3 - y0 + k * y3, y0], [g, k, 1]];
    el.style.transform = `matrix3d(${m[0][0] / w},${m[1][0] / w},0,${m[2][0] / w},${m[0][1] / h},${m[1][1] / h},0,${m[2][1] / h},0,0,1,0,${m[0][2]},${m[1][2]},0,1)`;
    return (x, y) => { x /= w; y /= h; const d = g * x + k * y + 1; return [(m[0][0] * x + m[0][1] * y + m[0][2]) / d, (m[1][0] * x + m[1][1] * y + m[1][2]) / d] };
  }
  const tiles = $('.tiles'), wall = $('.cleaning'); let onWall;
  function layout() {
    for (const [sel, name] of [['.load', 'carriers'], ['.ride', 'car']]) {
      const s = $(sel), p = $('.panel', s), w = s.offsetWidth, d = D.fig[name], h = w * d.h / d.w, e = w * .004, q = d.quad.map(([x, y], i) => [x * w + (i % 3 ? e : -e), y * h + (i < 2 ? -e : e)]);
      const pw = Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]), ph = Math.hypot(q[3][0] - q[0][0], q[3][1] - q[0][1]); p.style.width = pw + 'px'; p.style.height = ph + 'px'; fit(p, pw, ph, q);
    }
    const W = wall.offsetWidth, H = wall.offsetHeight, tall = W / H < 1.4;
    onWall = fit(tiles, 2970, 1620, (tall ? [[.42, .30], [1.9, -.18], [1.9, 1.05], [.42, .80]] : [[.415, .235], [1.07, -.15], [1.07, 1.13], [.415, .80]]).map(([x, y]) => [x * W, tall ? H - (1 - y) * W * 1.16 : y * H]));
  }

  // ---------- veggen: 66 bilder, og støvsugeren som tar alle ----------
  const own = ['frog', 'flamingo', 'chameleon', 'orangutan', 'jellyfish', 'parrot', 'beetle', 'llama', 'angry-fish'].map(n => `img/${n}.webp`), pool = [...Array(39)].map((_, i) => `vegg/${String(i).padStart(2, '0')}.webp`);
  const list = [...Array(66)].map((_, i) => i % 11 === (i / 11 | 0) * 3 % 11 || i % 7 === 3 ? own[(i * 5 + (i / 11 | 0)) % 9] : pool[(i * 17 + 3) % 39]);
  new IntersectionObserver((e, o) => { if (e[0].isIntersecting) { o.disconnect(); tiles.append(...list.map(s => { const i = new Image(260, 260); i.alt = ''; i.draggable = false; i.src = s; return i })) } }, { rootMargin: '900px' }).observe(wall);
  function wallShot() {                                                     // veggen tegnet flatt, i samme perspektiv som på siden
    const c = document.createElement('canvas'), W = wall.offsetWidth, H = wall.offsetHeight; c.width = W; c.height = H; const x = c.getContext('2d');
    $$('img', tiles).forEach((im, i) => {
      if (!im.naturalWidth) return; const u = i % 11 * 272, v = (i / 11 | 0) * 273.7, a = onWall(u, v), b = onWall(u + 250, v), d = onWall(u, v + 251), m = Math.min(im.naturalWidth, im.naturalHeight), e = onWall(u + 250, v + 251);
      x.save(); x.beginPath(); for (const p of [a, b, e, d]) x.lineTo(...p); x.clip(); x.setTransform((b[0] - a[0]) / m, ((b[1] - a[1]) + (e[1] - d[1])) / 2 / m, (d[0] - a[0]) / m, (d[1] - a[1]) / m * 1.03, a[0], a[1]); x.drawImage(im, (im.naturalWidth - m) * parseFloat(getComputedStyle(im).objectPosition) / 100, (im.naturalHeight - m) / 2, m, m, 0, 0, m, m); x.restore();
    }); return c;
  }
  const tip = () => { const r = $('.cleaning .fig').getBoundingClientRect(), [x, y] = D.fig.cleaner.tip[Grain.frame('cleaner')] || [1, .3]; return [r.left + x * r.width, r.top + y * r.height] };
  $('#all').onclick = async () => {
    if (wall._busy) return; wall._busy = true; wall.classList.add('busy'); await wait(260);
    const s = wallShot(), r = wall.getBoundingClientRect(), one = Heist.snap(tiles.children[12], 260, 260); tiles.classList.add('gone');
    await Heist.dissolve(s, r, tip, { front: 2.3, dur: 1.25, sway: 220, size: 2.7, dir: [-1, 0], inn: wall }); Heist.open(); await wait(420); Heist.receive(one, 66, 'picture');
    await wait(2200); tiles.classList.remove('gone'); tiles.classList.add('dusted'); await wait(460); tiles.classList.remove('dusted'); wall.classList.remove('busy'); wall._busy = false;
  };

  // ---------- det som følger rullingen ----------
  const post = $('.post'), stick = $('.stick'), bagging = $('.bagging'), bag = $('.bag'), cards = $$('.cards img'), load = $('.load'), ride = $('.ride'), cat = $('#cat'); let landed = 0;
  const LIP = .612, turn = [-7, 5, -4, 6, 5, -6, 8], SPOT = [[-.40, .02], [-.235, .07], [-.345, .53], [-.19, .56], [.215, .03], [.385, .09], [.29, .55]], FAN = [[-.36, 0], [-.12, .02], [.12, 0], [.36, .03], [-.30, .27], [0, .29], [.30, .27]];   // to klynger, så ansiktet hans synes
  function scene() {
    const vh = innerHeight, through = el => { const r = el.getBoundingClientRect(); return (vh - r.top) / (vh + r.height) };
    let t = through(load.parentNode); if (t > -.1 && t < 1.1) load.style.transform = still ? '' : `translateX(${innerWidth < 820 ? mix(34, -14, clamp(t)) : mix(11.5, -11.5, clamp(t))}vw)`;
    t = through(ride.parentNode); if (t > -.1 && t < 1.1) { const q = (clamp(t) - .52) * 2.1; ride.style.transform = still ? '' : `translateX(${Math.sign(q) * Math.pow(Math.abs(q), 2.3) * 128}vw)`; if (!still && cat.paused && t > 0 && t < 1) cat.play().catch(() => {}) } else if (!cat.paused) cat.pause();
    const r = post.getBoundingClientRect(); if (r.top > vh || r.bottom < 0) return;
    const p = still ? 0 : clamp(-r.top / (r.height - stick.offsetHeight)), W = bagging.offsetWidth, H = bagging.offsetHeight, bh = bag.offsetHeight, cw = cards[0].offsetWidth, ch = cw * 1.25, lip = H - bh * (1 - LIP), at = W < 820 ? FAN : SPOT; let n = 0;
    cards.forEach((c, i) => {
      const q = clamp((p - .10 - i * .108) / .15), e = q * q * (3 - 2 * q), x0 = at[i][0] * Math.min(W, 1700), y0 = at[i][1] * (H - 20), hop = W < 820 ? .02 : .10;                              // på mobil ligger teksten rett over
      const x = x0 * (1 - Math.pow(e, .8)), up = -Math.sin(Math.PI * Math.min(q * 1.15, 1)) * H * (hop + at[i][1] * .5), y = mix(y0, lip + ch * .16, Math.pow(e, 1.7)) + up, s = mix(1, Math.min(.92, bh * .34 / cw), e), a = turn[i] * (1 - e), cy = y + ch / 2, bot = cy + ch * s / 2, cut = q > .45 ? clamp((bot - lip) / (ch * s)) : 0;
      c.style.transform = `translate(${x - cw / 2}px,${y}px) rotate(${a}deg) scale(${s})`; c.style.clipPath = cut > 0 ? `inset(0 0 ${cut * 100}% 0)` : ''; c.style.visibility = q >= 1 ? 'hidden' : ''; c.style.zIndex = q > 0 ? 9 : 1; if (q >= 1) n++;
    });
    if (n > landed && !still) bag.animate([{ transform: 'translateX(-50%) scale(1.035,.955)' }, { transform: 'translateX(-50%) scale(.99,1.015)', offset: .5 }, { transform: 'translateX(-50%)' }], { duration: 340, easing: 'ease-out' }); landed = n;
  }
  let q = false; addEventListener('scroll', () => { if (!q) { q = true; requestAnimationFrame(() => { q = false; scene() }) } }, { passive: true });
  addEventListener('resize', () => { layout(); scene() }); layout(); scene(); addEventListener('load', () => { layout(); scene() });

  // ---------- sirenen ----------
  const player = $('.player'), wave = $('canvas', player), wx = wave.getContext('2d'), au = $('audio', player), clock = $('time', player), cone = $('.cone'), E = D.siren, stops = [[21, 201, 233], [58, 92, 255], [150, 48, 255], [255, 44, 150], [255, 110, 30]];
  const hue = t => { t = clamp(t) * 4; const i = Math.min(3, t | 0), f = t - i; return `rgb(${stops[i].map((v, j) => Math.round(mix(v, stops[i + 1][j], f)))})` };
  const DOT = [...Array(5200)].map(() => [Math.random(), Math.random() ** .8 * (Math.random() < .5 ? -1 : 1), 1.4 + Math.random() * 2.2]), level = () => E[Math.min(239, au.currentTime / (au.duration || 4.24) * 240 | 0)] || 0;
  let on = false;
  function paint() {
    const p = au.currentTime / (au.duration || 4.24), W = wave.width, H = wave.height; wx.clearRect(0, 0, W, H);
    for (const [x, y, s] of DOT) { const e = E[x * 239 | 0]; wx.fillStyle = x < p || !on && !p ? hue(x) : '#8a8a8a'; wx.fillRect(x * W, H / 2 + y * e * H * .46, s, s) }
    if (on || p) { wx.fillStyle = '#fff'; wx.fillRect(p * W - 2, 0, 5, H) } clock.textContent = '0:0' + Math.floor(au.currentTime);
  }
  function bars(t) {                                                        // fargene blir i høyttaleren, aldri over hånden
    const f = D.fig.listener, r = cone.getBoundingClientRect(); if (r.bottom < 0 || r.top > innerHeight) return; const dpr = Math.min(devicePixelRatio || 1, 2), w = Math.round(cone.offsetWidth * dpr), h = Math.round(cone.offsetHeight * dpr); if (cone.width !== w) { cone.width = w; cone.height = h }
    const x = cone.getContext('2d'), k = w / 1820, beat = (t / 706) % 1, a = on ? .35 + .65 * level() : .42 + .40 * Math.exp(-beat * 2.8), T = Math.floor(t / 80); x.clearRect(0, 0, w, h); if (still && !on) return;
    const at = (th, q) => { const cx = mix(1380, 1344, q), cy = mix(757, 764, q), X = Math.cos(th) * mix(38, 118, q), Y = Math.sin(th) * mix(54, 174, q), v = -.052; return [(X * Math.cos(v) - Y * Math.sin(v) + cx) * k, (X * Math.sin(v) + Y * Math.cos(v) + cy) * k] };
    for (let i = 0; i < 60; i++) { const th = i / 60 * 6.28318, n = Math.sin(i * 12.9898 + T * 78.233) * 43758.5453, l = clamp(a * (.45 + .75 * (n - Math.floor(n))), .06, .98), [x0, y0] = at(th, 0), [x1, y1] = at(th, l); x.strokeStyle = hue(1 - Math.abs(1 - ((i / 60 + .62) % 1) * 2)); x.lineWidth = Math.hypot(...at(th + .052, l * .6).map((v, j) => v - at(th - .052, l * .6)[j])) * .66; x.beginPath(); x.moveTo(x0, y0); x.lineTo(x1, y1); x.stroke() }
  }
  let lt = 0; (function run(t) { requestAnimationFrame(run); if (t - lt < 38 || document.hidden) return; lt = t; if (on) paint(); bars(t) })(0);
  const stop = () => { on = false; player.classList.remove('on'); $('#siren').setAttribute('aria-label', 'Play siren, getting closer.wav'); paint() };
  $('#siren').onclick = () => { if (on) { au.pause(); return stop() } if (au.ended) au.currentTime = 0; movie.pause(); on = true; player.classList.add('on'); $('#siren').setAttribute('aria-label', 'Pause'); au.volume = .8; au.play().catch(stop) };
  movie.addEventListener('play', () => { if (on) { au.pause(); stop() } });
  au.addEventListener('ended', () => { au.currentTime = 0; stop() }); player.addEventListener('grabbed', () => { au.pause(); stop() }); paint();

  // ---------- bagasjerommet ----------
  $('.pile').append(...['llama', 'jellyfish', 'parrot', 'frog', 'angry-fish', 'chameleon', 'orangutan', 'beetle', 'flamingo'].map((n, i) => { const m = new Image(); m.src = `img/${n}.webp`; m.alt = ''; m.loading = 'lazy'; m.draggable = false; m.style.cssText = `left:${i * 11 - (n === 'angry-fish' ? 3 : .5)}%;z-index:${[1, 3, 2, 4, 5, 3, 4, 2, 1][i]};transform:translateY(${[12, 22, 8, 26, 44, 18, 6, 24, 10][i]}%) rotate(${[-8, 5, -4, 7, -3, 9, -6, 4, 8][i]}deg)`; if (n === 'angry-fish') m.className = 'wide'; return m }));

  // ---------- siste versjon: lenkene peker rett på filen ----------
  fetch('https://api.github.com/repos/wiltrus/grabbit/releases/latest').then(r => r.ok ? r.json() : null).then(j => { if (!j) return; for (const a of $$('[data-get]')) { const f = j.assets.find(f => f.name.endsWith(a.dataset.get + '.dmg')); if (f) a.href = f.browser_download_url } $('#version').textContent = j.tag_name.replace(/^v/, '') }).catch(() => {});
})();
