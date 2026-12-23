// Retakes every image in docs/images from the demo, so they never show real data.
//   scripts/demo.sh &  node scripts/screenshots.cjs
// Needs playwright-core and a Chromium: PLAYWRIGHT=<path to the module> CHROMIUM=<path to the browser>
const path = require('path'), fs = require('fs');
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright-core');
const base = process.env.BASE || 'http://127.0.0.1:8390', root = path.join(__dirname, '..'), out = path.join(root, 'docs/images');
const PAGES = ['today', 'ai', 'agents', 'infra', 'code', 'projects', 'seo'];
const wide = { width: 1440, height: 900 }, phone = { width: 390, height: 844 };
const SHOTS = [
  ...PAGES.map((p) => [p, p, wide]),
  ['calendar', 'today#calendar', wide],
  ['route', 'projects', wide, async (t) => { await t.evaluate(() => scrollTo(0, document.querySelector('.sea').getBoundingClientRect().top + scrollY - 12)); }],
  ['sheet', 'infra#site-atlas-docs', wide],
  ['search', 'today', wide, async (t) => { await t.keyboard.press('/'); await t.waitForTimeout(400); await t.keyboard.type('atlas'); }],
];

(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  const open = async (url, viewport, scale) => {
    const t = await (await b.newContext({ viewport, deviceScaleFactor: scale, reducedMotion: 'reduce' })).newPage();
    await t.goto(url); return t;
  };
  const small = {};
  await Promise.all([
    ...SHOTS.map(async ([name, url, size, act]) => {
      const t = await open(`${base}/${url}`, size, 1.25);
      await t.waitForSelector('.screen'); await t.waitForTimeout(1200);
      if (act) { await act(t); await t.waitForTimeout(500); }
      await t.screenshot({ path: path.join(out, `${name}.png`) });
    }),
    ...PAGES.map(async (p) => {
      const t = await open(`${base}/${p}`, phone, 2);
      await t.waitForSelector('.screen'); await t.addStyleTag({ content: '.desktop-navigation{display:none!important}' }); await t.waitForTimeout(1200);
      small[p] = (await t.screenshot()).toString('base64');
    }),
  ]);
  const font = fs.readFileSync(path.join(root, 'web/mona.woff2')).toString('base64');
  const cover = await open('about:blank', { width: 1600, height: 900 }, 1.25);
  await cover.setContent(`<style>
    @font-face { font-family: Mona; src: url(data:font/woff2;base64,${font}); font-weight: 200 900; font-stretch: 75% 125%; }
    * { box-sizing: border-box; margin: 0; } body { background: #0a0a0c; color: #f6f5f1; font-family: Mona; height: 900px; overflow: hidden; padding: 54px 60px 0; }
    h1 { font-size: 132px; line-height: 1.08; font-weight: 860; font-stretch: 125%; letter-spacing: -.05em; word-spacing: .05em; } h1 b { font-weight: inherit; background: #cdfb0a; color: #0a0a0c; border-radius: 24px; display: inline-block; line-height: .94; padding: 0 .11em .13em .08em; margin-top: .08em; }
    p { font-size: 27px; font-weight: 520; color: #b9b8b4; margin: 34px 0 44px; } .row { display: grid; grid-template-columns: repeat(7, 1fr); gap: 12px; }
    .row div { border-radius: 30px; overflow: hidden; height: 540px; } .row div:first-child { outline: 3px solid #3a3a40; outline-offset: -3px; } img { width: 100%; display: block; }
    .row div:nth-child(even) { margin-top: 34px; }</style>
    <h1>Everything you run,<br><b>one screen</b></h1><p>AI plans, coding agents, sites, servers, code, projects and SEO. Private, on your own machine.</p>
    <div class="row">${PAGES.map((p) => `<div><img src="data:image/png;base64,${small[p]}"></div>`).join('')}</div>`);
  await cover.evaluate(() => document.fonts.ready); await cover.waitForTimeout(300);
  await cover.screenshot({ path: path.join(out, 'cover.png') });
  const strip = await open('about:blank', { width: 1600, height: 1000 }, 1.25);
  await strip.setContent(`<style>* { margin: 0; box-sizing: border-box; } body { background: #0a0a0c; display: grid; grid-template-columns: repeat(4, 1fr); gap: 26px; padding: 44px; height: 1000px; } img { width: 100%; border-radius: 34px; border: 1px solid #333; }</style>
    ${['today', 'ai', 'projects', 'seo'].map((p) => `<img src="data:image/png;base64,${small[p]}">`).join('')}`);
  await strip.waitForTimeout(300); await strip.setViewportSize({ width: 1600, height: await strip.evaluate(() => Math.ceil(document.querySelector('img').getBoundingClientRect().height) + 88) });
  await strip.screenshot({ path: path.join(out, 'mobile.png') });
  await b.close();
})();
