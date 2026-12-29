// Sidene folk finner i søk: klippet går når det er i bildet, knappene peker på siste versjon, og på mobil sendes siden til Mac-en
(() => {
  const b = document.querySelector('.clip'), v = b.firstElementChild; let off = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const play = () => v.play().catch(() => {});
  new IntersectionObserver(([e]) => { if (e.isIntersecting && !off) play(); else v.pause() }, { threshold: .3 }).observe(b);
  b.onclick = () => { off = !v.paused; off ? v.pause() : play() };
  if (navigator.maxTouchPoints > 1 && navigator.share) {
    const p = document.querySelector('.actions'), k = document.createElement('button'); k.className = 'btn'; k.type = 'button'; k.textContent = 'Send this to your Mac'; p.replaceChildren(k);
    k.onclick = () => navigator.share({ title: 'Grabbit for Mac', url: location.href.split('#')[0] }).catch(() => {});
    const top = document.querySelector('#bar [data-get]'); p.id = 'get'; top.href = '#get'; delete top.dataset.get;          // filen er til ingen nytte på mobil, heller ikke fra knappen øverst
  }
  fetch('https://api.github.com/repos/wiltrus/grabbit/releases/latest').then(r => r.ok ? r.json() : null).then(j => { if (j) for (const a of document.querySelectorAll('[data-get]')) { const f = j.assets.find(f => f.name.endsWith(a.dataset.get + '.dmg')); if (f) a.href = f.browser_download_url } }).catch(() => {});
})();
