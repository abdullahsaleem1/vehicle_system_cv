// Builds the marketing site into dist/. No packages needed:  node build.mjs
// Addresses come from the environment, so the same source serves a demo and a real domain.
import { cpSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import en from './content/en.mjs';
import ur from './content/ur.mjs';
import { scene } from './scene.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const trim = (u) => u.replace(/\/+$/, '');
const PORTAL = trim(process.env.PORTAL_URL || 'http://localhost:5210');
const API = trim(process.env.API_URL || 'http://localhost:8080/api/v1');
const SITE = trim(process.env.SITE_URL || '');
const out = join(here, process.env.OUT_DIR || 'dist');

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const txt = esc;
/** The residents' portal, opened in the language of the page. */
const portal = (c, path = '') => `${PORTAL}/${path}${c.lang === 'ur' ? '?lang=ur' : ''}`;

function page(c, file, title, description, body) {
  const root = c.lang === 'en' ? '' : '../';
  const link = (href) => (href.startsWith('#') && file !== 'index.html' ? `./${href}` : href);
  const alt = SITE ? `<link rel="canonical" href="${SITE}/${c.lang === 'en' ? '' : 'ur/'}${file === 'index.html' ? '' : file}">
<link rel="alternate" hreflang="en" href="${SITE}/${file === 'index.html' ? '' : file}"><link rel="alternate" hreflang="ur" href="${SITE}/ur/${file === 'index.html' ? '' : file}">
<meta property="og:image" content="${SITE}/img/gate-log.webp">` : '';
  const nav = c.nav.map(([h, l]) => `<a href="${link(h)}"${h === file ? ' aria-current="page"' : ''}>${txt(l)}</a>`).join('');
  return `<!DOCTYPE html>
<html lang="${c.lang}" dir="${c.dir}">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${txt(title)}</title><meta name="description" content="${txt(description)}">
<meta property="og:title" content="${txt(title)}"><meta property="og:description" content="${txt(description)}"><meta property="og:type" content="website">
${alt}
<link rel="icon" href="${root}favicon.png"><link rel="preload" href="${root}fonts/${c.lang === 'ur' ? 'nastaliq' : 'overpass'}.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="${root}site.css"><script src="${root}site.js" defer></script>
</head>
<body data-api="${esc(API)}">
<a class="skip" href="#main">${txt(c.skip)}</a>
<header><div class="wrap bar">
<a class="logo" href="./" dir="ltr">IVVSP</a>
<nav id="nav" aria-label="${txt(c.menu)}">${nav}</nav>
<a class="lang" href="${c.other.href}${file === 'index.html' ? '' : file}" lang="${c.other.lang}" hreflang="${c.other.lang}">${c.other.label}</a>
<a class="btn small" href="${portal(c)}">${txt(c.signIn)}</a>
<button class="burger" type="button" aria-expanded="false" aria-controls="nav">${txt(c.menu)}</button>
</div></header>
<main id="main">${body}</main>
<footer><div class="wrap foot"><div><p class="logo" dir="ltr">IVVSP</p><p>${txt(c.foot.about)}</p><p><strong>${txt(c.foot.emergency)}</strong></p></div>
<nav aria-label="${txt(c.foot.links)}">${file === 'index.html' ? '' : `<a href="./">${txt(c.home)}</a>`}${nav}<a href="${portal(c)}">${txt(c.signIn)}</a></nav></div></footer>
</body></html>
`;
}

const pairs = (list) => list.map(([h, p]) => `<div><h3>${txt(h)}</h3><p>${txt(p)}</p></div>`).join('');

function home(c) {
  const root = c.lang === 'en' ? '' : '../';
  const f = c.demo.fields;
  const field = (id, attrs) => `<label for="d-${id}">${txt(f[id])}</label><input id="d-${id}" name="${id}" ${attrs}>`;
  return `
<section class="hero"><div class="wrap hero-text"><h1>${txt(c.hero.h)}</h1><p class="lead">${txt(c.hero.p)}</p>
<p class="acts"><a class="btn light" href="${portal(c)}">${txt(c.hero.a)}</a><a class="btn line" href="#demo">${txt(c.hero.b)}</a></p></div>
${scene(c)}</section>

<section id="how" class="wrap"><h2>${txt(c.how.h)}</h2><ol class="road">${c.how.steps.map(([h, p]) => `<li><h3>${txt(h)}</h3><p>${txt(p)}</p></li>`).join('')}</ol></section>

<section id="residents" class="tint"><div class="wrap split"><div><h2>${txt(c.residents.h)}</h2><p class="lead">${txt(c.residents.p)}</p><div class="stackd">${pairs(c.residents.list)}</div>
<p class="acts"><a class="btn" href="${portal(c, 'register')}">${txt(c.residents.a)}</a></p></div>
<div class="phones" dir="ltr"><img src="${root}img/track.webp" width="780" height="1080" alt="${txt(c.residents.imgs[0])}"><img src="${root}img/visitors.webp" width="780" height="1300" loading="lazy" alt="${txt(c.residents.imgs[1])}"></div></div></section>

<section id="societies" class="wrap"><h2>${txt(c.societies.h)}</h2><p class="lead">${txt(c.societies.p)}</p>
<img class="shot" src="${root}img/gate-log.webp" width="2048" height="1450" loading="lazy" alt="${txt(c.societies.img)}"><div class="grid3">${pairs(c.societies.list)}</div></section>

<section class="signs"><div class="wrap"><h2>${txt(c.limits.h)}</h2><div class="grid4">${pairs(c.limits.list)}</div></div></section>

<section id="accuracy" class="wrap split"><div><h2>${txt(c.numbers.h)}</h2><p>${txt(c.numbers.p)}</p></div>
<div><dl class="bars">${c.numbers.bars.map(([l, v, t]) => `<div><dt>${txt(l)}</dt><dd><span class="fill w${v}"></span><b>${txt(t)}</b></dd></div>`).join('')}</dl><p class="note">${txt(c.numbers.note)}</p></div></section>

<section id="questions" class="tint"><div class="wrap split"><h2>${txt(c.faq.h)}</h2><div class="faq">${c.faq.list.map(([q, a]) => `<details><summary>${txt(q)}</summary><p>${txt(a)}</p></details>`).join('')}</div></div></section>

<section id="demo" class="wrap split"><div><h2>${txt(c.demo.h)}</h2><p class="lead">${txt(c.demo.p)}</p></div>
<form id="demo-form" novalidate data-ok="${txt(c.demo.ok)}" data-err="${txt(c.demo.err)}" data-many="${txt(c.demo.many)}" data-bad="${txt(c.demo.bad)}" data-sending="${txt(c.demo.sending)}">
${field('name', 'required minlength="2" maxlength="100" autocomplete="name"')}
${field('organisation', 'maxlength="150" autocomplete="organization"')}
${field('email', 'type="email" required maxlength="255" autocomplete="email" dir="ltr"')}
${field('phone', 'type="tel" maxlength="30" autocomplete="tel" dir="ltr"')}
<label for="d-message">${txt(f.message)}</label><textarea id="d-message" name="message" rows="4" maxlength="2000"></textarea>
<div class="trap" aria-hidden="true"><label for="d-website">Website</label><input id="d-website" name="website" tabindex="-1" autocomplete="off"></div>
<button class="btn" type="submit">${txt(c.demo.send)}</button><p class="note">${txt(c.demo.privacy)}</p><p class="result" role="status"></p></form></section>`;
}

function transparency(c) {
  const t = c.t;
  return `
<section class="hero plain"><div class="wrap hero-text"><h1>${txt(t.h)}</h1><p class="lead">${txt(t.p)}</p></div>
<div class="wrap" id="live" data-none="${txt(t.none)}"><p class="wait">${txt(t.loading)}</p><dl class="figures" hidden>${t.live.map(([k, l]) => `<div><dd data-k="${k}"></dd><dt>${txt(l)}</dt></div>`).join('')}</dl><p class="asof" hidden>${txt(t.asOf)} <span></span></p></div></section>
<section class="wrap grid2">${t.sections.map(([h, l]) => `<div><h2>${txt(h)}</h2><ul>${l.map((x) => `<li>${txt(x)}</li>`).join('')}</ul></div>`).join('')}</section>
<section class="tint"><div class="wrap narrow"><h2>${txt(t.del.h)}</h2><p>${txt(t.del.p)}</p><p class="acts"><a class="btn" href="${portal(c)}">${txt(t.del.a)}</a></p></div></section>`;
}

rmSync(out, { recursive: true, force: true });
mkdirSync(join(out, 'ur'), { recursive: true });
cpSync(join(here, 'public'), out, { recursive: true });
for (const [c, dir] of [[en, ''], [ur, 'ur/']]) {
  writeFileSync(join(out, `${dir}index.html`), page(c, 'index.html', c.title, c.description, home(c)));
  writeFileSync(join(out, `${dir}transparency.html`), page(c, 'transparency.html', c.t.title, c.t.description, transparency(c)));
}
console.log(`Built ${out}\n  portal ${PORTAL}\n  api    ${API}`);
