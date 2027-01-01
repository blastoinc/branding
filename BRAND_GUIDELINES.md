# Blasto Inc Brand Guidelines

This document is the single source of truth for the Blasto Inc visual identity, voice, and asset usage across web, desktop, mobile, documentation, decks, and repositories.

---

## 1. Brand Palette

### Product UI: 06 Light (Iridescent Horizon) and 03 Dark (Dusk Atelier)
This is the canonical Blasto Inc brand palette. It applies to Core, Vibe, Bots, Pulse, Admin, Command Center, the desktop and mobile apps, `blasto.dev`, the Open Graph images (`logos/og-image-light.png` and `logos/og-image-dark.png`), and the GitHub social preview banners (`social-previews/`). Light assets use 06 Light and dark assets use 03 Dark (Dusk Atelier).

| Role | Token | 06 Light | 03 Dark | Use |
|---|---|---|---|---|
| Canvas | `--blasto-bg` | `#F8F7FC` | `#141318` | Page background |
| Sunken | `--blasto-bg-sunken` | `#F0EEF9` | `#1B1A22` | Wells, code blocks, table headers |
| Surface | `--blasto-surface` | `#FFFFFF` | `#1E1D24` | Cards, sheets |
| Raised | `--blasto-surface-raised` | `#FFFFFF` | `#262530` | Dialogs, popovers, toasts |
| Ink | `--blasto-ink` | `#161529` | `#F6F5FA` | Primary text |
| Muted | `--blasto-muted` | `#5B587A` | `#A4A1B5` | Secondary text, metadata |
| Hairline | `--blasto-line` | `#E3E0F2` | `#2E2C3A` | Dividers |
| Strong line | `--blasto-line-strong` | `#CDC8E8` | `#3F3C50` | Input borders |
| Accent | `--blasto-accent` | `#7C3AED` | `#FF785A` | Links, focus ring, solid primary fallback |
| Primary fill | `--blasto-primary-fill` | `linear-gradient(135deg, #D33007 0%, #7D49F5 55%, #0676A8 100%)` | `linear-gradient(135deg, #FF785A, #FF946E)` | Primary buttons, labeled in `--blasto-on-accent` |

`--blasto-gradient-brand` is decorative only. White text on it fails WCAG AA in light mode, so use `--blasto-primary-fill` for buttons.

**Module accents** (set `data-module` on `<html>`). They identify the module in the top-bar pill, active navigation and icon badges. They never encode status or replace the primary button fill.

| Module | `data-module` | 06 Light | 03 Dark |
|---|---|---|---|
| Core | `core` | `#F97352` | `#FF785A` |
| Vibe | `vibe` | `#38BDF8` | `#60A5FA` |
| Bots | `bots` | `#14B8A6` | `#34D399` |
| Pulse | `pulse` | `#F59E0B` | `#FBBF24` |
| Admin | `admin` | `#8B5CF6` | `#C084FC` |
| Command Center | `command-center` | `#EC4899` | `#F472B6` |

**Status colors** use `--blasto-<status>`, `-bg`, `-border` and `-text`. Always pair them with a text label.

| Status | Examples | 06 Light text | 03 Dark text |
|---|---|---|---|
| `success` | Completed, Healthy, Saved | `#0B7D72` | `#34D399` |
| `warning` | Paused, Unsaved changes | `#BE480A` | `#FBBF24` |
| `danger` | Failed, Revoked | `#D11B43` | `#FB7185` |
| `info` | Rolling out, Checking | `#0676A8` | `#60A5FA` |
| `queued` | Scheduled, Draft | `#7A44F5` | `#C084FC` |
| `neutral` | Idle, Disabled | `#5B587A` | `#C9C6D8` |

