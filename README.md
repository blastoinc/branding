# Blasto Inc Branding

Single source of truth for **Blasto Inc** brand assets: logos, favicons, Open Graph cards, repository icons, GitHub social preview banners, design tokens, shared UI primitives, and slide deck theme specifications.

---

## Visual Overview

### Core Logo Suite
![Blasto Inc Logo Sheet](logos/logo-sheet.png)

### 18 Repository Icons
![Blasto Inc Repository Icons](repo-icons/repo-icons-sheet.png)

### 18 GitHub Social Preview Banners (1280×640)
![Blasto Inc GitHub Social Previews](social-previews/repo-banners-sheet.png)

---

## Repository Structure

| Directory / File | Contents |
|---|---|
| [`contracts/app-switcher-v1.json`](contracts/app-switcher-v1.json) | Cross-App Switcher v1 app catalog, EN/ES descriptions, layout, signed-out fallback, handoff rules, EN/ES copy and response schema |
| `BRAND_GUIDELINES.md` | Official color palette, typography, logo clearspace/don'ts, platform badge rules, and EN/ES `usted` voice standards |
| `tokens/` | `brand-tokens.json` and `brand-tokens.css` 2.0.0: 06 Light (Iridescent Horizon) and 03 Dark (Dusk Atelier) tokens, module accents, status colors and the `theme_preference` contract |
| `ui/` | Shared primitives 2.6.0 for every module: `blasto-ui.css`, `blasto-ui.js`, `theme-head-snippet.html` and `version.json` |
| `logos/` | Speed-B square marks (light, dark, solid, transparent), horizontal lockups (`Blasto` & `Blasto Inc`), `favicon.svg`, `favicon.ico`, `apple-touch-icon.png`, PWA icons, and `og-image-{light,dark}.png` (06 Light and 03 Dark Dusk Atelier) |
| `repo-icons/` | Individual `<repo>.svg` + `<repo>-512.png` icons for all 18 `blastoinc` repos + `repo-icons-sheet.png` |
| `social-previews/` | Individual `<repo>-social.png` (1280×640) GitHub social preview banners for all 18 repos + `repo-banners-sheet.png`, on the 03 Dark (Dusk Atelier) palette |
| `test/` | Unit tests for `ui/blasto-ui.js` and the switcher contract: `node --test test/blasto-ui.test.mjs` |
| `templates/` | `slide-palette-spec.md` and `deck-theme-tokens.json` for presentations and brochures |
| `spec/` | `branding.blastospec`, the BlastoSpec for this repository (JSON content) |

Blasto Node lets teams add their own computers as workers. Every Blasto product is free, including Blasto Node. Say so when cost comes up, and never add plans, trials, license keys or invitations to copy or designs. Model providers, Cloudflare or a database host may still charge for their own services.

---

## Covered Repositories (18)

| Family | Repositories |
|---|---|
| **Platform & Core** | `blasto`, `core`, `node-desktop` |
| **Blasto Bots** | `bots`, `bots-mobile`, `bots-desktop` |
| **Blasto Vibe** | `vibe`, `vibe-mobile`, `vibe-desktop` |
| **Blasto Pulse** | `pulse`, `pulse-mobile`, `pulse-desktop` |
| **Command Center** | `command-center`, `command-center-desktop`, `command-center-mobile` |
| **Ops, Web & Brand** | `admin`, `website`, `branding` |

---

## Quick Usage

### Web (`blastoinc/website`)
- Drop `logos/favicon.svg`, `logos/favicon.ico`, `logos/favicon-32x32.png`, `logos/apple-touch-icon.png`, `logos/icon-192.png`, and `logos/icon-512.png` into `public/`.
- Import `tokens/brand-tokens.css` for light and dark theme variables.

### Module UIs (`ui/`)
Copy `ui/` into the module, pin it to `ui/version.json`, and do not edit the copy. `blasto-ui.css` already includes the tokens, so do not load `brand-tokens.css` as well.

```html
<html lang="en" data-module="core">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <!-- Paste ui/theme-head-snippet.html here, before any stylesheet -->
  <link rel="stylesheet" href="/blasto-ui.css">
  <script src="/blasto-ui.js" defer></script>
</head>
<body>
  <header class="blasto-topbar">
    <button type="button" class="icon-btn blasto-topbar-menu" aria-label="Menu" aria-controls="nav">☰</button>
    <div class="blasto-app-switcher">
      <button type="button" class="blasto-app-switcher-btn" data-blasto-app-switcher></button>
    </div>
    <a class="blasto-topbar-brand" href="/"><img src="/repo-icons/core.svg" alt=""><span class="blasto-topbar-name">Blasto Core</span></a>
    <span class="blasto-topbar-title">System</span>
    <span class="blasto-topbar-spacer"></span>
    <div class="blasto-topbar-actions"><button type="button" class="btn btn-secondary">Help</button></div>
    <div class="blasto-topbar-account"><button type="button" class="btn btn-ghost">Sign out</button></div>
  </header>
  <nav id="nav" class="blasto-nav-sheet" aria-label="Menu" hidden>
    <button class="icon-btn" data-blasto-nav-close aria-label="Close">✕</button>
    <div data-blasto-app-list></div>
    <a class="nav-item" href="/system" aria-current="page">System</a>
    <div data-blasto-theme-control></div>
  </nav>
</body>
```

