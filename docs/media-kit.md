# Media kit

All files are in `frontend/vendors/images/` and are served from `/static/vendors/images/`.

| File | Size | Use |
| --- | --- | --- |
| `logo.svg` | vector | Site mark, SVG favicon |
| `logo.png` | 512x512, transparent corners | App icon, directories |
| `logo-wordmark.png` | 720x200, transparent | Mark with the name, light backgrounds |
| `favicon-32.png` | 32x32 | PNG favicon fallback |
| `apple-touch-icon.png` | 180x180 | iOS home screen |
| `og.png` | 1200x630 | Open Graph and X large card for every page without its own image |
| `social-x-header.png` | 1500x500 | X profile header |
| `social-square.png` | 1080x1080 | Square social posts and profile cards |

The mark is a page with one highlighted line and a green check: a stale fact found and fixed.
Colours and the typeface are in `DESIGN.md`. The raster files were rendered from the SVG mark
and the site's own font in headless Chromium, so they match the live site exactly. Re-render
them when the mark, palette or headline changes.