### Theme Preference
- `theme_preference` is `system` (default), `light` or `dark`. The employee profile in Core is the source of truth.
- Resolution order: employee choice, then operating system preference, then light.
- `<html data-theme="light">` always renders 06 and `data-theme="dark"` always renders 03. `data-theme="system"`, or no attribute, follows the operating system.
- Web apps cache the choice in the `blasto_theme_preference` cookie on `.blasto.dev` and in `localStorage` as `blasto.theme_preference`. Put `ui/theme-head-snippet.html` first in `<head>`.
- The `.theme-dark` class is no longer supported. Use `data-theme="dark"`.

See `tokens/brand-tokens.json` and `tokens/brand-tokens.css` for machine-readable tokens, `ui/` for the shared components and `fonts/` for the web fonts.

### Markdown Rendering
- Ask before deleting or discarding with `BlastoUI.confirmDialog`, and ask for a short text with `BlastoUI.promptDialog`. Do not use the browser's `confirm()`, `prompt()` or `alert()`.
- Every app signs in with the same `.blasto-signin-card` layout. Colors and heading fonts still follow the app.
- Always render Markdown from people or AI models with `BlastoUI.renderMarkdown` from `ui/blasto-ui.js`. It returns an HTML string in a `.blasto-md` wrapper that is safe for `innerHTML` and styled by `ui/blasto-ui.css` in both themes. Do not decode or edit the result before inserting it.
- **Supported:** headings, bold, italic, strikethrough, inline and fenced code, pipe tables, lists, quotes, rules and links.
- **Raw HTML:** shows as text and never becomes markup.
- **Images:** never load. An image becomes a link to its address.
- **Links:** only `https:`, `http:`, `mailto:` and same-site `/` paths. Any other link, or image address, keeps only its label. A typed `https://` or `http://` address becomes a link, without the punctuation after it.
- **Streaming:** partial text is accepted. While a reply streams in, call it again with all the text so far.

### Ember Palette (Logos, Repository Icons & Decks)
Logos, repository icons, slide decks and brochures keep the warm ember palette. Do not use it for product UI, Open Graph images or social preview banners.

#### Ember Light
| Color | Hex | Role |
|---|---|---|
| Warm Cream | `#f7f6f2` | Primary page & slide background |
| Warm Surface | `#fffefa` | Elevated cards, tiles, inputs |
| Charcoal Ink | `#1f1e1d` | Primary headlines & body copy |
| Warm Muted | `#5b5c53` | Secondary copy, captions, metadata |
| Hairline | `#d9d9cf` | Dividers & card borders |
| Terracotta | `#ad4828` | Links, editorial accents, gradient anchor |
| Vibrant Ember | `#f44d18` | Primary brand mark, key CTAs, highlights |

#### Ember Dark
| Color | Hex | Role |
|---|---|---|
| Charcoal | `#1f1e1d` | Primary dark background |
| Elevated Charcoal | `#282725` | Cards, tiles, panels |
| Warm Cream Ink | `#f7f6f2` | Primary text on dark |
| Muted Warm Gray | `#a9a79d` | Secondary text & metadata |
| Dark Hairline | `#3a3936` | Subtle borders & tile rims |
| Warm Peach | `#f29a75` | Primary accent & dark-mode mark |
| Vibrant Ember | `#f44d18` | High-energy accent & gradient anchor |

See `templates/deck-theme-tokens.json` for the machine-readable deck values.

---

## 2. Typography
- **UI Display & Page Titles:** **Outfit** (`700`, `-0.025em` tracking).
- **UI & Body Copy:** **Geist** (`400` to `700`), falling back to Inter and the system sans.
- **IDs, Versions & Code:** **Geist Mono**, falling back to JetBrains Mono. Eyebrows are 11 px uppercase Geist (`0.08em` tracking).
- **Wordmark:** **Space Grotesk Bold** (`700`), with tight optical tracking (`-0.04em` to `-0.055em`). All lockup SVGs ship with outlined vector paths so they render identically without requiring web fonts.
- **Decks & Brochures:** Space Grotesk Bold titles with Inter body, per `templates/slide-palette-spec.md`.
- Both themes share the same type, radii and spacing, so switching theme never shifts layout.

---

## 3. Logo System & Clearspace

