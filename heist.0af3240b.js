// Kuppet: det du peker på, løses opp i korn og renner ned i mappen. Kaninen kan dras ned og gjøre det samme
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)], root = document.documentElement;
  const still = Grain.still, wait = ms => new Promise(r => setTimeout(r, ms)), clamp = (x, a = 0, b = 1) => Math.min(Math.max(x, a), b), narrow = matchMedia('(max-width: 820px)');
  let small = narrow.matches; narrow.addEventListener('change', () => { small = narrow.matches });

  // ---------- øyeblikksbilde av det som skal tas ----------
  const utsnitt = m => { const v = (getComputedStyle(m).objectPosition || '').split(' ').map(s => s.endsWith('%') ? parseFloat(s) / 100 : .5); return v.length === 2 ? v : [.5, .5] };      // samme utsnitt som på siden, ellers hopper bildet idet det tas
  function snap(media, w, h, max = 1000, at = media) {
    const k = Math.min(1, max / w), c = document.createElement('canvas'); c.width = Math.max(2, Math.round(w * k)); c.height = Math.max(2, Math.round(h * k));
    const x = c.getContext('2d'), mw = media.naturalWidth || media.videoWidth || media.width, mh = media.naturalHeight || media.videoHeight || media.height; if (!mw) return c;
    const s = Math.max(c.width / mw, c.height / mh), [px, py] = utsnitt(at); x.drawImage(media, (c.width - mw * s) * px, (c.height - mh * s) * py, mw * s, mh * s); return c;
  }

  // ---------- kornene ----------
  const rain = document.createElement('canvas'); rain.id = 'rain'; rain.setAttribute('aria-hidden', 'true');
  let gl, P, Q, MAX = small ? 50000 : 200000, swarms = [], running = false;
  const NOISE = `float hh(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
    float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hh(i),hh(i+vec2(1,0)),f.x),mix(hh(i+vec2(0,1)),hh(i+vec2(1,1)),f.x),f.y);}
    float slip(vec2 u,vec2 d,float s){float n=vn(u*4.+s)*.55+vn(u*9.+s)*.3+vn(u*23.+s)*.15;float g=dot(u-.5,d)+.5;return clamp(mix(1.-g,n,.42)*1.18-.09,0.,1.);}`;
  function init() {
    if (gl !== undefined) return !!gl;
    gl = rain.getContext('webgl', { premultipliedAlpha: true, antialias: false }) || null; if (!gl) return false; document.body.append(rain);
    rain.addEventListener('webglcontextlost', () => { gl = null; for (const s of swarms) { s.host?.remove(); s.done() } swarms = []; running = false });   // da går kuppet uten korn
    const prog = (v, f) => { const p = gl.createProgram(); for (const [t, s] of [[gl.VERTEX_SHADER, v], [gl.FRAGMENT_SHADER, f]]) { const o = gl.createShader(t); gl.shaderSource(o, 'precision highp float;' + s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) console.warn(gl.getShaderInfoLog(o)); gl.attachShader(p, o) } gl.linkProgram(p); const u = {}; for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) { const n = gl.getActiveUniform(p, i).name; u[n] = gl.getUniformLocation(p, n) } return { p, u, a: n => gl.getAttribLocation(p, n) } };
    P = prog(`attribute vec4 r;uniform vec2 view,to;uniform vec4 box;uniform float t,seed,front,dur,size,sway;uniform vec2 dir;uniform sampler2D im;varying vec4 c;varying float z;${NOISE}
      void main(){vec2 uv=r.xy;float t0=slip(uv,dir,seed)*front+r.z*.10;float p=clamp((t-t0)/(dur*(.72+.5*r.w)),0.,1.);vec2 a=box.xy+uv*box.zw;vec2 d=to-a;
        float e=p*p*(.35+.65*p);vec2 q=a*.0062+seed;vec2 w=vec2(vn(q+t*.45),vn(q.yx+37.-t*.4))-.5;vec2 w2=vec2(vn(a*.021+t*.9+9.),vn(a.yx*.021-t*.8+5.))-.5;
        vec2 pos=a+d*e+(w*sway+w2*sway*.33)*sin(3.14159*pow(p,.8))*(1.-e*.55)+vec2(0.,26.)*p*(1.-p);
        c=texture2D(im,uv);z=r.w;float on=step(.0001,p)*step(p,.999)*step(.3,c.a);
        gl_Position=vec4(pos/view*vec2(2,-2)+vec2(-1,1),0.,1.);if(on<.5)gl_Position=vec4(9.);gl_PointSize=size*(.75+1.5*r.w*r.w*r.w)*(1.-.35*e);}`,
      `varying vec4 c;varying float z;void main(){vec2 u=gl_PointCoord-.5;if(length(u*vec2(1.+z*.5,1.4-z*.4))>.5)discard;gl_FragColor=vec4(c.rgb,1.);}`);
    Q = prog(`attribute vec4 r;uniform vec2 view;uniform vec4 box;varying vec2 u;void main(){u=r.xy;vec2 p=box.xy+u*box.zw;gl_Position=vec4(p/view*vec2(2,-2)+vec2(-1,1),0.,1.);}`,
      `varying vec2 u;uniform sampler2D im;uniform float t,seed,front;uniform vec2 dir;uniform vec4 box;${NOISE}void main(){float s=slip(u,dir,seed)*front+hh(floor(u*box.zw*.8))*.10;if(t>s)discard;vec4 c=texture2D(im,u);gl_FragColor=vec4(c.rgb*c.a,c.a);}`);
    const d = new Float32Array(MAX * 4); for (let i = 0; i < d.length; i++) d[i] = Math.random();
    P.b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, P.b); gl.bufferData(gl.ARRAY_BUFFER, d, gl.STATIC_DRAW);
    Q.b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, Q.b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 1, 1, 0, 0]), gl.STATIC_DRAW);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); return true;
  }
  function use(o, s, t, view, box) {
    gl.useProgram(o.p); gl.bindBuffer(gl.ARRAY_BUFFER, o.b); const a = o.a('r'), u = o.u; gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 4, gl.FLOAT, false, 0, 0); gl.bindTexture(gl.TEXTURE_2D, s.tex);
    gl.uniform2f(u.view, ...view); gl.uniform4f(u.box, ...box); gl.uniform1f(u.t, t); gl.uniform1f(u.seed, s.seed); gl.uniform1f(u.front, s.front); gl.uniform2f(u.dir, ...s.dir); return u;
  }
  function frame(now) {
    if (!gl) return; gl.clearColor(0, 0, 0, 0); if (!swarms.length) { running = false; gl.clear(gl.COLOR_BUFFER_BIT); return } requestAnimationFrame(frame);
    const dpr = Math.min(devicePixelRatio || 1, 2), w = Math.round(innerWidth * dpr), h = Math.round(innerHeight * dpr); if (rain.width !== w || rain.height !== h) { rain.width = w; rain.height = h }
    for (const s of swarms) {                                               // det som er igjen av bildet tegnes i sin egen flate, så folk og taster blir liggende foran
      const c = s.host, t = (now - s.t0) / 1000, [, , bw, bh] = s.box; if (!c) continue; if (t > s.front + .12) { c.remove(); s.host = null; continue }
      const k = Math.min(dpr, w / bw, h / bh), a = Math.round(bw * k), b = Math.round(bh * k); if (c.width !== a || c.height !== b) { c.width = a; c.height = b }
      gl.viewport(0, 0, a, b); gl.clear(gl.COLOR_BUFFER_BIT); use(Q, s, t, [bw, bh], [0, 0, bw, bh]); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); const x = c.getContext('2d'); x.clearRect(0, 0, a, b); x.drawImage(rain, 0, h - b, a, b, 0, 0, a, b); c.style.opacity = 1;
    }
    gl.viewport(0, 0, w, h); gl.clear(gl.COLOR_BUFFER_BIT);
    for (const s of swarms) {
      const t = (now - s.t0) / 1000, u = use(P, s, t, [innerWidth, innerHeight], [s.box[0] - scrollX, s.box[1] - scrollY, s.box[2], s.box[3]]);
      gl.uniform2f(u.to, ...s.to()); gl.uniform1f(u.dur, s.dur); gl.uniform1f(u.size, s.size * dpr); gl.uniform1f(u.sway, s.sway); gl.drawArrays(gl.POINTS, 0, Math.min(MAX, Math.round(s.box[2] * s.box[3] / (small ? 3.6 : 2.6))));
      if (t > s.front + .1 + s.dur * 1.22) { gl.deleteTexture(s.tex); s.done(); s.dead = true }
    }
    swarms = swarms.filter(s => !s.dead);
  }
  /** løser opp et bilde. r = plass på skjermen, to = hvor kornene skal (følger med hvis målet flytter seg) */
  function dissolve(src, r, to, o = {}) {
    if (still || !init()) return wait(250);
    return new Promise(done => {
      const tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tex); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
      for (const [k, v] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
      const host = document.createElement('canvas'); host.className = 'melt'; host.style.opacity = 0;
      if (o.inn) o.inn.prepend(host); else { Object.assign(host.style, { position: 'absolute', inset: 'auto', left: r.left + scrollX + 'px', top: r.top + scrollY + 'px', width: r.width + 'px', height: r.height + 'px', zIndex: 8 }); document.body.append(host) }
      const [tx, ty] = to(), dx = tx - r.left - r.width / 2, dy = ty - r.top - r.height / 2, l = Math.hypot(dx, dy) || 1;
      swarms.push({ tex, to, done, host, box: [r.left + scrollX, r.top + scrollY, r.width, r.height], dir: [dx / l, dy / l], seed: Math.random() * 40, front: .95, dur: 1.05, sway: 300, size: 2.1, t0: performance.now(), ...o });
      if (!running) { running = true; requestAnimationFrame(frame) }
    });
  }

  // ---------- mappen ----------
  const folder = $('#folder'), katch = $('.catch', folder), said = $('#said'); let total = 0, rest, loft = 0, mini = false;                    // loft: på mobil løftes mappen opp i bildet på toppen, så den ikke dekker teksten under
  const mouth = () => { const r = folder.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height * .2] };
  const target = () => { const z = mini ? .62 : 1, w = (small ? 150 : 186) * z, h = (small ? 108 : 134) * z, m = Math.max(18, innerWidth * .024); return [root.clientWidth - m - w / 2, innerHeight - 20 - loft - h * .77] };
  const hoist = y => { loft = y; folder.style.setProperty('--loft', -y + 'px') };
  addEventListener('scroll', () => { if (loft && scrollY > 40 && folder.classList.contains('rest')) hoist(0) }, { passive: true });      // ned i hjørnet igjen når man blar videre
  addEventListener('scroll', () => { if (!mini && scrollY > innerHeight * .45 && folder.classList.contains('up')) { mini = true; folder.classList.add('mini') } }, { passive: true });      // tok du fisken og blar videre med en gang, krymper den også
  function open(el) {
    mini = !el?.closest?.('.museum'); folder.classList.toggle('mini', mini);      // liten i kollasjen, der hjørnet er fullt av tekst
    hoist(small && el?.closest?.('.museum') ? clamp(innerHeight - el.getBoundingClientRect().bottom - 6, 0, Math.max(0, innerHeight - 240)) : 0);
    clearTimeout(rest); folder.classList.remove('rest', 'ok', 'vekk'); katch.classList.remove('in'); folder.classList.add('up'); folder.setAttribute('aria-hidden', 'false');
  }
  const flytt = $('#install'); if (flytt) new IntersectionObserver(es => folder.classList.toggle('vekk', es[es.length - 1].isIntersecting)).observe(flytt);          // ved installasjonen må alt kunne leses, også det i hjørnet
  function thud() { folder.classList.remove('thud'); void folder.offsetWidth; folder.classList.add('thud') }
  function receive(src, n = 1, what = 'picture', q = false) {
    const x = katch.getContext('2d'), k = Math.min(336 / src.width, 276 / src.height), w = src.width * k, h = src.height * k; x.clearRect(0, 0, 360, 300); x.fillStyle = '#fff'; x.fillRect((360 - w) / 2 - 12, 0, w + 24, h + 24); x.drawImage(src, (360 - w) / 2, 12, w, h);
    const kort = (h + 24) * katch.offsetWidth / 360; katch.style.setProperty('--opp', Math.max(-64, (small ? 2 : 7) - kort * .6) + 'px');       // brede bilder er lave: resten skal alltid stå nede i mappen
    total += n; thud(); katch.classList.add('in'); setTimeout(() => folder.classList.add('ok'), 240); if (!q) said.textContent = `${n} ${what}${n > 1 ? 's' : ''} saved. ${total} in the folder.`;
    $('a', folder).setAttribute('aria-label', `${total} in the folder. Get Grabbit`); $('a', folder).tabIndex = 0; clearTimeout(rest); rest = setTimeout(() => folder.classList.add('rest'), 3600);
  }

  // ---------- å ta noe ----------
  const media = el => $('canvas', el) && el.dataset.kind === 'sound' ? $('canvas', el) : $('video, img', el);
  const pic = el => { const f = el.dataset.full; if (!f) return media(el); return el._full || media(el) };
  $$('.loot[data-full]').forEach(el => new IntersectionObserver((e, o) => { if (e[0].isIntersecting) { const i = new Image(); i.onload = () => el._full = i; i.src = el.dataset.full; o.disconnect() } }, { rootMargin: '400px' }).observe(el));
  function shot(el) {
    if (el.dataset.kind !== 'sound') return snap(pic(el), el.offsetWidth, el.offsetHeight, 1000, media(el));
    const b = document.createElement('canvas'), m = media(el), r = el.getBoundingClientRect(), q = m.getBoundingClientRect(); b.width = r.width; b.height = r.height; const x = b.getContext('2d'); x.fillStyle = '#000'; x.beginPath(); x.roundRect ? x.roundRect(0, 0, r.width, r.height, 18) : x.rect(0, 0, r.width, r.height); x.fill(); x.drawImage(m, q.left - r.left, q.top - r.top, q.width, q.height); return b;
  }
  function back(el) { el.classList.remove('gone'); $('.iou', el)?.remove(); el.classList.add('dusted'); setTimeout(() => el.classList.remove('dusted'), 460); el._busy = false; el.dispatchEvent(new CustomEvent('back')) }
  function tilted(i) {                                                      // bildet slik det ligger, på skrå, i en flate like stor som plassen det tar
    const r = i.getBoundingClientRect(), c = document.createElement('canvas'), x = c.getContext('2d'), m = new DOMMatrix(getComputedStyle(i).transform), w = i.offsetWidth, h = i.offsetHeight, k = 1.5; c.width = r.width * k; c.height = r.height * k;
    x.translate(c.width / 2, c.height / 2); x.transform(m.a * k, m.b * k, m.c * k, m.d * k, 0, 0); x.drawImage(i, -w / 2, -h / 2, w, h); return c;
  }
  /** hele innlegget: alle bildene som synes, går i mappen etter hverandre */
  async function whole(el) {
    el._busy = true; el.classList.add('aim'); await wait(160); el.classList.remove('aim'); open(el);
    const all = $$('img', el).filter(i => { const r = i.getBoundingClientRect(); return i.naturalWidth && r.width > 8 && r.bottom > 0 && r.top < innerHeight && getComputedStyle(i).visibility !== 'hidden' && +getComputedStyle(i).opacity > .1 });
    if (!all.length) { el._busy = false; folder.classList.add('rest'); return }
    const src = all.map(tilted), n = setInterval(thud, 170);
    await Promise.all(all.map(async (i, k) => { await wait(k * 90); const r = i.getBoundingClientRect(); i.style.opacity = 0; await dissolve(src[k], r, target) }));
    clearInterval(n); receive(snap(all[0], 300, 375), all.length, 'picture'); await wait(1500);
    all.forEach(i => { i.style.opacity = ''; i.classList.add('dusted') }); await wait(460); all.forEach(i => i.classList.remove('dusted')); el._busy = false;
  }
  let quiet = false;                                                        // når kuppet går av seg selv: tittelen blir stående, og skjermleseren sier ingenting
  async function grab(el) {
    if (!el || el._busy) return; const q = quiet; quiet = false; if (el.dataset.kind === 'post') return whole(el); el._busy = true; el.classList.add('aim'); el.dispatchEvent(new CustomEvent('grabbed')); await wait(110);
    const src = shot(el), r = el.getBoundingClientRect(); open(el); el.classList.remove('aim'); el.classList.add('gone');
    const n = setInterval(thud, 170); setTimeout(() => clearInterval(n), 1900);
    await dissolve(src, r, target, { inn: el }); receive(src, 1, el.dataset.kind, q); $('.hero').classList.toggle('done', !q && !!el.closest('.hero'));
    await wait(1700); back(el); await wait(1200); $('.hero').classList.remove('done');
  }
  let aim = null; const setAim = el => { if (aim === el) return; aim?.classList.remove('aim'); aim = el; if (el && !el._busy) el.classList.add('aim') };
  const keys = $('.keys'), fish = $('.museum .loot'), onto = t => t.closest?.('.loot') || (t.closest?.('.keys') ? fish : null); let under = null, both = false, cover = null;
  document.addEventListener('pointerover', e => { if (e.pointerType !== 'mouse' || drag || e.target === cover) return; under = e.target; setAim(onto(under) || (both ? nearest() : null)) });
  document.addEventListener('click', e => {
    if (e.target === cover) { off(); document.elementFromPoint(e.clientX, e.clientY)?.click(); return }
    if (e.target.closest('#siren')) return; if (e.target.closest('.keys')) return chord(); const el = e.target.closest('.loot'); if (el) { grab(el) }
  });
  document.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target.classList?.contains('loot')) { e.preventDefault(); grab(e.target) } });
  function nearest() {
    const seen = el => { const r = el?.getBoundingClientRect(); return r && r.bottom > 80 && r.top < innerHeight - 40 ? r : null };      // aldri noe som er rullet ut av syne
    if (seen(aim)) return aim; const f = document.activeElement?.closest?.('.loot'); if (seen(f)) return f; let b, d = 1e9; const near = recent() && at;                      // i kollasjen ligger mye side om side: da gjelder det som er nærmest pekeren
    for (const el of $$('.loot')) { const r = seen(el), y = r && (near ? Math.hypot(Math.max(r.left - at[0], 0, at[0] - r.right), Math.max(r.top - at[1], 0, at[1] - r.bottom)) : Math.abs((r.top + r.bottom) / 2 - innerHeight / 2)); if (r && y < d) { d = y; b = el } } return b;
  }

  // ---------- tastene ----------
  // Tre veier inn: trykk på tastene på skjermen, ⌃⌥S uten Grabbit (siden ser S-en), og ⌃⌥S med Grabbit (appen tar
  // S-en, så siden ser bare ⌃⌥). Da går kuppet når ⌃⌥ slippes, eller når de har vært nede en stund.
  const caps = Object.fromEntries($$('i', keys).map(k => [k.dataset.key, k])), show = (k, on) => { caps[k].classList.toggle('down', on); window.Gang?.press?.(k, on ? 1 : 0) };
  let at = null, spent = false, since = 0, mouse = -1e9, hold, lift, playing = false, held = {};
  const recent = () => performance.now() - mouse < 60000;                   // bare med mus: VoiceOver bruker også ⌃⌥
  const push = async (k, pause) => { if (!caps[k].classList.contains('down') && window.Gang?.press?.(k, -1)) { await wait(150); Gang.press(k, 1); await wait(45) } show(k, true); await wait(pause) };      // hånden løftes først, så smeller den ned
  const tapS = () => { show('s', true); setTimeout(() => show('s', false), 280) };
  const rest3 = () => { show('c', !!held.c); show('a', !!held.a); show('s', false) };
  function fire() { if (spent || !recent()) return; spent = true; clearTimeout(hold); tapS(); grab(nearest()) }
  // Med ⌃⌥ nede ligger bildet usynlig under pekeren, så appen finner det også når pekeren er litt utenfor.
  function lay(el) {
    clearTimeout(lift); if (cover || !el || el.dataset.kind === 'sound' || !under || under.closest?.('.loot, .screen, video')) return;
    const m = $('img, video', el); if (!m) return; cover = document.createElement(m.tagName);
    for (const a of ['src', 'srcset', 'sizes']) if (m.hasAttribute(a)) cover.setAttribute(a, m.getAttribute(a));
    if (el.dataset.full) cover.src = el.dataset.full; if (m.tagName === 'VIDEO') { cover.preload = 'auto'; cover.muted = true }
    cover.className = 'cover'; cover.draggable = false; cover.setAttribute('aria-hidden', 'true'); document.body.append(cover);
  }
  function off() { clearTimeout(lift); if (cover) { cover.remove(); cover = null } if (!both) setAim(under ? onto(under) : null) }
  function mods(c, a, m) {
    if (held.c !== c || held.a !== a) { held = { c, a }; if (!playing) { show('c', c); show('a', a) } }
    const now = c && a && !m; if (now === both) return; both = now; clearTimeout(hold);
    if (both) { spent = false; since = performance.now(); if (recent()) { const el = nearest(); lay(el); setAim(el) } hold = setTimeout(fire, 900) }
    else { if (!m && performance.now() - since > 90) fire(); clearTimeout(lift); lift = setTimeout(off, 3000) }
  }
  addEventListener('keydown', e => {
    mods(e.ctrlKey, e.altKey, e.metaKey);
    if (e.code === 'KeyS' && !e.metaKey) { show('s', true); if (both) { e.preventDefault(); spent = true; clearTimeout(hold); if (!e.repeat) grab(nearest()) } }
    else if (both && !/^(Control|Alt)/.test(e.key)) { spent = true; clearTimeout(hold) }
  });
  addEventListener('keyup', e => { if (e.code === 'KeyS') show('s', false); mods(e.ctrlKey, e.altKey, e.metaKey) });
  addEventListener('pointermove', e => { if (e.pointerType === 'mouse') { mouse = performance.now(); at = [e.clientX, e.clientY]; mods(e.ctrlKey, e.altKey, e.metaKey) } }, { passive: true });
  addEventListener('blur', () => { show('s', false); mods(false, false, false) });
  addEventListener('resize', () => { spent = true; clearTimeout(hold) });
  // ⌃ og klikk er høyreklikk på Mac. På bildene og tastene er det et vanlig trykk. Vanlig høyreklikk er som før.
  addEventListener('contextmenu', e => {
    if (!e.ctrlKey) return; const el = e.target === cover ? nearest() : onto(e.target); if (!el && !both) return; e.preventDefault();
    if (both) { spent = true; clearTimeout(hold); tapS(); grab(el || nearest()) } else if (e.target.closest('.keys')) chord(); else grab(el);
  });
  addEventListener('pointerdown', e => { if (cover && e.button === 2 && !e.ctrlKey) off() });
  // Et trykk på en av tastene på skjermen: den går ned med en gang, så resten av ⌃⌥S, så kuppet.
  keys.addEventListener('pointerdown', e => { const k = e.target.closest('i'); if (k && !e.button) show(k.dataset.key, true) });
  for (const n of ['pointerup', 'pointercancel', 'pointerleave']) keys.addEventListener(n, () => { if (!playing) rest3() });
  async function chord() {
    if (playing) return; playing = true; for (const k of ['c', 'a', 's']) await push(k, 60);
    grab(fish); await wait(240); playing = false; rest3();
  }

  // ---------- kuppet går av seg selv én gang, så alle ser hva appen gjør ----------
  // Ikke for dem som alt har begynt å bla, trykke eller skrive, og ikke på nytt når de kommer tilbake fra en underside.
  (async () => {
    let sett; try { sett = sessionStorage.kupp && performance.getEntriesByType('navigation')[0]?.type !== 'reload' } catch {} if (still || sett || location.hash) return;
    let stop = false; const halt = () => { stop = true }, bla = () => { if (scrollY > 40) stop = true }; for (const n of ['pointerdown', 'keydown', 'wheel', 'touchmove']) addEventListener(n, halt, { passive: true }); addEventListener('scroll', bla, { passive: true }); bla();
    const klar = () => !document.hidden && $('img', fish).complete && ($('.hero').classList.contains('flat') || window.Gang?.state().mood === 'look');
    while (!stop && !klar()) await wait(120); await wait(700); if (stop || playing || fish._busy || drag) return;
    fish.classList.add('aim'); await wait(650); if (stop || playing || fish._busy) return fish.classList.toggle('aim', aim === fish && !fish._busy);
    playing = true; for (const k of ['c', 'a', 's']) await push(k, 230);
    quiet = true; const ferdig = grab(fish); try { sessionStorage.kupp = 1 } catch {} await wait(420); playing = false; rest3();
    await ferdig; if (small && total === 1 && !$$('.loot').some(e => e._busy)) { folder.classList.toggle('up', false); folder.setAttribute('aria-hidden', 'true'); $('a', folder).tabIndex = -1 }      // på mobil ville mappen ligget oppå knappene
  })();

  // ---------- kaninen i tauet ----------
  const home = $('#rabbit'), box = document.createElement('div'); box.id = 'pull'; box.setAttribute('aria-hidden', 'true');
  box.innerHTML = '<svg><path class="r1"/><path class="r2"/></svg><div id="hand"><img src="img/rabbit.webp" alt="" draggable="false"><canvas width="180" height="180"></canvas></div><span id="tip">Let go to grab the picture</span>'; document.body.append(box);
  const hand = $('#hand'), ropes = $$('path', box), tip = $('#tip'), loot = $('canvas', hand); let drag = null, S = null, over = null, peek = false;
  const anchor = () => { const r = home.getBoundingClientRect(); return [r.left + r.width / 2, r.bottom - 6] };
  function start(x, y) { if (S) return; const [ax, ay] = anchor(); S = { x: x ?? ax, y: y ?? ay - 14, vx: 0, vy: 0, s: .25, a: 0, mode: 'peek', t: performance.now() }; root.classList.add('out'); requestAnimationFrame(tick) }
  function tick(now) {
    if (!S) return; const dt = Math.min((now - S.t) / 1000, .033); S.t = now; const [ax, ay] = anchor(); let tx, ty, k = 170, c = 15, sc = 1;
    if (S.mode === 'drag') { tx = drag.x + 6; ty = Math.max(drag.y + 26, ay + 40); k = 420; c = 27 }
    else if (S.mode === 'peek') { tx = ax + Math.sin(now / 900) * 9; ty = ay + (small ? 58 : 112) + Math.sin(now / 640) * 5; k = 90; c = 9; sc = .78 }
    else { tx = ax; ty = ay - 60; k = 26; c = 6.2; sc = S.y < ay + 90 ? .3 : 1 }
    for (let i = 0; i < 2; i++) { const h = dt / 2; S.vx += ((tx - S.x) * k - S.vx * c) * h; S.vy += ((ty - S.y) * k - S.vy * c) * h; S.x += S.vx * h; S.y += S.vy * h }
    S.s += (sc - S.s) * Math.min(1, dt * 11); S.a += (clamp(-S.vx * .028, -26, 26) - S.a) * Math.min(1, dt * 12);
    const top = S.y - (small ? 52 : 66) * S.s, rx = S.x + 9 * S.s, sag = clamp((ax - rx) * .22 - S.vx * .03, -90, 90), d = `M${ax} ${ay - 22}Q${(ax + rx) / 2 + sag} ${(ay + top) / 2} ${rx} ${top}`; ropes[0].setAttribute('d', d); ropes[1].setAttribute('d', d);
    hand.style.transform = `translate(${S.x}px,${S.y}px) rotate(${S.a}deg) scale(${S.s})`; tip.style.transform = `translate(${Math.min(S.x + 74, innerWidth - tip.offsetWidth - 10)}px,${S.y + 6}px)`;
    if (S.mode === 'run' && S.y < ay + 6) { S = null; root.classList.remove('out'); loot.style.display = 'none'; if (peek && !still) setTimeout(() => peek && start(), 1500); return }
    requestAnimationFrame(tick);
  }
  function look() { hand.style.pointerEvents = 'none'; const el = document.elementFromPoint(drag.x, drag.y)?.closest('.loot'); hand.style.pointerEvents = ''; over = el && !el._busy ? el : null; setAim(over); tip.classList.toggle('on', !!over); if (over) tip.textContent = `Let go to grab the ${over.dataset.kind === 'post' ? 'whole post' : over.dataset.kind}` }
  function down(e) { if (e.button) return; e.preventDefault(); start(); drag = { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY }; S.mode = 'drag'; root.classList.add('pulling'); e.currentTarget.setPointerCapture(e.pointerId) }
  const move = e => { if (!drag) return; drag.x = e.clientX; drag.y = e.clientY; look() };
  function up(cancel) {
    if (!drag) return; const el = cancel ? null : over, tap = Math.hypot(drag.x - drag.x0, drag.y - drag.y0) < 6; drag = null; over = null; setAim(null); tip.classList.remove('on'); root.classList.remove('pulling');
    if (el) return take(el); if (tap && !cancel) return send(); if (S) S.mode = peek && !still ? 'peek' : 'run';
  }
  async function take(el) {
    if (el.dataset.kind === 'post') { if (S) { S.mode = 'run'; S.vy = 420; S.vx *= .2 } return whole(el) }
    el._busy = true; const src = shot(el), x = loot.getContext('2d'), k = Math.min(180 / src.width, 180 / src.height); x.clearRect(0, 0, 180, 180); x.drawImage(src, (180 - src.width * k) / 2, (180 - src.height * k) / 2, src.width * k, src.height * k); loot.style.display = 'block';
    el.dispatchEvent(new CustomEvent('grabbed')); el.classList.add('gone'); const n = document.createElement('div'); n.className = 'iou'; n.innerHTML = `<b>IOU 1 ${el.dataset.kind}</b>`; el.append(n); if (S) { S.mode = 'run'; S.vy = 420; S.vx *= .2 }
    await wait(800); open(el); await wait(450); receive(src, 1, el.dataset.kind); await wait(3400); back(el);
  }
  async function send() { const el = nearest(); if (!el) { if (S) S.mode = 'run'; return } start(); const r = el.getBoundingClientRect(); drag = { x: r.left + r.width / 2, y: clamp(r.top + r.height * .6, 100, innerHeight - 60), x0: -99, y0: -99 }; S.mode = 'drag'; setAim(el); await wait(still ? 50 : 620); drag = null; setAim(null); take(el) }
  for (const el of [home, hand]) { el.addEventListener('pointerdown', down); el.addEventListener('pointermove', move); el.addEventListener('pointerup', () => up()); el.addEventListener('pointercancel', () => up(true)) }
  home.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (!drag) send() } });
  addEventListener('keydown', e => { if (e.key === 'Escape' && drag) up(true) });
  addEventListener('scroll', () => { if (drag) look() }, { passive: true });
  if (!still) new IntersectionObserver(es => { peek = es[0].isIntersecting; if (peek) start(); else if (S && S.mode === 'peek') S.mode = 'run' }, { rootMargin: '-30% 0px -30% 0px' }).observe($('.pull'));

  window.Heist = { dissolve, open, receive, target, snap, wait, thud, grab };
})();
