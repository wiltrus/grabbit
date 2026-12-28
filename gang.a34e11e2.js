// Gjengen bak bildet: fem hoder som kikker over kanten og følger pekeren. Når et hode snur seg, glir ansiktet rundt innenfor
// omrisset, som står fast. Slik kan hodet aldri vrenges. Øynene er tegnet for seg. Kornet er det samme som i grain.js
(() => {
  const $ = s => document.querySelector(s), hero = $('.hero'), loot = $('.museum .loot'), back = $('.gang'), front = $('.grip'), sign = $('.museum .plaque'); if (!back) return;
  const smal = matchMedia('(max-width: 820px), (max-width: 1100px) and (orientation: portrait)');      // mobil og stående nettbrett: tre kaniner, bildet for seg og teksten under
  const still = Grain.still, W = 1792, H = 2240, clamp = (x, a = 0, b = 1) => Math.min(Math.max(x, a), b), mix = (a, b, t) => a + (b - a) * t, rand = (a, b) => a + Math.random() * (b - a);
  // c = midten av hodet, r = halve bredden, høyden og dybden, neck = der hodet slutter og jakken begynner, ear = der ørene starter,
  // edge = så langt ned på fotoet bildekanten går når de kikker, x = plass i bredden, k/d = hvor rask og hvor treg,
  // side = halve bredden av hodet for hver 40. rad, med første rad først (målt på fotoet, litt innenfor kanten)
  const crew = [
    { n: 1, c: [907, 900], r: [268, 350, 300], neck: [1230, 1500], ear: 640, edge: 1090, x: .105, s: 1.00, k: 74, d: 90,  eyes: [[821, 945, 0, 0, 17], [1017, 948, 1, 0, 17]], side: [680, 217, 233, 253, 263, 261, 259, 258, 265, 261, 258, 240, 223, 213, 203], hands: [-400, 430] },
    { n: 2, c: [880, 975], r: [300, 350, 320], neck: [1300, 1520], ear: 710, edge: 1160, x: .300, s: 1.06, k: 52, d: 190, eyes: [[785, 1004, 1, 0, 18], [981, 1004, 1, 0, 18]], side: [760, 241, 253, 273, 286, 291, 295, 294, 301, 304, 303, 296, 293, 292, 296], hands: [-430, 440] },
    { n: 3, c: [890, 1010], r: [259, 345, 290], neck: [1330, 1700], ear: 760, edge: 1395, x: .500, s: .88, k: 26, d: 300, eyes: [[802, 1108, -1, -6, 18.5], [999, 1107, 0, -5.5, 18.5]], side: [800, 232, 233, 246, 250, 251, 249, 254, 259, 255, 253, 236, 220, 209, 193], hands: [-390, 400] },
    { n: 4, c: [895, 920], r: [273, 345, 300], neck: [1130, 1330], ear: 660, edge: 1100, x: .700, s: 1.02, k: 62, d: 130, eyes: [[804, 988, 1, -1, 17.5], [1000, 988, -3, -1, 17.5]], side: [720, 225, 239, 259, 265, 264, 265, 273, 270, 268, 258, 240], hands: [-440, 440] },
    { n: 5, c: [888, 975], r: [274, 350, 300], neck: [1300, 1500], ear: 700, edge: 1170, x: .892, s: .98, k: 96, d: 40,  eyes: [[804, 1048, -3, 1, 18], [1001, 1048, 1, 1, 18]], side: [760, 240, 246, 262, 271, 271, 267, 271, 271, 269, 265, 251, 231, 220, 207], hands: [-420, 400] },
  ];
  const HANDS = [[411, 372, 'hand1'], [423, 384, 'hand2']];
  // Tastene henger rett under hendene som holder i bildet. n = hvem, i = hvilken hånd, p = plass fra midten, h = hvor langt ned hånden er (minus er løftet), q = hodet, som følger etter
  const TAST = [['c', 2, 1, -1], ['a', 3, 0, 0], ['s', 4, 0, 1]].map(([k, n, i, p]) => ({ k, n, i, p, h: 0, v: 0, q: 0, on: 0 })), tast = (m, i) => TAST.find(a => a.n === m.n && (i === undefined || a.i === i)), PITCH = 398, OVER = 190;      // OVER = så mange piksler over kanten hendene kan løftes
  // ---------- WebGL ----------
  const VS = `precision highp float;attribute vec3 p;uniform vec2 dim,res,org;uniform float sc,hand,ang,foot;uniform vec3 C,R,rot;uniform vec4 neck;uniform vec2 ear;varying vec2 v,q;
    void main(){v=p.xy;q=p.xy*dim;vec2 o;
      if(hand>.5){vec2 d=(q-dim*.5)*vec2(hand>1.5?-1.:1.,1.);float c=cos(ang),s=sin(ang);o=org+vec2(d.x*c-d.y*s,d.x*s+d.y*c)*sc;}
      else{
        // s = -1 og 1 er kanten av hodet. Den blir stående, og det som er mellom, glir rundt
        vec2 d=q-C.xy;float w=1.-smoothstep(neck.x,neck.y,q.y),on=w*smoothstep(neck.z-40.,neck.z+200.,q.y),s0=clamp(d.x/p.z,-1.,1.),e=1.-s0*s0,t=asin(s0+.09*s0*e*on);
        t+=rot.x*on*(1.-t*t/2.4674);d.x+=(sin(t)-s0)*p.z;d.y+=on*(sin(rot.y)*R.z*sqrt(e)+.09*d.y*e);
        float up=max(neck.z-q.y,0.),k=min(up/620.,1.2),b=q.x<C.x?ear.x:ear.y;d.x*=mix(1.,cos(rot.x),min(up/500.,1.));d+=vec2(b,abs(b)*.32)*k*k*620.;d.y+=up*(1.-cos(rot.y));d.x+=sin(rot.x)*34.*w;
        float c=cos(rot.z*w),s=sin(rot.z*w);vec2 u=d-vec2(0.,R.y),m=vec2(u.x*c-u.y*s,u.x*s+u.y*c)+vec2(0.,R.y);
        o=org+(C.xy+m)*sc;o.y+=smoothstep(1700.,dim.y,q.y)*foot;}
      gl_Position=vec4(o/res*vec2(2.,-2.)+vec2(-1.,1.),0.,1.);}`;
  const FS = `precision highp float;varying vec2 v,q;uniform sampler2D f,n,eye;uniform vec2 off,look;uniform float gr,hand,row,blink,cut,inv,hgt,pop;uniform vec3 e0,e1;uniform vec4 at;
    float one(vec2 e,vec3 i,float col,float h){
      if(abs(e.x)>62.||abs(e.y)>31.)return h;float m=texture2D(eye,vec2((col+e.x/128.+.5)/2.,(row+e.y/64.+.5)/5.)).r;
      vec2 c=i.xy+look;h=mix(h,.03,m*(1.-smoothstep(i.z-1.,i.z+2.,distance(e,c))));h=mix(h,1.,m*(1.-smoothstep(2.5,5.,distance(e,c+vec2(-6.,-8.)))));
      float l=mix(-30.,21.,blink)+e.x*e.x*mix(.010,-.006,blink);h=mix(h,.74,m*(1.-smoothstep(-1.,1.,e.y-l)));return mix(h,.02,m*(1.-smoothstep(2.,5.,abs(e.y-l))));}
    vec2 bulge(vec2 p,vec2 c){vec2 d=(p-c)/vec2(96.,66.);return c+(p-c)*(1.-pop*max(0.,1.-dot(d,d)));}
    void main(){
      vec2 px=vec2(gl_FragCoord.x,hgt-gl_FragCoord.y);if(px.y>cut)discard;
      vec2 g=q;if(hand<.5)g=bulge(bulge(q,at.xy),at.zw);vec4 t=texture2D(f,hand<.5?g/vec2(1792.,2240.):v);float h=t.r;if(hand<.5){h=one(g-at.xy,e0,0.,h);h=one(g-at.zw,e1,1.,h);}
      float k=(texture2D(n,px*gr+off).r-.502)*8.5;h=(h-.02)*1.03;float m=clamp(h*(1.-h)*4.,0.,1.);
      float w=smoothstep(-.02,.02,h+k*.27*(.10+m)-.47),a=smoothstep(.40,.60,t.a+k*.05);
      gl_FragColor=vec4(vec3(mix(w,1.-w,inv))*a,a);}`;
  const GX = 40, GY = 56;
  /** rutenettet: 7 ruter utenfor hodet på hver side og 26 innenfor, så kanten av hodet alltid er en egen linje */
  function mesh(gl, m) {
    const pts = [], ix = []; for (let y = 0; y <= GY; y++) for (let x = 0; x <= GX; x++) {
      if (!m) { pts.push(x / GX, y / GY, 1); continue } const w = m.side[clamp(y - m.side[0] / 40, 0, m.side.length - 2) + 1], l = m.c[0] - w, r = m.c[0] + w;
      pts.push((x < 7 ? l * x / 7 : x > 33 ? r + (W - r) * (x - 33) / 7 : m.c[0] + w * Math.sin((x - 20) / 13 * Math.PI / 2)) / W, y / GY, w);
    }
    for (let y = 0; y < GY; y++) for (let x = 0; x < GX; x++) { const a = y * (GX + 1) + x, b = a + 1, c = a + GX + 1, d = c + 1; ix.push(a, c, b, b, c, d) }
    const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(pts), gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(ix), gl.STATIC_DRAW); return b;
  }
  function make(cv, inv) {
    const gl = cv.getContext('webgl', { premultipliedAlpha: true, antialias: false, alpha: true }); if (!gl) return null;
    const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(o)); return o };
    const p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(p)); gl.useProgram(p);
    const l = gl.getAttribLocation(p, 'p'), use = b => { gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.vertexAttribPointer(l, 3, gl.FLOAT, false, 0, 0) }; gl.enableVertexAttribArray(l);
    const u = {}; for (let i = 0, n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i < n; i++) { const k = gl.getActiveUniform(p, i).name; u[k] = gl.getUniformLocation(p, k) }
    const tex = (src, rep) => { const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); if (src.length) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 512, 512, 0, gl.RGBA, gl.UNSIGNED_BYTE, src); else gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
      for (const [k, w] of [[gl.TEXTURE_WRAP_S, rep ? gl.REPEAT : gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, rep ? gl.REPEAT : gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, w); return t };
    gl.activeTexture(gl.TEXTURE1); tex(Grain.tex, true); gl.activeTexture(gl.TEXTURE0); gl.uniform1i(u.f, 0); gl.uniform1i(u.n, 1); gl.uniform1i(u.eye, 2); gl.uniform1f(u.inv, inv ? 1 : 0);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.enable(gl.CULL_FACE); gl.cullFace(gl.BACK);
    return { gl, u, tex, cv, use, n: GX * GY * 6 };
  }
  // ---------- tilstand ----------
  for (const m of crew) Object.assign(m, { yaw: 0, pitch: 0, vy: 0, vp: 0, lift: 0, vl: 0, want: 0, grip: 0, vg: 0, hold: 0, el: 0, er: 0, vel: 0, ver: 0, lx: 0, ly: 0, blink: 0, pop: 0, nod: -1e9, next: rand(900, 3500), aim: null, till: 0, down: 0, inn: 0, back: 0, seen: [] });
  let A, B, box, ptr = { x: 0, y: 0, t: -1e9 }, mood = 'hide', born = 0, t0 = 0, last = 0, tick = 0, seed = [0, 0], on = true, few = false;
  const now = () => performance.now(), up = m => { m.want = 1; m.hold = 1 };
  function mal() {
    const h = hero.getBoundingClientRect(), r = loot.getBoundingClientRect(), dpr = Math.min(devicePixelRatio || 1, 2, Math.sqrt(7e6 / (h.width * h.height))); few = smal.matches;
    box = { w: h.width, h: h.height, edge: r.top - h.top, bottom: r.bottom - h.top, dpr }; box.s = Math.min(h.width / (few ? 1950 : 4500), (box.edge - 60) / 1235, .46);
    // k = tastene, g = hendene. På smale skjermer er tastene store i forhold til kaninene, ellers blir de knøttsmå, men aldri så store at de dekker øyet til fisken
    const hoy = r.height, f = Math.max(box.w / 3072, hoy / 1152), oye = [2655 * f - (3072 * f - box.w) * .97, 425 * f - (1152 * f - hoy) / 2 - 2];      // oye = øyet til fisken på smale skjermer: venstre kant og overkant
    box.k = few ? Math.min(hoy / 1270, Math.max(oye[0] - box.w / 2, oye[1] - 22 * box.s) / 582) : box.s; box.g = few ? box.k * .84 : box.s;
    // tastene står midt i bildet. På brede skjermer flytter de seg bare hvis skiltet med teksten er i veien
    const p = sign.getBoundingClientRect(), side = p.right - h.left + 26 + (1.5 * PITCH - 15) * box.k; box.cx = few ? box.w / 2 : p.top - r.top < 660 * box.k ? Math.max(box.w / 2, side) : box.w / 2;
    hero.style.setProperty('--k', box.k.toFixed(4) + 'px'); hero.style.setProperty('--kt', (few ? 22 * box.s + 190 * box.g - 4 * box.k : 208 * box.k).toFixed(1) + 'px'); hero.style.setProperty('--cx', box.cx.toFixed(1) + 'px');
  }
  function size() {
    mal(); const { dpr } = box;
    for (const [g, top, hgt] of [[A, 0, box.h], [B, box.edge - OVER, 440]]) { g.cv.width = Math.round(box.w * dpr); g.cv.height = Math.round(hgt * dpr); g.top = top; g.hgt = hgt }
    front.style.top = box.edge - OVER + 'px';
  }
  const place = m => ({ x: few ? { 2: .17, 3: .5, 4: .83 }[m.n] * box.w : m.x * box.w + (box.cx - box.w / 2) * ({ 2: .3, 3: 1, 4: .6 }[m.n] || 0), s: box.s * m.s });
  const team = () => few ? crew.filter(m => m.n > 1 && m.n < 5) : crew;
  // ser de ned, lener de seg opp og fram, så øynene ikke forsvinner bak kanten
  // på mobil er tastene store i forhold til kaninene, og da må kanin 2 og 4 litt høyere, så hendene ikke dekker øynene
  const org = m => { const { x, s } = place(m); return [x - m.c[0] * s + Math.sin(m.yaw) * 46 * s, box.edge - (m.edge + (few && box.w < 600 && { 2: 95, 4: 80 }[m.n] || 0) - (1 - m.lift) * (m.edge - 20) + Math.max(0, m.pitch) * 230 * clamp(m.lift * 2 - 1) + (still ? 0 : Math.sin(last / 760 + m.n * 1.9) * 7) - (tast(m)?.q || 0)) * s, s] };
  const head = m => { const [x, y, s] = org(m); return [x + m.c[0] * s, y + m.c[1] * s, s] };
  // ---------- hva de ser på ----------
  function target(m, t) {
    const a = tast(m); if (a?.on && mood === 'look') return [box.cx + a.p * PITCH * box.k, box.edge + 420 * box.k];       // den som trykker, ser på tasten
    if (mood === 'heist') { const k = clamp((t - t0 - 250) / 1700), f = Heist.target(), h = hero.getBoundingClientRect(); return [mix(box.w * .62, f[0] - h.left, k * k), mix(box.edge + 160, f[1] - h.top, k)] }
    if (mood === 'caught') { const k = t - t0; if (k < 620) { const l = team(), o = l[(l.indexOf(m) + (m.n % 2 ? 1 : l.length - 1)) % l.length], q = head(o); return [q[0], q[1]] } return null }
    if (t - ptr.t < 3200) { while (m.seen.length > 1 && m.seen[1][2] < t - m.d) m.seen.shift(); const p = m.seen[0] || [ptr.x, ptr.y]; return p }
    if (t > m.till) { const r = Math.random(), o = team()[Math.floor(rand(0, team().length))], q = head(o); m.till = t + rand(900, 3200); m.aim = r < .38 ? null : r < .72 || o === m ? [box.w * rand(.55, .8), box.edge + 170] : [q[0], q[1]] }
    return m.aim;
  }
  function step(m, t, dt) {
    const h = head(m), g = target(m, t), dx = g ? (g[0] - h[0]) / box.s : 0, dy = g ? (g[1] - h[1]) / box.s : 40, D = 1050;
    const ty = g ? clamp(Math.atan2(dx, D) * .66, -.56, .56) : 0, no = (t - m.nod) / 620, tp = (g ? clamp(Math.atan2(dy, D) * .5, -.34, .34) : .02) + (no > 0 && no < 1 ? Math.sin(no * 12.57) * .34 : 0), c = 2 * Math.sqrt(m.k) * .72, y0 = m.vy;
    m.vy += ((ty - m.yaw) * m.k - m.vy * c) * dt; m.yaw += m.vy * dt; m.vp += ((tp - m.pitch) * m.k - m.vp * c) * dt; m.pitch += m.vp * dt;
    // øynene kommer først, hodet etter
    const ex = clamp((g ? Math.atan2(dx, D) : 0) * 13 + (ty - m.yaw) * 34, -18, 18), ey = clamp((g ? Math.atan2(dy, D) : 0) * 7 + (tp - m.pitch) * 22, -8, 9), q = Math.min(1, dt * 26); m.lx += (ex - m.lx) * q; m.ly += (ey - m.ly) * q;
    m.pop += ((mood === 'caught' ? .42 : .12) - m.pop) * Math.min(1, dt * 14);
    // opp og ned
    const kl = m.want > m.lift ? 95 : 260, cl = 2 * Math.sqrt(kl) * (m.want > m.lift ? .58 : .8), v0 = m.vl; m.vl += ((m.want - m.lift) * kl - m.vl * cl) * dt; m.lift += m.vl * dt;
    m.vg += ((m.hold - m.grip) * 240 - m.vg * 20) * dt; m.grip = Math.min(1.12, m.grip + m.vg * dt);
    // hånden på tasten: løftes, smeller ned, og hodet følger med
    const a = tast(m); if (a) { const w = a.on > 0 ? 136 : a.on < 0 ? -135 : 0, ka = a.on > 0 ? 3200 : a.on < 0 ? 900 : 260, ca = 2 * Math.sqrt(ka) * (a.on > 0 ? .62 : .85); a.v += ((w - a.h) * ka - a.v * ca) * dt; a.h += a.v * dt; a.q += (a.h * (a.h > 0 ? .26 : .2) - a.q) * Math.min(1, dt * 26) }
    // ørene henger etter
    const push = -(m.vy - y0) / dt * .011 - m.vy * .035, sag = (m.vl - v0) / dt * .0012; for (const [e, v, s] of [['el', 'vel', -1], ['er', 'ver', 1]]) { m[v] += ((push + s * sag * -1 - m[e]) * 130 - m[v] * 9) * dt; m[e] = clamp(m[e] + m[v] * dt, -.42, .42) }
    // blunk
    m.next -= dt * 1000; if (m.next < 0) m.next = Math.random() < .2 ? 190 : rand(1500, 5200) * (m.n === 2 ? 1.7 : 1), m.b0 = t; const b = (t - (m.b0 || -1e9)) / 150; m.blink = b < 1 ? Math.sin(Math.PI * b) : 0;
    // dukker når du peker på dem
    poke(m, t); if (m.down && t > m.down) { m.down = 0; m.want = .40; setTimeout(() => { if (!m.down) { up(m); m.back = now() + 500 } }, rand(320, 620)) }
  }
  /** pekeren må hvile litt på hodet før det dukker, ellers skremmer et raskt sveip bort hele gjengen */
  function poke(m, t) {
    const [x, y, s] = head(m), on = mood === 'look' && t - ptr.t < 3200 && Math.hypot(ptr.x - x, (ptr.y - y) / 1.25) < 300 * s; if (!on || m.down || m.want < .9 || m.lift < .85) { if (!on) m.inn = 0; return }
    m.inn = m.inn || t; if (t - m.inn < 90 || ptr.t < m.back) return; m.want = m.hold = m.inn = 0; m.down = t + rand(480, 900);
  }
  // ---------- tegn ----------
  function draw(t) {
    if (t - tick > 78) { tick = t; seed = [Math.random(), Math.random()] }
    for (const g of [A, B]) {
      const { gl, u, cv } = g, k = box.dpr; gl.viewport(0, 0, cv.width, cv.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.uniform2f(u.res, box.w, g.hgt); gl.uniform1f(u.gr, 1.12 / k / 512); gl.uniform1f(u.hgt, cv.height);
      if (g === A) {
        gl.uniform1f(u.hand, 0); gl.uniform2f(u.dim, W, H); gl.uniform1f(u.cut, 1e6); gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, A.eye); gl.activeTexture(gl.TEXTURE0);
        for (const m of [...team()].sort((a, b) => (a.n % 2) - (b.n % 2))) {
          if (m.lift < .02 && !m.want) continue; const [x, y, s] = org(m); g.use(m.net); gl.bindTexture(gl.TEXTURE_2D, m.tex); gl.uniform2f(u.org, x, y); gl.uniform1f(u.sc, s); gl.uniform2f(u.off, seed[0] - x / 460, seed[1] - y / 460);
          gl.uniform3f(u.C, ...m.c, 0); gl.uniform3f(u.R, ...m.r); gl.uniform4f(u.neck, ...m.neck, m.ear, 0); gl.uniform3f(u.rot, m.yaw, m.pitch, m.yaw * .10 + m.er * .06); gl.uniform2f(u.ear, m.el, m.er);
          gl.uniform4f(u.at, m.eyes[0][0], m.eyes[0][1], m.eyes[1][0], m.eyes[1][1]); gl.uniform3f(u.e0, ...m.eyes[0].slice(2)); gl.uniform3f(u.e1, ...m.eyes[1].slice(2)); gl.uniform2f(u.look, m.lx, m.ly); gl.uniform1f(u.pop, m.pop); gl.uniform1f(u.foot, Math.max(0, box.bottom + 24 - y - H * s)); gl.uniform1f(u.blink, m.blink); gl.uniform1f(u.row, m.n - 1);
          gl.drawElements(gl.TRIANGLES, g.n, gl.UNSIGNED_SHORT, 0);
        }
      } else {
        for (const m of team()) if (m.grip > .02) for (const i of [0, 1]) {
          if (m.n === 3 && i) continue; const { x, s } = place(m), a = tast(m, i), [w, h] = HANDS[i], hx = a ? box.cx + a.p * PITCH * box.k : few ? (i ? Math.max(.985 * box.w, box.cx + PITCH * box.k + 440 * box.g) : Math.min(.02 * box.w, box.cx - PITCH * box.k - 440 * box.g)) : x + m.hands[i] * s, hs = (a || few ? box.g : s) * 1.02, off = (1 - m.grip); gl.bindTexture(gl.TEXTURE_2D, B.hand[i]); gl.uniform1f(u.hand, 1); gl.uniform2f(u.dim, w, h); gl.uniform1f(u.sc, hs); gl.uniform1f(u.ang, a ? a.p * .05 - a.h * .0004 * (a.p || .6) : (i ? 1 : -1) * .06 + m.n * .013);
          gl.uniform2f(u.org, hx, OVER + (22 + off * 330) * s + (a ? a.h * box.k : 0)); gl.uniform1f(u.cut, m.grip < .9 ? (OVER + mix(0, h * hs, clamp((m.grip - .55) / .35))) * k : 1e6); gl.uniform2f(u.off, seed[0] + i * .3 + m.n * .17, seed[1]); gl.drawElements(gl.TRIANGLES, g.n, gl.UNSIGNED_SHORT, 0);
        }
      }
    }
  }
  function loop(t) { requestAnimationFrame(loop); if (!on || document.hidden || A.gl.isContextLost()) { last = t; return } let dt = Math.min((t - last) / 1000, .05); last = t; for (; dt > 0; dt -= .0125) for (const m of team()) step(m, t, Math.min(dt, .0125)); draw(t) }
  // ---------- i gang ----------
  document.querySelectorAll('.hero .btn').forEach(b => b.addEventListener('pointerenter', () => crew.forEach((m, i) => m.nod = now() + i * 90)));
  // når en tast går i bunn, rykker hele bildet. Det tyngste rykket er S
  const smell = k => hero.animate([{ translate: '0 0' }, { translate: `0 ${k === 's' ? 20 : 13}px`, offset: .16 }, { translate: `0 ${k === 's' ? -7 : -4}px`, offset: .46 }, { translate: '0 2px', offset: .72 }, { translate: '0 0' }], { delay: 45, duration: k === 's' ? 420 : 340, easing: 'ease-out' });
  const load = src => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = 'gang/' + src });
  mal(); hero.classList.add('held');
  (async () => {
    try { A = make(back, false); B = make(front, false); if (!A || !B) throw Error('ingen WebGL') } catch (e) { console.warn(e); hero.classList.add('flat'); hero.classList.remove('held'); return }
    const im = await Promise.all([...crew.map(m => load(m.n + '.webp')), load('eyes.png'), ...HANDS.map(h => load(h[2] + '.webp'))]);
    crew.forEach((m, i) => { m.tex = A.tex(im[i]); m.net = mesh(A.gl, m) }); B.use(mesh(B.gl)); A.gl.activeTexture(A.gl.TEXTURE2); A.eye = A.tex(im[5]); B.hand = [B.tex(im[6]), B.tex(im[7])];
    size(); new ResizeObserver(() => { size(); if (still) draw(0) }).observe(hero); new IntersectionObserver(e => { on = e.at(-1).isIntersecting }).observe(hero);
    for (const g of [A, B]) g.cv.addEventListener('webglcontextlost', () => { on = false; hero.classList.add('flat'); hero.classList.remove('held') });
    if (still) { for (const m of crew) m.lift = m.grip = 1; return draw(0) }
    addEventListener('pointermove', e => { const h = hero.getBoundingClientRect(); ptr = { x: e.clientX - h.left, y: e.clientY - h.top, t: now() }; for (const m of crew) m.seen.push([ptr.x, ptr.y, ptr.t]) }, { passive: true });
    addEventListener('pointerdown', e => { const h = hero.getBoundingClientRect(); ptr = { x: e.clientX - h.left, y: e.clientY - h.top, t: now() }; for (const m of crew) m.seen.push([ptr.x, ptr.y, ptr.t]) }, { passive: true });
    loot.addEventListener('grabbed', () => { mood = 'heist'; t0 = now(); for (const m of crew) { m.down = 0; m.want = 1 } setTimeout(() => crew.forEach(m => m.hold = 0), 260); setTimeout(() => { if (mood === 'heist') { mood = 'caught'; t0 = now() } }, 2100) });
    loot.addEventListener('back', () => { mood = 'look'; crew.forEach((m, i) => { m.till = 0; setTimeout(() => { m.hold = 1 }, 120 + i * 60) }) });
    [2, 0, 4, 1, 3].forEach((i, k) => setTimeout(() => { crew[i].want = .42; setTimeout(() => up(crew[i]), 520 + k * 40) }, 260 + k * 150)); setTimeout(() => { mood = 'look' }, 1500);
    requestAnimationFrame(t => { last = t; loop(t) });
  })();
  // on: -1 = hånden løftes, 1 = ned, 0 = tilbake. Svarer true når det finnes en hånd å vente på
  const press = (k, on) => { const a = TAST.find(a => a.k === k), klar = !!a && !still && !!A && hero.classList.contains('held') && crew[a.n - 1].grip > .5; if (!a) return false; if (on > 0 && a.on <= 0 && klar) smell(k); a.on = on; return klar };
  window.Gang = { crew, press, draw: () => draw(now()), state: () => ({ mood, box }), look: (x, y) => { ptr = { x, y, t: now() }; for (const m of crew) m.seen.push([x, y, ptr.t]) } };
})();