### Approved Marks & Lockups
- **Speed-B Mark (`logos/blasto-mark-*.svg`):** The canonical Blasto Inc geometric emblem. Available in light tile, dark tile, solid gradient tile (org/app avatar), and transparent formats.
- **Horizontal Lockups (`logos/blasto-lockup-*.svg`):** Pair the Speed-B mark with **Blasto** or **Blasto Inc** in Space Grotesk Bold. Always match light lockups to light backgrounds and dark lockups to dark backgrounds.
- **Favicon & App Icons (`logos/favicon.svg`, `favicon.ico`, `apple-touch-icon.png`, `icon-192.png`, `icon-512.png`):** `favicon.svg` automatically adapts to `prefers-color-scheme: dark`.

### Clearspace & Minimum Sizes
- Maintain minimum clearspace equal to **0.5× the height of the Speed-B mark** on all four sides of any mark or lockup.
- **Minimum size:** Never render the standalone Speed-B mark below `16 px` height, or a horizontal lockup below `24 px` height.

### Logo Don'ts
- Do **not** stretch, skew, rotate, or re-draw the Speed-B geometry.
- Do **not** place the dark-ink light lockup on dark surfaces, or the cream-ink dark lockup on light surfaces.
- Do **not** recolor the mark outside the ember palette.
- Do **not** add drop shadows, outer glows, or busy photography directly behind the transparent lockup.

---

## 4. Repository Icon & Social Banner System
- All 18 `blastoinc` repositories share a unified `512×512` rounded-square tile (`rx=112`), subtle top-left Blasto Speed-B signature, and clean geometric product-family motifs.
- **Platform differentiation:**
  - Web / API / Platform repos use the clean base glyph with no corner badge.
  - Desktop repos (`*-desktop`) carry a minimalist **monitor** badge in the bottom-right corner.
  - Mobile repos (`*-mobile`) carry a minimalist **smartphone** badge in the bottom-right corner.
- **Cross-App Switcher** uses the same base icons without platform badges and untranslated app names on every platform, each with the one-line description from [`contracts/app-switcher-v1.json`](contracts/app-switcher-v1.json) in the reader's language. Every app is available, so leave one out only when it has no address or the user has no access to it. Keep the contract's order. Addresses come from the app's own settings or from Blasto Core. Ignore an unknown row, such as `admin` from an older server. With one app left, show only the static current app icon and name. Signed-out pages, and pages that cannot load the list, show the default list on `blasto.dev`. On any other host they show only the apps whose address they know.
- **Shared web header:** 56 px, frosted, with a 1 px bottom border. Desktop order is app switcher, logo and app name, optional page title, spacer, page actions, then account or Sign out. Below 768 px the menu button replaces the app switcher, and the navigation sheet lists the same apps.
- **GitHub Social Previews (`social-previews/`):** Standardized `1280×640` (2:1) dark editorial cards featuring the repo icon, `blastoinc/<repo>` title, concise subtitle, and subtle dot-grid texture. They use the 03 Dark (Dusk Atelier) canvas `#141318` with ink `#F6F5FA`, matching the refreshed Open Graph images.

---

## 5. Voice, Localization & Naming Hygiene
- **Tone:** Crisp, direct, engineering-forward, and exception-first. Avoid hype or filler.
- **Spanish Localization (`es`):** Always use formal **`usted`** register across all Spanish-language marketing, UI, decks, brochures, and web copy (`/es/` paths).
- **Naming Hygiene:** Use only official **Blasto Inc** and product-family names (`Blasto`, `Core`, `Node`, `Bots`, `Vibe`, `Pulse`, `Command Center`, `Admin`). Never include personal developer handles, legacy internal codenames, or pre-brand identifiers in any asset, file name, metadata, or copy.
- Blasto Node lets teams add their own computers as workers. Every Blasto product is free, including Blasto Node. Say so when cost comes up, and never add plans, trials, license keys or invitations to copy or designs. Model providers, Cloudflare or a database host may still charge for their own services.
