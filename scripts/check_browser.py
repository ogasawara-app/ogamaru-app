"""Run browser checks with an isolated local server; always close it afterwards."""
import functools
import os
from pathlib import Path
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent.parent


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    handler = functools.partial(QuietHandler, directory=str(ROOT))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        env = dict(os.environ, OGACALE_TEST_URL=f'http://127.0.0.1:{server.server_port}')
        try:
            return subprocess.run(['node', 'test_calendar_layout.cjs'], cwd=ROOT,
                                  env=env, timeout=300).returncode
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    raise SystemExit(main())
