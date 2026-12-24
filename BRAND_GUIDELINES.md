# Blasto Inc Brand Guidelines

This document is the single source of truth for the Blasto Inc visual identity, voice, and asset usage across web, desktop, mobile, documentation, decks, and repositories.

---

## 1. Brand Palette

### Light Theme (Primary Editorial Surface)
| Token | Hex | Role |
|---|---|---|
| Warm Cream (`--blasto-bg`) | `#f7f6f2` | Primary page & slide background |
| Warm Surface (`--blasto-surface`) | `#fffefa` | Elevated cards, tiles, inputs |
| Charcoal Ink (`--blasto-ink`) | `#1f1e1d` | Primary headlines & body copy |
| Warm Muted (`--blasto-muted`) | `#5b5c53` | Secondary copy, captions, metadata |
| Hairline (`--blasto-line`) | `#d9d9cf` | Dividers & card borders |
| Terracotta (`--blasto-accent`) | `#ad4828` | Links, editorial accents, gradient anchor |
| Vibrant Ember (`--blasto-accent-vibrant`) | `#f44d18` | Primary brand mark, key CTAs, highlights |

### Dark Theme (Developer / Control Plane Surface)
| Token | Hex | Role |
|---|---|---|
| Charcoal (`--blasto-bg`) | `#1f1e1d` | Primary dark background |
| Elevated Charcoal (`--blasto-surface`) | `#282725` | Cards, tiles, panels |
| Warm Cream Ink (`--blasto-ink`) | `#f7f6f2` | Primary text on dark |
| Muted Warm Gray (`--blasto-muted`) | `#a9a79d` | Secondary text & metadata |
| Dark Hairline (`--blasto-line`) | `#3a3936` | Subtle borders & tile rims |
| Warm Peach (`--blasto-accent`) | `#f29a75` | Primary accent & dark-mode mark |
| Vibrant Ember (`--blasto-accent-vibrant`) | `#f44d18` | High-energy accent & gradient anchor |

See `tokens/brand-tokens.json` and `tokens/brand-tokens.css` for machine-readable tokens.

---

## 2. Typography
- **Wordmark & Display Headlines:** **Space Grotesk Bold** (`700`), with tight optical tracking (`-0.04em` to `-0.055em`). All lockup SVGs ship with outlined vector paths so they render identically without requiring web fonts.
- **UI & Body Copy:** **Inter** (`400` to `600`).
- **Eyebrows, Tags & Code:** System monospace, uppercase for section eyebrows (`0.08em` tracking).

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
- Do **not** recolor the mark outside the approved Blasto Inc palette.
- Do **not** add drop shadows, outer glows, or busy photography directly behind the transparent lockup.

---

## 4. Repository Icon & Social Banner System
- All 18 `blastoinc` repositories share a unified `512×512` rounded-square tile (`rx=112`), subtle top-left Blasto Speed-B signature, and clean geometric product-family motifs.
- **Platform differentiation:**
  - Web / API / Platform repos use the clean base glyph with no corner badge.
  - Desktop repos (`*-desktop`) carry a minimalist **monitor** badge in the bottom-right corner.
  - Mobile repos (`*-mobile`) carry a minimalist **smartphone** badge in the bottom-right corner.
- **Cross-App Switcher** uses the same 20 px base icons without platform badges and untranslated app names on every platform. Show only entitled apps in the order defined by [`contracts/app-switcher-v1.json`](contracts/app-switcher-v1.json). With one or fewer apps, show only the static current app icon and name.
- **GitHub Social Previews (`social-previews/`):** Standardized `1280×640` (2:1) dark editorial cards featuring the repo icon, `blastoinc/<repo>` title, concise subtitle, and subtle dot-grid texture.

---

## 5. Voice, Localization & Naming Hygiene
- **Tone:** Crisp, direct, engineering-forward, and exception-first. Avoid hype or filler.
- **Spanish Localization (`es`):** Always use formal **`usted`** register across all Spanish-language marketing, UI, decks, brochures, and web copy (`/es/` paths).
- **Naming Hygiene:** Use only official **Blasto Inc** and product-family names (`Blasto`, `Core`, `Node`, `Bots`, `Vibe`, `Pulse`, `Command Center`, `Admin`). Never include personal developer handles, legacy internal codenames, or pre-brand identifiers in any asset, file name, metadata, or copy.
