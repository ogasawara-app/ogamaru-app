"""Ensure browser-check infrastructure does not mask failure or leave a server."""
import socket
import subprocess
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from scripts import check_browser, check_published


class PublicationTests(unittest.TestCase):
    def test_same_version_does_not_hide_old_files(self):
        root = check_published.ROOT
        html = (root / 'index.html').read_bytes()
        with patch.object(check_published, 'read_public', side_effect=lambda name: (root / name).read_bytes()):
            self.assertIsNone(check_published.verify_files(html))
            self.assertTrue(check_published.verify_files(html + b'old'))
        with patch.object(check_published, 'read_public', return_value=b'old'):
            self.assertEqual(check_published.verify_files(html), 'sw.js')


class BrowserRunnerTests(unittest.TestCase):
    def run_case(self, timeout=False):
        ports = []

        def child(*args, **kwargs):
            port = urlsplit(kwargs['env']['OGACALE_TEST_URL']).port
            ports.append(port)
            with socket.create_connection(('127.0.0.1', port), timeout=2):
                pass
            if timeout:
                raise subprocess.TimeoutExpired('node', 300)
            return subprocess.CompletedProcess(args, 7)

        with patch.object(check_browser.subprocess, 'run', side_effect=child):
            if timeout:
                with self.assertRaises(subprocess.TimeoutExpired):
                    check_browser.main()
            else:
                self.assertEqual(check_browser.main(), 7)
        with self.assertRaises(OSError):
            socket.create_connection(('127.0.0.1', ports[0]), timeout=2)

    def test_failed_child_closes_server_and_preserves_exit_code(self):
        self.run_case()

    def test_timeout_closes_server(self):
        self.run_case(timeout=True)


if __name__ == '__main__':
    unittest.main()
