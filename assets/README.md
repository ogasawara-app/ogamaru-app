# Offline presentation assets

These files replace the external resources used by v74, without changing the app's
markup, custom styles, memo storage format, or schedule interpretation.

- `vendor/tailwind-3.4.17.js`: exact response from https://cdn.tailwindcss.com/3.4.17
- `vendor/lucide-0.460.0.min.js`: exact response from https://unpkg.com/lucide@0.460.0/dist/umd/lucide.min.js
- `fonts/fonts-v1.css`: Google Fonts CSS for Inter and Noto Sans JP, weights
  400/500/600/700/800, with only font URLs replaced by relative paths. Requested
  with the Chrome 131 Linux user agent. All 131 unique WOFF2 subsets are included
  so arbitrary Japanese memo text does not require another font download.
- `fonts/sources.json`: original URLs, keyed by local filename (first 20 SHA-256
  hex characters of the source URL). Font binaries are unmodified.
- Upstream MIT/ISC/OFL license notices are included alongside the assets.

Files are immutable: use new filenames when updating their contents. After adding
or changing presentation assets, run `python scripts/list_offline_assets.py`, bump
both app release numbers, and run the frontend and browser tests. The worker
pre-caches all required files as one atomic operation and reads versioned assets
from cache first. A failed installation keeps the previous worker active.

Initial installation requires about 7 MB of presentation resources before the
app is fully available offline. Subsequent launches reuse them. Browser storage
clearing/eviction still removes offline availability; an initial completely
offline visit cannot install the app. Analytics and external links still require
connectivity and are not part of the offline shell.
