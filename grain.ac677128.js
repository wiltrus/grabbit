// Kopimaskinen: gråtoneklipp inn, ren svart og hvit med levende korn ut. Samme regnestykke som i filmen (kopi.py)
(() => {
  const D = window.GRABBIT, still = matchMedia('(prefers-reduced-motion: reduce)').matches, TICK = 80;
  // ---------- støyen ----------
  const N = 512, rnd = (s => () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296)(7);
  const base = new Float32Array(N * N); for (let i = 0; i < N * N; i += 2) { const r = Math.sqrt(-2 * Math.log(rnd() + 1e-9)), t = 6.28318 * rnd(); base[i] = r * Math.cos(t); base[i + 1] = r * Math.sin(t) }
  const from = o => { const a = new Float32Array(N * N); a.set(base.subarray(o)); a.set(base.subarray(0, o), N * N - o); return a };      // samme støy fra et annet sted, så feltene ikke følger hverandre
  const even = a => { let v = 0; for (const q of a) v += q * q; v = Math.sqrt(v / a.length); return a.map(q => q / v) };
  function field(a, sig) {                                                   // myk støy som går i ett i kantene
    const r = Math.ceil(sig * 3), k = []; for (let i = 0; i <= r; i++) k.push(Math.exp(-i * i / 2 / sig / sig));
    for (const [st, ln] of [[1, N], [N, 1]]) {
      const b = new Float32Array(N * N);
      for (let l = 0; l < N; l++) for (let i = 0, o = l * ln; i < N; i++) { let s = a[o + i * st]; for (let j = 1; j <= r; j++) s += k[j] * (a[o + ((i + j) & 511) * st] + a[o + ((i - j) & 511) * st]); b[o + i * st] = s }
      a = b;
    }
    return even(a);
  }
  function wide(a, R) {                                                     // samme for de store flekkene, med tre raske snitt i stedet for ett tregt
    for (let n = 0; n < 3; n++) for (const [st, ln] of [[1, N], [N, 1]]) {
      const b = new Float32Array(N * N);
      for (let l = 0; l < N; l++) { const o = l * ln; let s = 0; for (let i = -R; i <= R; i++) s += a[o + (i & 511) * st]; for (let i = 0; i < N; i++) { b[o + i * st] = s; s += a[o + ((i + R + 1) & 511) * st] - a[o + ((i - R) & 511) * st] } }
      a = b;
    }
    return even(a);
  }
  const f1 = field(base, .62), f2 = field(from(91237), 1.15), f3 = wide(from(170411), 7), fine = f1.map((q, i) => (q * .85 + f2[i] * .38) / .93);
  const tex8 = new Uint8Array(N * N * 4);
  for (let i = 0; i < N * N; i++) { tex8[i * 4] = 128 + fine[i] * 30; tex8[i * 4 + 1] = 128 + f3[i] * 40; tex8[i * 4 + 2] = 128 + (fine[i] * .75 + f3[i] * .66) * 38; tex8[i * 4 + 3] = 255 }
  // masker som brenner inn titler og bilder
  const c = document.createElement('canvas'); c.width = c.height = 256; const x = c.getContext('2d');
  [1.5, .85, .3, -.35, -1.2].forEach((lim, n) => {
    const im = x.createImageData(256, 256);
    for (let j = 0; j < 65536; j++) im.data[j * 4 + 3] = fine[(j >> 8) * N + (j & 255) + n * 9000] * .8 + f3[(j >> 8) * N + (j & 255)] * .6 > lim ? 255 : 0;
    x.putImageData(im, 0, 0); document.documentElement.style.setProperty('--d' + (n + 1), `url(${c.toDataURL()})`);
  });
  // ---------- WebGL, én for alle figurene ----------
  const G = document.createElement('canvas'), gl = G.getContext('webgl', { premultipliedAlpha: true, antialias: false, alpha: true });
  const figs = [], ptr = { x: -9999, y: -9999 };
  let U, noise;
  function setup() {
    const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(o)); return o };
    const p = gl.createProgram();
    gl.attachShader(p, sh(gl.VERTEX_SHADER, 'attribute vec2 a;varying vec2 v;void main(){v=a*.5+.5;gl_Position=vec4(a,0.,1.);}'));
    gl.attachShader(p, sh(gl.FRAGMENT_SHADER, `precision highp float;varying vec2 v;uniform sampler2D f,n;uniform vec2 res,off;uniform float gr,mat,solid,am;uniform vec3 ptr;
      void main(){
        vec2 px=vec2(v.x,1.-v.y)*res;vec4 q=texture2D(n,px*gr+off);float k=(q.r-.502)*8.5*am;
        float d=ptr.z*exp(-pow(distance(px,ptr.xy)/(62./gr/512.),2.));
        vec2 uv=v+(q.gb-.5)*vec2(.16,.13)*d;
        float h=(texture2D(f,uv).r-.02)*1.03;float m=clamp(h*(1.-h)*4.,0.,1.);
        float w=smoothstep(-.02,.02,h+k*(.29+.25*d)*(.10+m)-.47);
        float a=max(solid,max(1.-w,1.-smoothstep(.80,.88,h)));
        a*=step((q.b-.5)*1.5+.5,mat*1.55-.28);
        gl_FragColor=vec4(vec3(w)*a,a);}`));
    gl.linkProgram(p); gl.useProgram(p);
    const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const a = gl.getAttribLocation(p, 'a'); gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 0, 0);
    U = Object.fromEntries(['f', 'n', 'res', 'off', 'gr', 'mat', 'solid', 'am', 'ptr'].map(k => [k, gl.getUniformLocation(p, k)]));
    noise = gl.createTexture(); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, noise); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, N, N, 0, gl.RGBA, gl.UNSIGNED_BYTE, tex8);
    for (const [k, v] of [[gl.TEXTURE_WRAP_S, gl.REPEAT], [gl.TEXTURE_WRAP_T, gl.REPEAT], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    gl.uniform1i(U.f, 0); gl.uniform1i(U.n, 1); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
  }
  let ok = !!gl; if (ok) try { setup() } catch (e) { console.warn(e); ok = false }
  function fallback(F) { if (F.img) return; F.img = new Image(); F.img.alt = ''; F.img.src = `fig/${F.name}.webp`; F.el.replaceChildren(F.img) }
  function drop(F) { if (F.v) { F.v.pause(); F.v = null; fallback(F) } }     // stillbildet tar over
  function load(F) {
    if (F.v || F.img) return;
    if (!ok || still) return fallback(F);
    const v = F.v = document.createElement('video'); v.muted = v.loop = v.playsInline = true; v.preload = 'auto'; v.tabIndex = -1; v.setAttribute('aria-hidden', 'true'); v.setAttribute('playsinline', ''); v.setAttribute('muted', ''); v.src = `fig/${F.name}.mp4`;
    v.onerror = () => drop(F);
    F.t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, F.t);
    for (const [k, w] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, w);
    F.c = document.createElement('canvas'); F.x = F.c.getContext('2d'); F.el.append(v, F.c);                            // Safari spiller bare av seg selv når videoen ligger på siden
  }
  function draw(F, dt) {
    const v = F.v; if (!v) return;
    const r = F.el.getBoundingClientRect(); if (r.bottom < -40 || r.top > innerHeight + 40 || r.right < 0 || r.left > innerWidth || !r.width) return;
    if (v.paused) v.play().catch(e => { if (e.name === 'NotAllowedError') drop(F) });                                // før bildene er her: iPhone henter dem først når den blir bedt om å spille. I strømsparing får den ikke lov
    if (v.readyState < 2) return;
    const dpr = Math.min(devicePixelRatio || 1, 2), lw = F.el.offsetWidth, w = Math.min(Math.round(lw * dpr), 2600), h = Math.round(w * F.d.h / F.d.w), k = w / lw;
    if (F.c.width !== w || F.c.height !== h) { F.c.width = w; F.c.height = h }
    if (G.width < w || G.height < h) { G.width = Math.max(G.width, w); G.height = Math.max(G.height, h) }
    F.mat = still ? 1 : Math.min(1, F.mat + dt / 620);
    gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, F.t); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, v);
    gl.uniform2f(U.res, w, h); gl.uniform2f(U.off, still ? 0 : Math.random(), still ? 0 : Math.random()); const f = Math.min(1, Math.max(.42, lw / 520)); gl.uniform1f(U.gr, 1.12 / k / N / f); gl.uniform1f(U.am, .45 + .55 * f);          // små figurer: finere korn og mindre av det, så ansiktet fortsatt kan leses
    gl.uniform1f(U.mat, F.mat); gl.uniform1f(U.solid, F.name === 'trunk' ? 1 : 0);
    const s = lw / r.width; gl.uniform3f(U.ptr, (ptr.x - r.left) * k * s, (ptr.y - r.top) * k * s, still ? 0 : ptr.s || 0);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    F.x.clearRect(0, 0, w, h); F.x.drawImage(G, 0, G.height - h, w, h, 0, 0, w, h);
  }
  const near = new IntersectionObserver(es => es.forEach(e => { const F = e.target._f; if (e.isIntersecting) load(F); F.near = e.isIntersecting; if (!e.isIntersecting && F.v) F.v.pause() }), { rootMargin: '70% 20%' });
  const seen = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target._f.go = true; seen.unobserve(e.target) } }), { threshold: .12 });
  document.querySelectorAll('[data-fig]').forEach(el => {
    const name = el.dataset.fig, d = D.fig[name], F = el._f = { el, name, d, mat: 0 }; el.style.aspectRatio = `${d.w} / ${d.h}`; figs.push(F); near.observe(el); seen.observe(el);
  });
  addEventListener('pointermove', e => { if (e.pointerType === 'mouse') { ptr.x = e.clientX; ptr.y = e.clientY; ptr.s = 1 } }, { passive: true });
  let last = 0;
  (function loop(t) { requestAnimationFrame(loop); const dt = t - last; if (dt < TICK - 4 || document.hidden || !ok) return; last = t; for (const F of figs) if (F.near && F.go) draw(F, Math.min(dt, 120)) })(0);
  if (ok) G.addEventListener('webglcontextlost', () => { ok = false; figs.forEach(drop) });
  window.Grain = { still, tex: tex8, frame: name => { const F = figs.find(f => f.name === name); return F && F.v ? Math.floor(F.v.currentTime * D.fps) % F.d.n : 0 }, fig: name => figs.find(f => f.name === name) };
})();
