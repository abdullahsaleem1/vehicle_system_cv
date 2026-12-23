(() => {
  const api = document.body.dataset.api;
  const lang = document.documentElement.lang === 'ur' ? 'ur-PK' : 'en-GB';

  const nav = document.getElementById('nav');
  const burger = document.querySelector('.burger');
  const toggle = (open) => { nav.classList.toggle('open', open); burger.setAttribute('aria-expanded', String(open)); };
  burger.addEventListener('click', () => toggle(!nav.classList.contains('open')));
  nav.addEventListener('click', () => toggle(false));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') toggle(false); });

  const form = document.getElementById('demo-form');
  if (form) form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const say = (key, good) => { const r = form.querySelector('.result'); r.textContent = key ? form.dataset[key] : ''; r.className = `result ${good ? 'good' : 'bad'}`; };
    if (!form.checkValidity()) { say('bad'); form.querySelector(':invalid').focus(); return; }
    const button = form.querySelector('button');
    const label = button.textContent;
    button.disabled = true; button.textContent = form.dataset.sending; say('');
    const body = Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, v.trim() || null]));
    try {
      const r = await fetch(`${api}/public/demo-requests`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      if (r.ok) { form.reset(); say('ok', true); } else say(r.status === 422 ? 'bad' : r.status === 429 ? 'many' : 'err');
    } catch { say('err'); }
    button.disabled = false; button.textContent = label;
  });

  const live = document.getElementById('live');
  if (live) fetch(`${api}/public/transparency`).then((r) => (r.ok ? r.json() : Promise.reject(r.status))).then((d) => {
    live.querySelectorAll('[data-k]').forEach((el) => { el.textContent = Number(d[el.dataset.k]).toLocaleString('en-GB'); });
    live.querySelector('.asof span').textContent = new Date(d.as_of).toLocaleString(lang, { dateStyle: 'long', timeStyle: 'short', timeZone: 'Asia/Karachi' });
    live.querySelector('.wait').remove();
    live.querySelectorAll('[hidden]').forEach((el) => { el.hidden = false; });
  }).catch(() => { live.querySelector('.wait').textContent = live.dataset.none; });
})();
