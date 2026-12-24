# Blasto Inc Branding

Single source of truth for **Blasto Inc** brand assets: logos, favicons, Open Graph cards, repository icons, GitHub social preview banners, design tokens, and slide deck theme specifications.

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
| `BRAND_GUIDELINES.md` | Official color palette, typography, logo clearspace/don'ts, platform badge rules, and EN/ES `usted` voice standards |
| `tokens/` | `brand-tokens.json` and `brand-tokens.css` (light & dark theme CSS custom properties and JSON tokens) |
| `logos/` | Speed-B square marks (light, dark, solid, transparent), horizontal lockups (`Blasto` & `Blasto Inc`), `favicon.svg`, `favicon.ico`, `apple-touch-icon.png`, PWA icons, and `og-image-{light,dark}.png` |
| `repo-icons/` | Individual `<repo>.svg` + `<repo>-512.png` icons for all 18 `blastoinc` repos + `repo-icons-sheet.png` |
| `social-previews/` | Individual `<repo>-social.png` (1280×640) GitHub social preview banners for all 18 repos + `repo-banners-sheet.png` |
| `templates/` | `slide-palette-spec.md` and `deck-theme-tokens.json` for presentations and brochures |
| `spec/` | BlastoSpec files for this repository: `branding.blastospec` (catalog), one service spec per module (`logos`, `repo-icons`, `social-previews`, `tokens`, `templates`, `voice`, `enforcement`) and operation specs for lockup theme, icon badges, minimum size, clearspace and Spanish `usted` |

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

### GitHub Social Previews
- In each repository's **Settings → General → Social preview**, upload the matching `social-previews/<repo>-social.png` (exact 1280×640 2:1 ratio).
- Set the `blastoinc` GitHub organization avatar using `logos/blasto-mark-solid-512.png`.
