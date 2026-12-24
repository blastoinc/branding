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
| [`contracts/app-switcher-v1.json`](contracts/app-switcher-v1.json) | Cross-App Switcher v1 app catalog, layout, handoff rules, EN/ES copy and entitlements response schema |
| `BRAND_GUIDELINES.md` | Official color palette, typography, logo clearspace/don'ts, platform badge rules, and EN/ES `usted` voice standards |
| `tokens/` | `brand-tokens.json` and `brand-tokens.css` 2.0.0: 06 Light (Iridescent Horizon) and 03 Dark (Dusk Atelier) tokens, module accents, status colors and the `theme_preference` contract |
| `ui/` | Shared primitives 2.0.0 for every module: `blasto-ui.css`, `blasto-ui.js`, `theme-head-snippet.html` and `version.json` |
| `logos/` | Speed-B square marks (light, dark, solid, transparent), horizontal lockups (`Blasto` & `Blasto Inc`), `favicon.svg`, `favicon.ico`, `apple-touch-icon.png`, PWA icons, and `og-image-{light,dark}.png` |
| `repo-icons/` | Individual `<repo>.svg` + `<repo>-512.png` icons for all 18 `blastoinc` repos + `repo-icons-sheet.png` |
| `social-previews/` | Individual `<repo>-social.png` (1280×640) GitHub social preview banners for all 18 repos + `repo-banners-sheet.png` |
| `scripts/generate-og-social.cjs` | Regenerates `logos/og-image-{light,dark}.png`, the 18 `social-previews/<repo>-social.png` banners and `repo-banners-sheet.png` from the tokens (Playwright + headless Chrome, rendered one at a time) |
| `templates/` | `slide-palette-spec.md` and `deck-theme-tokens.json` for presentations and brochures |
| `spec/` | `branding.blastospec`, the BlastoSpec for this repository (JSON content) |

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
    <span class="module-pill">Core</span>
    <span class="topbar-title">System</span>
    <button class="icon-btn" aria-label="Menu" aria-controls="nav">☰</button>
  </header>
  <nav id="nav" class="blasto-nav-sheet" aria-label="Menu" hidden>
    <button class="icon-btn" data-blasto-nav-close aria-label="Close">✕</button>
    <a class="nav-item" href="/system" aria-current="page">System</a>
    <div data-blasto-theme-control></div>
  </nav>
</body>
```

```js
BlastoUI.initNavSheet();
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
BlastoUI.checkOverflow(); // development only
```

- `runAction` expects the task to reject on failure, so make API helpers throw on non-2xx responses. An error's `status` and `requestId` appear under *Details*.
- Do not put `overflow: hidden` or `overflow: auto` on an ancestor of `.blasto-topbar`, because it breaks sticky positioning.
- Remove a module's own `--bg`, `--card`, `--accent` and similar declarations, or they override the aliases.
- The font families are named, not bundled. Self-host Outfit, Geist and Geist Mono, or the system fallbacks apply.

### GitHub Social Previews
- In each repository's **Settings → General → Social preview**, upload the matching `social-previews/<repo>-social.png` (exact 1280×640 2:1 ratio).
- Set the `blastoinc` GitHub organization avatar using `logos/blasto-mark-solid-512.png`.
