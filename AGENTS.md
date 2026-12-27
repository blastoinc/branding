# Blasto Inc Branding: agent guide

This repository holds brand assets and the shared UI kit in `ui/`. It has no application code.

- Read [spec/branding.blastospec](spec/branding.blastospec) for the repository contents and rules, and [BRAND_GUIDELINES.md](BRAND_GUIDELINES.md) for the full guidelines.
- When a brand rule, token or folder changes, update the spec, the guidelines and [README.md](README.md) together.
- After changing `fonts/`, run `node --test test/fonts.test.mjs`. The copies in the modules and the website must match.
- After changing `ui/` or `contracts/`, bump `ui/version.json` and run `node --test test/blasto-ui.test.mjs`.
