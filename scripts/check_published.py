"""Read-only comparison with GitHub Pages. Never access ferry operators."""
import argparse
from datetime import datetime
import re
import sys
from pathlib import Path
from time import time_ns
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
URL = 'https://ogasawara-app.github.io/ogamaru-app/'
STATIC = ('sw.js', 'ogamaru_updater.py', 'adaptive_watch.py', 'schedule_timing.py',
          'schedule_health.py', 'hahajima_rules.py')


def release(html):
    match = re.search(r'name="ogacale-release"\s+content="(\d+)"', html)
    if not match:
        raise ValueError('ogacale-release not found')
    return match.group(1)


def read_public(name):
    request = Request(URL + name + '?release-check=' + str(time_ns()),
                      headers={'Cache-Control': 'no-cache'})
    with urlopen(request, timeout=30) as response:
        return response.read()


def verify_files(html):
    if html != (ROOT / 'index.html').read_bytes() or b'name="robots" content="noindex' not in html:
        return 'index.html or noindex'
    for name in STATIC:
        if read_public(name) != (ROOT / name).read_bytes():
            return name
    return None


def main(full=False):
    expected = release((ROOT / 'index.html').read_text())
    worker = (ROOT / 'sw.js').read_text()
    cache = re.search(r"CACHE_NAME\s*=\s*['\"]ogamaru-app-v(\d+)['\"]", worker)
    if not cache or cache.group(1) != expected:
        raise ValueError('Local index.html and sw.js release numbers differ')
    html = read_public('')
    actual = release(html.decode('utf-8'))
    print(f'Local release: {expected}; public release: {actual}')
    if actual != expected:
        print('Not matched. Check the checkout and GitHub Pages deployment status.')
        return 1
    if full:
        mismatch = verify_files(html)
        if mismatch:
            print(f'Public mismatch: {mismatch}')
            return 1
        # A successful automatic update can make the public data newer than the checkout.
        sys.path.insert(0, str(ROOT))
        from schedule_health import fetch_public, inspect_snapshot, JST
        snapshot = fetch_public()
        errors, warnings = inspect_snapshot(snapshot, datetime.now(JST))
        for message in [*warnings.values(), *errors.values()]:
            print(message)
        if errors:
            return 1
        print('Published files match. Schedule checked:', snapshot['updated_iso'])
    print('Public release matches. Device installation and cached clients are not verified.')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full', action='store_true', help='Also verify deployed files and schedule health')
    try:
        sys.exit(main(parser.parse_args().full))
    except (OSError, ValueError) as error:
        print(f'Unable to verify publication: {error}', file=sys.stderr)
        sys.exit(2)