```js
BlastoUI.initNavSheet();
const switcher = BlastoUI.initAppSwitcher();              // signed out: the default list
switcher.update({ apps: payload.switcher.entitled_apps }); // signed in: the server's list
BlastoUI.initTheme({ profilePreference: user.theme_preference, onChange: saveThemeToProfile });

form.addEventListener('input', () => BlastoUI.setFormDirty(form, 'dirty'));
form.addEventListener('submit', (event) => {
  event.preventDefault();
  BlastoUI.setFormDirty(form, 'saving');
  BlastoUI.runAction(saveButton, () => api('updates/policy', body, 'PUT'), {
    pendingLabel: 'Saving…', successLabel: 'Saved', errorBox: policyError,
    onSuccess: () => BlastoUI.setFormDirty(form, 'saved'),
    onError: () => BlastoUI.setFormDirty(form, 'error')
  });
});

const strip = BlastoUI.statusStrip.create(card, { kind: 'neutral', label: 'Idle' });
BlastoUI.statusStrip.update(strip, { kind: 'info', label: 'Rolling out', progress: 25, timestamp: new Date() });
BlastoUI.toast('Rollout started', { kind: 'success' });
if (await BlastoUI.confirmDialog('Remove this computer?', { danger: true, confirmLabel: 'Remove' })) removeComputer();
const name = await BlastoUI.promptDialog('Name', { value: computer.name }); // null when cancelled
reply.innerHTML = BlastoUI.renderMarkdown(textSoFar); // call again as more text streams in
BlastoUI.checkOverflow(); // development only
```

- `runAction` expects the task to reject on failure, so make API helpers throw on non-2xx responses. An error's `status` and `requestId` appear under *Details*.
- `initAppSwitcher` finds the current app from `<html data-module>`, then the hostname, or takes `currentApp`. Icons load from `/repo-icons/<id>.svg`; pass `iconBase` if the app serves them elsewhere. Pass `lang` if it differs from `<html lang>`.
- An empty or missing `apps` list shows `BlastoUI.getDefaultApps()`. Pages on `dev.blasto.dev` link only to development and pages on `blasto.dev` only to production. On any other host the default apps have an empty `web_url` and stay hidden, so pass `apps` with the addresses from your own settings. A list with fewer than two apps to show hides the switcher, as the contract requires. Unknown ids, such as `admin` from an older server, are ignored.
- `confirmDialog` and `promptDialog` replace the browser's plain `confirm()` and `prompt()`. They return promises, so `await` them. Escape and Cancel count as no. Use `danger: true` for anything that deletes or cannot be undone.
- Sign-in pages use `<main class="blasto-signin"><section class="blasto-signin-card">` with a heading, an optional sentence, a full-width button and optional `.blasto-signin-links`. The top bar names the app and holds language and theme, so do not repeat them in the card.
- `renderMarkdown` returns an HTML string in a `.blasto-md` wrapper that is safe for `innerHTML`. It supports headings, bold, italic, strikethrough, inline and fenced code, pipe tables, lists, quotes, rules and links. A typed `https://` or `http://` address becomes a link too. Raw HTML shows as text, images become links, and a link that is not `https:`, `http:`, `mailto:` or a `/` path keeps only its label. An app that shows single line breaks sets `white-space: pre-line` on `.blasto-md :is(p, li)`. Do not decode or edit the result before inserting it.
- In React, render the button, `<div ref={list} />` and nothing inside them, call `initAppSwitcher({ trigger, navList, apps })` in an effect and return `() => switcher.destroy()`. For custom rows, use `BlastoUI.sortSwitcherApps(apps, { lang })`, which fills in `description`.
- Same-tab links in `.blasto-nav-sheet` open through `location.assign`, because iPhone Safari drops a navigation whose link is hidden during the tap. A router keeps control by calling `preventDefault()` on the click. New-tab clicks, downloads and `#` links keep the browser's behavior.
- The kit does not reset the page margin. Set `body { margin: 0 }` so the top bar reaches the edges.
- Do not put `overflow: hidden` or `overflow: auto` on an ancestor of `.blasto-topbar`, because it breaks sticky positioning.
- Remove a module's own `--bg`, `--card`, `--accent` and similar declarations, or they override the aliases.
- `blasto-ui.css` names the brand fonts but does not load them. Copy `fonts/` from this repository, serve the `.woff2` files in a `fonts/` folder next to the stylesheet, and put the rules of `fonts/blasto-fonts.css` in front of `blasto-ui.css`. Keep the license files with the fonts. Do not load them from another site. If the page policy starts with `default-src 'none'`, add `font-src 'self'`. Browsers can keep a font for good, because `v` in its address is the content hash. Run `node --test test/fonts.test.mjs` after replacing a font.

### GitHub Social Previews
- In each repository's **Settings → General → Social preview**, upload the matching `social-previews/<repo>-social.png` (exact 1280×640 2:1 ratio).
- Set the `blastoinc` GitHub organization avatar using `logos/blasto-mark-solid-512.png`.
