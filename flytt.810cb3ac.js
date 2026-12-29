// Flyttingen: vinduet i DMG-en, som kan prøves på siden. Dra kaninen til Applications, og klikk de tre knappene Mac-en viser
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)], sec = $('.move'); if (!sec) return;
  const { still } = Grain, { wait } = Heist, app = $('#app'), apps = $('.apps'), steps = $$('.clicks li'), goes = steps.map(l => $('.go', l)), said = $('#said'), mix = (a, b, t) => a + (b - a) * t;
  let step = 0, mode = 'home', at = [0, 0], run = 0, drag = null, touched = false;

  // ---------- potesporene, samme bue som i DMG-en ----------
  const paws = $('.paws'), arc = t => [[2, 78], [135, -28], [268, 78]].reduce((p, q, i) => [0, 1].map(k => p[k] + q[k] * [(1 - t) ** 2, 2 * (1 - t) * t, t * t][i]), [0, 0]);
  paws.innerHTML = [...Array(6)].map((_, i) => {
    const t = (i + .5) / 6, [x, y] = arc(t), [a, b] = arc(t + .01), v = Math.atan2(b - y, a - x) * 180 / Math.PI + 90, s = 1 + .5 * Math.sin(Math.PI * t);
    return `<g transform="translate(${x} ${y}) rotate(${v}) translate(${i % 2 ? 6 : -6} 0) scale(${s})"><ellipse cy="5" rx="7" ry="6"/><ellipse cx="-8" cy="-4" rx="2.6" ry="4" transform="rotate(-18 -8 -4)"/><ellipse cx="-2.800" cy="-9" rx="2.600" ry="4.200"/><ellipse cx="2.800" cy="-9" rx="2.600" ry="4.200"/><ellipse cx="8" cy="-4" rx="2.600" ry="4" transform="rotate(18 8 -4)"/></g>`;
  }).join('');
  const prints = [...paws.children]; let beat = 0; const lit = n => prints.forEach((g, i) => g.classList.toggle('on', i < n)); if (still) lit(6);

  // ---------- kaninen ----------
  const put = (x, y, r = 0, s = 1) => { at = [x, y, r, s]; app.style.transform = x || y ? `translate(${x}px,${y}px) rotate(${r}deg) scale(${s})` : '' };
  const mouth = () => { const a = app.offsetLeft + app.offsetWidth / 2, b = app.offsetTop + app.offsetWidth / 2; return [apps.offsetLeft + apps.offsetWidth * .52 - a, apps.offsetTop - app.offsetWidth * .28 - b] };          // rett over åpningen i mappen
  const go = (ms, f) => new Promise(ok => { const me = run, t0 = performance.now(); (function tick(t) { if (me !== run) return ok(false); const p = Math.min(1, Math.max(0, (t - t0) / ms)); f(p); p < 1 ? requestAnimationFrame(tick) : ok(true) })(t0) });
  const leap = (to, ms, lift) => { const [x0, y0, r0] = [at[0], at[1], at[2] || 0], [x1, y1] = to, out = Math.abs(x1) > Math.abs(x0), dir = Math.sign(x1 - x0) || 1; return go(ms, p => { const q = out ? p ** 4 : 1 - (1 - p) ** 4; put(mix(x0, x1, p), mix(y0, y1, q) - lift * Math.abs(Math.sin(p * Math.PI * 2)), mix(r0, 0, p) + dir * Math.sin(p * Math.PI * 4) * -7, 1 - .2 * Math.sin(p * Math.PI) ** .5); if (!still) lit(Math.round((out ? p : 1 - p) * 6)) }) };          // to hopp langs sporene, under teksten
  async function dive() {                                                    // ned i mappen, og ørene opp igjen
    const [x, y, r] = at; app.classList.add('in'); apps.classList.add('open'); const h = apps.offsetHeight * .82;
    if (!await go(still ? 1 : 230, p => put(x, y + h * p * p, r * (1 - p), 1 - .34 * p))) return false;
    app.classList.add('away'); apps.classList.remove('open'); apps.classList.add('has', 'thud'); setTimeout(() => apps.classList.remove('thud'), 320); return true;
  }
  async function toFolder(show) {
    const me = ++run; mode = 'fly'; app.classList.add('fly'); const u = app.offsetWidth;
    if (!still) { await go(130, p => put(at[0], at[1] + u * .012 * Math.sin(p * Math.PI), at[2] || 0, 1 - .07 * Math.sin(p * Math.PI))); if (me !== run) return; if (!await leap(mouth(), 860, u * .1)) return } else put(...mouth());
    if (!await dive()) return; if (show) return true; landed(); return true;
  }
  async function home(quick) {
    const me = ++run, u = app.offsetWidth; apps.classList.remove('has', 'open'); app.classList.remove('away', 'in', 'held'); app.classList.add('fly'); mode = 'fly';
    if (!quick && !still) { put(...mouth()); await leap([0, 0], 800, u * .1); if (me !== run) return }
    put(0, 0); app.classList.remove('fly'); mode = 'home';
  }
  const landed = () => { mode = 'in'; if (!still) lit(6); if (!step) set(1); said.textContent = 'Grabbit is in Applications. Now your Mac stops it. Click Done.' };

  // ---------- dra den, trykk på den, eller Enter ----------
  const over = () => { const a = $('img', app).getBoundingClientRect(), b = apps.getBoundingClientRect(), x = (a.left + a.right) / 2, y = (a.top + a.bottom) / 2, k = a.width * .35; return x > b.left - k && x < b.right + k && y > b.top - k * 1.6 && y < b.bottom + k };
  app.addEventListener('pointerdown', e => { if (e.button || mode === 'in' || app.classList.contains('in')) return; touched = true; run++; app.setPointerCapture(e.pointerId); drag = { x: e.clientX - at[0], y: e.clientY - at[1], sx: e.clientX, sy: e.clientY, far: false }; app.classList.add('held'); app.classList.remove('fly') });
  app.addEventListener('pointermove', e => {
    if (!drag) return; if (!drag.far && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < 5) return; drag.far = true; mode = 'drag';
    const x = e.clientX - drag.x, r = Math.max(-16, Math.min(16, (x - at[0]) * .9)); put(x, e.clientY - drag.y, mix(at[2] || 0, r, .3), 1.04); apps.classList.toggle('open', over()); if (!still) lit(Math.round(Math.max(0, Math.min(1, x / mouth()[0])) * 6));
  });
  const drop = async e => {
    if (!drag) return; const d = drag; drag = null; app.classList.remove('held'); if (e.type === 'pointercancel' || d.far && !over()) { apps.classList.remove('open'); run++; const [x, y, r] = at; mode = 'fly'; await go(still ? 1 : 340, p => { const k = 1 - (1 - p) ** 3; put(x * (1 - k), y * (1 - k), r * (1 - k)) }); if (at[0] === 0) { mode = 'home'; if (!still) lit(0) } return }
    if (!d.far) return toFolder(); run++; app.classList.add('fly'); const me = run, [x, y, r] = at, m = mouth(); if (!await go(still ? 1 : 150, p => put(mix(x, m[0], p), mix(y, m[1], p), r * (1 - p)))) return; if (me === run && await dive()) landed();
  };
  app.addEventListener('pointerup', drop); app.addEventListener('pointercancel', drop);
  app.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && !e.repeat && mode === 'home') { e.preventDefault(); touched = true; toFolder() } });
  app.addEventListener('click', e => { if (!e.detail && mode === 'home') { touched = true; toFolder() } });          // skjermlesere
  apps.addEventListener('click', () => { if (mode === 'in') { touched = true; set(0); home() } });                   // ta den ut igjen og prøv på nytt

  // ---------- de tre klikkene ----------
  function set(n) { step = n; sec.classList.toggle('passed', n > 3); steps.forEach((l, i) => { l.classList.toggle('done', i < n - 1); l.classList.toggle('next', i === n - 1) }); if (n < 4) $$('.pw', sec).forEach(p => p.replaceWith(p._was)) }
  const shake = el => { el.classList.remove('shake'); void el.offsetWidth; el.classList.add('shake'); setTimeout(() => el.classList.remove('shake'), 340) };
  goes.forEach((b, i) => b.addEventListener('click', async () => {
    touched = true; if (i < step - 1 || b._busy) return; if (i > step - 1) return shake(step ? steps[step - 1] : app);          // først kaninen, så knappene i rekkefølge
    if (i < 2) { set(step + 1); said.textContent = ['Next, open Privacy & Security in System Settings, scroll down to Security and click Open Anyway.', 'Click Open Anyway again and type your Mac password.'][i]; return }
    b._busy = true; const line = $('span', steps[2]), dots = document.createElement('span'); dots.className = 'pw'; dots._was = line; line.replaceWith(dots); steps[2].classList.remove('next');
    for (let n = 1; n < 9; n++) { dots.textContent = 'Password: ' + '•'.repeat(n); if (!still) await wait(75 + (n * 37) % 60) } await wait(still ? 0 : 260); b._busy = false; if (step === 3) { set(4); past(); said.textContent = 'It’s in.' }
  }));
  $$('.clicks .no').forEach(b => { const was = b.textContent; b.addEventListener('click', () => { if (b._t) return; touched = true; b.textContent = 'Not that one'; shake(b.closest('li')); b._t = setTimeout(() => { b.textContent = was; b._t = 0 }, 1300) }) });

  // På en Mac går veien rett til riktig sted i Systeminnstillinger. Nettleseren spør først.
  if (/Mac/.test(navigator.platform) && navigator.maxTouchPoints < 2) $('#there').innerHTML = 'Open <a href="x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Security"><b>Privacy &amp; Security</b></a> in System Settings.';

  // ---------- vakten ser en annen vei, og tyven kryper forbi bak beina ----------
  const guard = $('.off', sec), sneak = $('.sneak', sec), D = GRABBIT.fig['guard-off'];
  function past() {
    const tile = $('.m-guard').getBoundingClientRect(); if (tile.bottom < innerHeight * .4) scrollTo({ top: scrollY + tile.top - 76, behavior: still ? 'auto' : 'smooth' });          // på mobil ligger vakten over skjermen
    const F = guard._f, v = F && F.v; if (still) return; F.mat = 1; if (v) v.currentTime = 0;
    const W = sneak.parentNode.offsetWidth, w = sneak.offsetWidth, x = sneak.offsetLeft; sneak.animate([{ transform: `translateX(${-x - w * 1.02}px)` }, { transform: `translateX(${W - x + 4}px)` }], { duration: 7600, delay: 900, fill: 'both', easing: 'linear' });
    if (v) (function hold() { if (step < 4) return; if (v.currentTime > D.n / GRABBIT.fps - .14) v.currentTime = D.tail / GRABBIT.fps; requestAnimationFrame(hold) })();
  }

  new IntersectionObserver(() => { const a = $('.macbar time'), b = $('.mac time', sec); if (a && b) b.textContent = a.textContent }).observe($('.m-first'));          // samme klokke som i kollasjen

  // ---------- øynene i mørket: de følger pekeren, blunker, og ser seg rundt når det ikke er noen peker ----------
  const peep = $('.peep'), EYE = [[153, 110], [349, 110]], foto = new Image(); let px = 0, py = 0, tx = 0, ty = 0, mouse = 0, blink = 0, nextBlink = 2400, nextLook = 0, lastEye = 0, eyeSeen = false;
  addEventListener('pointermove', e => { if (e.pointerType !== 'mouse') return; mouse = performance.now(); const r = peep.getBoundingClientRect(), dx = e.clientX - r.left - r.width / 2, dy = e.clientY - r.top - r.height * .55, d = Math.hypot(dx, dy) || 1, k = Math.min(1, d / (r.width * .55)); tx = dx / d * k * 17; ty = dy / d * k * 8 }, { passive: true });
  const layer = () => document.createElement('canvas'), A = layer(), B = layer();
  function eyes(t) {
    const w = Math.round(peep.offsetWidth * Math.min(devicePixelRatio || 1, 2)), h = Math.round(w * .4), k = w / 500; if (!w) return; for (const c of [peep, A, B]) if (c.width !== w || c.height !== h) { c.width = w; c.height = h }
    if (t - mouse > 4000 && t > nextLook) { nextLook = t + 900 + Math.random() * 1700; tx = [-17, 17, 0, 12, -10][Math.random() * 5 | 0]; ty = Math.random() * 8 - 4 }
    px += (tx - px) * .45; py += (ty - py) * .45; if (t > nextBlink) { blink = 1; nextBlink = t + 2600 + Math.random() * 3800 } else blink = Math.max(0, blink - .4);
    const a = A.getContext('2d', { willReadFrequently: true }), b = B.getContext('2d'); a.drawImage(foto, 0, 0, 500, 200, 0, 0, w, h);
    b.globalCompositeOperation = 'source-over'; b.clearRect(0, 0, w, h);          // irisen, og lokket når de blunker, holdt innenfor øyeåpningen
    for (const [x, y] of EYE) { b.fillStyle = '#080808'; b.beginPath(); b.arc((x + px) * k, (y + py) * k, 18.5 * k, 0, 7); b.fill(); b.fillStyle = '#fff'; b.beginPath(); b.arc((x + px - 6) * k, (y + py - 8) * k, 4.6 * k, 0, 7); b.fill(); if (blink > .5) { b.fillStyle = '#bdbdbd'; b.fillRect((x - 60) * k, (y - 34) * k, 120 * k, 66 * k); b.fillStyle = '#050505'; b.fillRect((x - 60) * k, (y + 9) * k, 120 * k, 5 * k) } }
    b.globalCompositeOperation = 'destination-in'; b.drawImage(mask, 0, 0, w, h); a.drawImage(B, 0, 0);
    const im = a.getImageData(0, 0, w, h), d = im.data, N = Grain.tex, ox = still ? 0 : Math.random() * 512, oy = still ? 0 : Math.random() * 512, s = 1.12 * peep.offsetWidth / w;
    for (let y = 0, i = 0; y < h; y++) { const row = ((y * s + oy) & 511) * 512; for (let x = 0; x < w; x++, i += 4) { const v = (d[i] / 255 - .02) * 1.03, m = Math.min(1, Math.max(0, v * (1 - v) * 4)), n = (N[(row + ((x * s + ox) & 511)) * 4] / 255 - .502) * 8.5 * .8, q = Math.min(1, Math.max(0, (v + n * .29 * (.1 + m) - .47) / .04 + .5)) * 255; d[i] = d[i + 1] = d[i + 2] = q } }
    peep.getContext('2d').putImageData(im, 0, 0);
  }
  let mask; foto.onload = () => {
    mask = layer(); mask.width = 500; mask.height = 200; const m = mask.getContext('2d'); m.drawImage(foto, 0, 200, 500, 200, 0, 0, 500, 200); const q = m.getImageData(0, 0, 500, 200); for (let i = 0; i < q.data.length; i += 4) q.data[i + 3] = q.data[i]; m.putImageData(q, 0, 0);
    eyes(0); if (!still) (function loop(t) { requestAnimationFrame(loop); if (!eyeSeen || document.hidden || t - lastEye < 76) return; lastEye = t; eyes(t) })(0);
  };
  new IntersectionObserver((es, o) => { eyeSeen = es[0].isIntersecting; if (eyeSeen && !foto.src) foto.src = 'img/eyes.png' }, { rootMargin: '200px' }).observe(peep);

  // ---------- sporene går av seg selv, og kaninen viser det én gang ----------
  if (still) return; let seen = false;
  new IntersectionObserver(async es => {
    seen = es[0].isIntersecting; if (!seen || touched) return; await wait(1700); if (!seen || touched || mode !== 'home') return;
    if (!await toFolder(true) || touched) return; await wait(1900); if (step || mode === 'in') return; await home(); touched = true;
  }, { threshold: .6 }).observe($('.m-drag'));
  new IntersectionObserver(es => { if (!es[0].isIntersecting && step) { sneak.getAnimations().forEach(a => a.cancel()); set(0); home(true) } }).observe(sec);          // rydder når delen er ute av bildet
  setInterval(() => { if (seen && mode === 'home') { beat = (beat + 1) % 10; prints.forEach((g, i) => g.classList.toggle('on', beat > i && beat < i + 5)) } }, 190);
  addEventListener('resize', () => { if (mode === 'home' || mode === 'in') { if (mode === 'home') put(0, 0) } });
})();
