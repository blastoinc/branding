#!/usr/bin/env node
/*
 * Regenerates the Blasto Inc Open Graph cards and GitHub social preview banners
 * in the locked visual-refresh palette:
 *   - logos/og-image-light.png        1200x630  Concept 06 Light (Iridescent Horizon)
 *   - logos/og-image-dark.png         1200x630  Concept 03 Dark (Dusk Atelier)
 *   - social-previews/<repo>-social.png 1280x640 Concept 03 Dark (Dusk Atelier)
 *   - social-previews/repo-banners-sheet.png 2400x2860 contact sheet on Concept 06 Light
 *
 * Colors are read from tokens/brand-tokens.css, so the art follows the tokens.
 * Logo lockups, the Speed-B mark and repo icons are used as shipped (ember logo palette).
 *
 * Usage (from the repo root):
 *   node scripts/generate-og-social.cjs
 * Requires Playwright (PLAYWRIGHT_MODULE to point at it) with Google Chrome (or CHROME_PATH),
 * and the Outfit / Geist / Geist Mono fonts (BLASTO_FONT_DIR to point at them).
 * Renders strictly one page at a time in a single headless browser.
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');

const ROOT = path.resolve(__dirname, '..');
const CHROME = process.env.CHROME_PATH || ['/usr/local/bin/google-chrome', '/usr/bin/google-chrome', '/usr/bin/chromium'].find(p => fs.existsSync(p));
const FONT_DIR = process.env.BLASTO_FONT_DIR || '/usr/share/fonts/truetype/sand-box/google';

// ---------- tokens ----------
function readTokens() {
  const css = fs.readFileSync(path.join(ROOT, 'tokens/brand-tokens.css'), 'utf8');
  const block = (startMarker) => {
    const i = css.indexOf(startMarker);
    if (i < 0) throw new Error('token block not found: ' + startMarker);
    const open = css.indexOf('{', i);
    let depth = 0, j = open;
    for (; j < css.length; j++) { if (css[j] === '{') depth++; else if (css[j] === '}') { depth--; if (depth === 0) break; } }
    return css.slice(open + 1, j);
  };
  const vars = (txt) => {
    const out = {};
    const re = /(--blasto-[a-z0-9-]+)\s*:\s*([^;]+);/g; let m;
    while ((m = re.exec(txt))) out[m[1]] = m[2].replace(/\/\*[\s\S]*?\*\//g, '').trim();
    return out;
  };
  const light = vars(block(':root,\n:root[data-theme="light"] {'));
  const dark = Object.assign({}, light, vars(block(':root[data-theme="dark"] {')));
  return { light, dark };
}
const T = readTokens();
const v = (theme, name) => {
  const val = T[theme][name];
  if (!val) throw new Error('missing token ' + name + ' in ' + theme);
  return val;
};

// ---------- assets ----------
const dataUri = (rel, mime) => 'data:' + mime + ';base64,' + fs.readFileSync(path.join(ROOT, rel)).toString('base64');
const svgUri = (rel) => dataUri(rel, 'image/svg+xml');
const fontFace = (family, file, weight) =>
  "@font-face{font-family:'" + family + "';src:url('" + dataUri(path.relative(ROOT, path.join(FONT_DIR, file)), 'font/ttf') + "') format('truetype');font-weight:" + weight + ";font-style:normal;}";
const FONTS = [
  fontFace('Outfit', 'Outfit/Outfit-VariableFont_wght.ttf', '100 900'),
  fontFace('Geist', 'Geist/Geist-VariableFont_wght.ttf', '100 900'),
  fontFace('Geist Mono', 'Geist Mono/GeistMono-VariableFont_wght.ttf', '100 900'),
].join('\n');

// Repo social previews. icon = repo-icons/<icon>.svg. Order matches the contact sheet.
const REPOS = [
  { file: 'blasto', name: 'blasto', icon: 'blasto', pill: 'PLATFORM', sub: 'Platform specs, architecture &amp; ecosystem umbrella' },
  { file: 'core', name: 'core', icon: 'core', pill: 'RUNTIME', sub: 'Blasto Core worker engine &amp; execution runtime' },
  { file: 'node-desktop', name: 'node-desktop', icon: 'node-desktop', pill: 'SETUP', sub: 'Blasto Node — free Core setup helper for desktop' },
  { file: 'admin', name: 'admin', icon: 'admin', pill: 'OPS', sub: 'Blasto Admin — internal operations &amp; fleet console' },
  { file: 'website', name: 'website', icon: 'website', pill: 'WEB', sub: 'Blasto Inc public website &amp; docs at blasto.dev' },
  { file: 'branding', name: 'branding', icon: 'branding', pill: 'BRAND', sub: 'Single source of truth for Blasto Inc brand assets' },
  { file: 'bots', name: 'bots', icon: 'bots', pill: 'BOTS', sub: 'Blasto Bots — autonomous AI workflows web &amp; API' },
  { file: 'bots-app', name: 'bots-app', icon: 'bots-mobile', pill: 'BOTS', sub: 'Blasto Bots Mobile — iOS &amp; Android companion app' },
  { file: 'bots-desktop', name: 'bots-desktop', icon: 'bots-desktop', pill: 'BOTS', sub: 'Blasto Bots Desktop — native desktop workspace' },
  { file: 'vibe', name: 'vibe', icon: 'vibe', pill: 'VIBE', sub: 'Blasto Vibe — standards, checklists &amp; drift API' },
  { file: 'vibe-app', name: 'vibe-app', icon: 'vibe-mobile', pill: 'VIBE', sub: 'Blasto Vibe Mobile — floor checks on iOS &amp; Android' },
  { file: 'vibe-desktop', name: 'vibe-desktop', icon: 'vibe-desktop', pill: 'VIBE', sub: 'Blasto Vibe Desktop — standards studio for desktop' },
  { file: 'pulse', name: 'pulse', icon: 'pulse', pill: 'PULSE', sub: 'Blasto Pulse — live health &amp; monitoring web/API' },
  { file: 'pulse-mobile', name: 'pulse-mobile', icon: 'pulse-mobile', pill: 'PULSE', sub: 'Blasto Pulse Mobile — real-time alerts on mobile' },
  { file: 'pulse-desktop', name: 'pulse-desktop', icon: 'pulse-desktop', pill: 'PULSE', sub: 'Blasto Pulse Desktop — telemetry &amp; ops desktop app' },
  { file: 'command-center', name: 'command-center', icon: 'command-center', pill: 'COMMAND CENTER', sub: 'Command Center Web — unified Chief-of-Staff plane' },
  { file: 'command-center-desktop', name: 'command-center-desktop', icon: 'command-center-desktop', pill: 'COMMAND CENTER', sub: 'Command Center Desktop — Electron control plane' },
  { file: 'command-center-mobile', name: 'command-center-mobile', icon: 'command-center-mobile', pill: 'COMMAND CENTER', sub: 'Command Center Mobile — iOS, Android &amp; CarPlay' },
];

// ---------- shared decoration ----------
function marks(theme, w, h, pts) {
  const stroke = theme === 'light' ? v('light', '--blasto-line-strong') : v('dark', '--blasto-line-strong');
  const plus = pts.map(([x, y]) => '<path d="M' + (x - 9) + ' ' + y + 'h18M' + x + ' ' + (y - 9) + 'v18" />').join('');
  return '<svg class="marks" width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '"><g stroke="' + stroke + '" stroke-width="2" stroke-linecap="round" opacity=".9">' + plus + '</g></svg>';
}
function baseCss(theme) {
  const bg = v(theme, '--blasto-bg');
  const dot = theme === 'light' ? 'rgba(91, 88, 122, 0.13)' : 'rgba(164, 161, 181, 0.13)';
  return FONTS + `
  *{box-sizing:border-box;margin:0;padding:0}
  html,body{width:100%;height:100%;overflow:hidden}
  body{position:relative;background:${v(theme, '--blasto-canvas-gradient')};color:${v(theme, '--blasto-ink')};
       font-family:'Geist',Inter,sans-serif;-webkit-font-smoothing:antialiased;text-rendering:geometricPrecision}
  .dots{position:absolute;inset:0;background-image:radial-gradient(${dot} 1.4px, transparent 1.6px);background-size:24px 24px;background-position:12px 12px;
        -webkit-mask-image:radial-gradient(ellipse at 50% 50%, rgba(0,0,0,.35) 0%, #000 70%);}
  .marks{position:absolute;inset:0}
  .stage{position:absolute;inset:0}
  `;
}
const page = (w, h, css, body) => '<!doctype html><html><head><meta charset="utf-8"><style>' + css + '</style></head><body style="width:' + w + 'px;height:' + h + 'px">' + body + '</body></html>';

// ---------- OG cards (1200x630) ----------
function ogHtml(theme) {
  const lockup = svgUri(theme === 'light' ? 'logos/blasto-lockup-light.svg' : 'logos/blasto-lockup-dark.svg');
  const mark = svgUri('logos/blasto-mark-transparent.svg');
  const accent2 = theme === 'light'
    ? 'background:' + v('light', '--blasto-gradient-brand') + ';-webkit-background-clip:text;background-clip:text;color:transparent;'
    : 'color:' + v('dark', '--blasto-accent') + ';';
  const tileBg = theme === 'light' ? v('light', '--blasto-surface') : v('dark', '--blasto-card-gradient');
  const tileLine = theme === 'light' ? v('light', '--blasto-line') : v('dark', '--blasto-line-strong');
  const tileShadow = theme === 'light' ? '0 28px 60px rgba(76,58,158,.14), 0 4px 12px rgba(76,58,158,.06)' : '0 30px 70px rgba(0,0,0,.55)';
  const css = baseCss(theme) + `
    .lockup{position:absolute;left:84px;top:70px;height:50px}
    h1{position:absolute;left:82px;top:214px;font-family:'Outfit',sans-serif;font-weight:700;font-size:92px;line-height:1.04;letter-spacing:-0.03em;color:${v(theme, '--blasto-ink')}}
    h1 span{display:block}
    h1 .l2{display:inline-block;padding-right:.06em;${accent2}}
    .foot{position:absolute;left:84px;bottom:62px;font-size:27px;font-weight:500;color:${v(theme, '--blasto-muted')};letter-spacing:-0.005em}
    .foot b{font-weight:600;color:${v(theme, '--blasto-ink')}}
    .foot i{font-style:normal;margin:0 12px;color:${v(theme, '--blasto-accent')}}
    .tile{position:absolute;left:754px;top:140px;width:350px;height:350px;border-radius:84px;background:${tileBg};
          border:1.5px solid ${tileLine};box-shadow:${tileShadow};display:flex;align-items:center;justify-content:center}
    .tile::before{content:"";position:absolute;inset:-1.5px;border-radius:84px;padding:1.5px;background:${theme === 'light' ? v('light', '--blasto-gradient-brand') : 'linear-gradient(135deg, rgba(255,120,90,.55), rgba(192,132,252,.35) 55%, rgba(96,165,250,.45))'};
          -webkit-mask:linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);-webkit-mask-composite:xor;mask-composite:exclude;opacity:${theme === 'light' ? .55 : .8}}
    .tile img{width:214px;height:auto;display:block}
  `;
  const body = '<div class="dots"></div>' + marks(theme, 1200, 630, [[640, 96], [1136, 96], [640, 536], [1136, 536]]) +
    '<div class="stage"><img class="lockup" src="' + lockup + '">' +
    '<h1><span>Build with AI.</span><span class="l2">Run fast.</span></h1>' +
    '<div class="foot"><b>blasto.dev</b><i>/</i>Try it in your browser</div>' +
    '<div class="tile"><img src="' + mark + '"></div></div>';
  return page(1200, 630, css, body);
}

// ---------- social previews (1280x640) ----------
function socialHtml(r) {
  const theme = 'dark';
  const lockup = svgUri('logos/blasto-lockup-dark.svg');
  const icon = svgUri('repo-icons/' + r.icon + '.svg');
  const accent = v('dark', '--blasto-accent');
  const nameSize = r.name.length > 20 ? 66 : r.name.length > 14 ? 74 : 84;
  const css = baseCss(theme) + `
    .lockup{position:absolute;left:80px;top:62px;height:42px}
    .pill{position:absolute;left:326px;top:64px;height:38px;display:flex;align-items:center;padding:0 16px;border-radius:999px;
          border:1.5px solid ${v('dark', '--blasto-line-strong')};background:${v('dark', '--blasto-accent-soft')};
          font-family:'Geist Mono',monospace;font-weight:600;font-size:15px;letter-spacing:.12em;color:${accent};text-transform:uppercase}
    .org{position:absolute;left:80px;top:222px;font-family:'Geist Mono',monospace;font-weight:500;font-size:34px;color:${v('dark', '--blasto-muted')};letter-spacing:-0.01em}
    .name{position:absolute;left:78px;top:270px;font-family:'Outfit',sans-serif;font-weight:700;font-size:${nameSize}px;line-height:1.05;letter-spacing:-0.03em;color:${v('dark', '--blasto-ink')};white-space:nowrap}
    .sub{position:absolute;left:80px;top:388px;font-size:28px;font-weight:450;color:${v('dark', '--blasto-muted')};white-space:nowrap;letter-spacing:-0.005em}
    .foot{position:absolute;left:80px;bottom:62px;font-size:24px;font-weight:500;color:${v('dark', '--blasto-muted')}}
    .foot b{font-weight:600;color:${v('dark', '--blasto-ink')}}
    .foot i{font-style:normal;margin:0 12px;color:${accent}}
    .icon{position:absolute;left:846px;top:146px;width:348px;height:348px;border-radius:77px;box-shadow:0 30px 70px rgba(0,0,0,.55), 0 0 0 1.5px rgba(255,255,255,.04)}
    .icon img{width:100%;height:100%;display:block}
    .glow{position:absolute;left:820px;top:120px;width:400px;height:400px;border-radius:50%;background:radial-gradient(circle, rgba(255,120,90,.16), rgba(192,132,252,.10) 50%, transparent 72%);filter:blur(6px)}
  `;
  const body = '<div class="dots"></div>' + marks(theme, 1280, 640, [[706, 84], [1216, 84], [706, 560], [1216, 560]]) +
    '<div class="stage"><img class="lockup" src="' + lockup + '"><div class="pill">' + r.pill + '</div>' +
    '<div class="org">blastoinc /</div><div class="name">' + r.name + '</div><div class="sub">' + r.sub + '</div>' +
    '<div class="foot"><b>blasto.dev</b><i>/</i>Blasto Inc</div>' +
    '<div class="glow"></div><div class="icon"><img src="' + icon + '"></div></div>';
  return page(1280, 640, css, body);
}

// ---------- contact sheet (2400x2860) ----------
function sheetHtml(pngs) {
  const theme = 'light';
  const lockup = svgUri('logos/blasto-lockup-light.svg');
  const css = baseCss(theme) + `
    .dots{opacity:.6}
    header{position:absolute;left:0;right:0;top:54px;text-align:center}
    header img{height:64px;display:block;margin:0 auto 18px}
    header h2{font-family:'Outfit',sans-serif;font-weight:700;font-size:52px;letter-spacing:-0.025em;color:${v('light', '--blasto-ink')}}
    header p{margin-top:12px;font-family:'Geist Mono',monospace;font-size:22px;color:${v('light', '--blasto-muted')}}
    .grid{position:absolute;left:60px;top:250px;display:grid;grid-template-columns:repeat(3, 740px);column-gap:30px;row-gap:26px}
    .cell img{width:740px;height:370px;display:block;border-radius:18px;border:1px solid ${v('light', '--blasto-line')};box-shadow:0 10px 30px rgba(76,58,158,.10)}
    .cell div{margin-top:12px;font-family:'Geist Mono',monospace;font-size:22px;color:${v('light', '--blasto-muted')};text-align:center}
  `;
  const cells = REPOS.map(r => '<div class="cell"><img src="' + pngs[r.file] + '"><div>blastoinc/' + r.name + '</div></div>').join('');
  const body = '<div class="dots"></div><div class="stage"><header><img src="' + lockup + '"><h2>Blasto Inc — 18 GitHub Social Preview Banners</h2>' +
    '<p>1280×640 PNG (GitHub 2:1 social preview ratio) · 03 Dark (Dusk Atelier) editorial system</p></header><div class="grid">' + cells + '</div></div>';
  return page(2400, 2860, css, body);
}

// ---------- render (one headless Chromium, one page at a time, sequential) ----------
function loadPlaywright() {
  const candidates = ['playwright', 'playwright-core', '/tmp/blasto-browser/node_modules/playwright'];
  if (process.env.PLAYWRIGHT_MODULE) candidates.unshift(process.env.PLAYWRIGHT_MODULE);
  for (const c of candidates) { try { return require(c); } catch {} }
  throw new Error('Playwright not found; install playwright or set PLAYWRIGHT_MODULE');
}

async function main() {
  const { chromium } = loadPlaywright();
  const launch = { headless: true, args: ['--force-color-profile=srgb'] };
  if (CHROME) launch.executablePath = CHROME;
  const browser = await chromium.launch(launch);
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'blasto-og-'));
  let page = null;
  async function shoot(html, w, h, out) {
    const f = path.join(tmp, 'page.html'); fs.writeFileSync(f, html);
    page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    try {
      await page.goto('file://' + f, { waitUntil: 'load' });
      await page.evaluate(() => document.fonts.ready.then(() => 1));
      await page.screenshot({ path: out, type: 'png', clip: { x: 0, y: 0, width: w, height: h } });
    } finally {
      await page.close(); page = null;
    }
    console.log('wrote', path.relative(ROOT, out));
  }
  try {
    await shoot(ogHtml('light'), 1200, 630, path.join(ROOT, 'logos/og-image-light.png'));
    await shoot(ogHtml('dark'), 1200, 630, path.join(ROOT, 'logos/og-image-dark.png'));
    const pngs = {};
    for (const r of REPOS) {
      const out = path.join(ROOT, 'social-previews/' + r.file + '-social.png');
      await shoot(socialHtml(r), 1280, 640, out);
      pngs[r.file] = 'data:image/png;base64,' + fs.readFileSync(out).toString('base64');
    }
    await shoot(sheetHtml(pngs), 2400, 2860, path.join(ROOT, 'social-previews/repo-banners-sheet.png'));
  } finally {
    await browser.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}
main().catch((e) => { console.error(e); process.exit(1); });
