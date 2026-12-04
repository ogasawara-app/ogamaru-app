"""Exercise the actual publishing shell with a deterministic Git/clock substitute."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).parent / 'scripts/push_schedule.sh'

class PublishTests(unittest.TestCase):
    def simulate(self, mode):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'git').write_text('''#!/usr/bin/env python3
import os,sys,pathlib
p=pathlib.Path(os.environ['TEST_ROOT']); args=sys.argv[1:]; mode=os.environ['TEST_MODE']
with (p/'calls').open('a') as f: f.write(' '.join(args)+'\\n')
if args[0]=='diff': sys.exit(0 if mode=='unchanged' else 1)
if args[:2]==['rebase','origin/main'] and mode=='conflict': sys.exit(1)
if args[0] in ('push','fetch'):
    counter=p/(args[0]+'-count'); n=int(counter.read_text())+1 if counter.exists() else 1; counter.write_text(str(n))
    if args[0]=='push' and (mode=='permanent' or mode=='transient' and n<3): sys.exit(1)
    if args[0]=='fetch' and mode=='fetch_failure' and n==1: sys.exit(1)
''')
            (root / 'sleep').write_text('#!/bin/sh\necho "sleep $1" >> "$TEST_ROOT/calls"\n')
            for name in ('git', 'sleep'): (root / name).chmod(0o755)
            result = subprocess.run(['bash', str(SCRIPT)], env={**os.environ, 'PATH':tmp+os.pathsep+os.environ['PATH'], 'TEST_ROOT':tmp, 'TEST_MODE':mode}, capture_output=True, text=True)
            calls=(root/'calls').read_text().splitlines()
            self.assertFalse(any('--force' in c for c in calls))
            return result.returncode, calls

    def test_success_and_unchanged(self):
        code,calls=self.simulate('success')
        self.assertEqual(code,0)
        self.assertEqual(calls.count('push origin HEAD:main'),1)
        code,calls=self.simulate('unchanged')
        self.assertEqual(code,0)
        self.assertFalse(any(c.startswith(('commit','push','fetch')) for c in calls))

    def test_server_error_recovers_without_duplicate_commit(self):
        code,calls=self.simulate('transient')
        self.assertEqual(code,0)
        self.assertEqual(calls.count('push origin HEAD:main'),3)
        self.assertEqual(sum(c.startswith('commit ') for c in calls),1)
        self.assertEqual([c for c in calls if c.startswith('sleep')],['sleep 5','sleep 10'])
        self.assertEqual(calls.count('rebase origin/main'),3)

    def test_fetch_recovers(self):
        code,calls=self.simulate('fetch_failure')
        self.assertEqual(code,0)
        self.assertEqual(calls.count('fetch origin main'),2)
        self.assertEqual(calls.count('push origin HEAD:main'),1)

    def test_persistent_failure_is_not_hidden(self):
        code,calls=self.simulate('permanent')
        self.assertNotEqual(code,0)
        self.assertEqual(calls.count('push origin HEAD:main'),5)
        self.assertEqual([c for c in calls if c.startswith('sleep')],['sleep 5','sleep 10','sleep 20','sleep 40'])

    def test_conflict_aborts_without_pushing(self):
        code,calls=self.simulate('conflict')
        self.assertNotEqual(code,0)
        self.assertIn('rebase --abort',calls)
        self.assertFalse(any(c.startswith('push ') for c in calls))

if __name__ == '__main__': unittest.main()
