"""Compare the public app release with this checkout (read-only)."""
import re
import sys
from pathlib import Path
from time import time_ns
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
URL = 'https://ogasawara-app.github.io/ogamaru-app/'


def release(html):
    match = re.search(r'name="ogacale-release"\s+content="(\d+)"', html)
    if not match:
        raise ValueError('ogacale-release not found')
    return match.group(1)


def main():
    expected = release((ROOT / 'index.html').read_text())
    worker = (ROOT / 'sw.js').read_text()
    cache = re.search(r"CACHE_NAME\s*=\s*['\"]ogamaru-app-v(\d+)['\"]", worker)
    if not cache or cache.group(1) != expected:
        raise ValueError('Local index.html and sw.js release numbers differ')
    request = Request(URL + '?release-check=' + str(time_ns()),
                      headers={'Cache-Control': 'no-cache'})
    with urlopen(request, timeout=30) as response:
        actual = release(response.read().decode('utf-8'))
    print(f'Local release: {expected}; public release: {actual}')
    if actual != expected:
        print('Not matched. Check the checkout and GitHub Pages deployment status.')
        return 1
    print('Public release matches. Device installation and cached clients are not verified.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(f'Unable to verify publication: {error}', file=sys.stderr)
        sys.exit(2)
