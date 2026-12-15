"""linux-docker/sbin/dvt-reaper --check (the D81 docker plan, A2b; 3.4 rule 2): the root answer to the broker's "is
this cgroup the ControlGroup of dvtest's unit dvt-<run-id>.scope?". Socket-activated with Accept=yes, so the
connection is its fd 0 and fd 1 (here: one end of a socketpair, as systemd passes it). It reads at most 80 bytes; a
line that is not a run-id (`^[a-z0-9-]{1,64}$`) or is longer gets `none` and NO systemctl call; no full line in 2 s:
closed with no answer, the process gone within 3 s. A good run-id runs, as an argv (no shell),
`systemctl --user -M dvtest@ show -p ControlGroup --value -- dvt-<run-id>.scope` (a fake systemctl here, which logs its
argv and answers from a table) and answers that value only when it is one non-empty line under
`/user.slice/user-<uid>.slice/user@<uid>.service/` that ends in the unit's own name; else `none` (a mkdir-made dir
has no unit: an empty value). Each cell has its control. Portable."""
import json
import os
import socket
import subprocess
import time
import unittest

from tests.hetzner import dvtlib
from tests.hetzner.dvtlib import REAPER, Tree

GOOD = '/user.slice/user-1001.slice/user@1001.service/app.slice/dvt-abc.scope'
FAKE = '''#!%s -I
import json, sys
here = %r
with open(here + '/calls.log', 'a') as f:
    f.write(json.dumps(sys.argv[1:]) + '\\n')
with open(here + '/units.json') as f:
    units = json.load(f)
sys.stdout.write(units.get(sys.argv[-1], '') + '\\n')
'''
RUN = '''import importlib.machinery, importlib.util, sys
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader('dvt_reaper', %r)
spec = importlib.util.spec_from_loader('dvt_reaper', loader)
m = importlib.util.module_from_spec(spec)
loader.exec_module(m)
m.CONF, m.SYSTEMCTL = %r, %r
sys.exit(m.main(['--check']))
'''


class Check(unittest.TestCase):
    def setUp(self):
        self.t = Tree(self)
        self.fake = os.path.join(self.t.root, 'systemctl')
        with open(self.fake, 'w') as f:
            f.write(FAKE % (dvtlib.python(), self.t.root))
        os.chmod(self.fake, 0o755)
        self.units({'dvt-abc.scope': GOOD})

    def units(self, table):
        with open(os.path.join(self.t.root, 'units.json'), 'w') as f:
            json.dump(table, f)

    def calls(self):
        p = os.path.join(self.t.root, 'calls.log')
        if not os.path.exists(p):
            return []
        with open(p) as f:
            return [json.loads(l) for l in f]

    def ask(self, data, close=True, wait=5):
        """One connection: DATA sent (None: nothing), our write side shut when CLOSE -> (answer, stderr, seconds the
        process lived)."""
        a, b = socket.socketpair()
        t0 = time.monotonic()
        p = subprocess.Popen([dvtlib.python(), '-I', '-c', RUN % (REAPER, self.t.conf, self.fake)], stdin=b, stdout=b,
                             stderr=subprocess.PIPE, cwd=self.t.root, text=False)
        b.close()
        if data is not None:
            a.sendall(data)
        if close and data is not None:
            a.shutdown(socket.SHUT_WR)
        a.settimeout(wait)
        got = b''
        try:
            while True:
                x = a.recv(4096)
                if not x:
                    break
                got += x
        except socket.timeout:
            p.kill()
        except ConnectionResetError:     # Linux: the check closed with our bytes unread; what came before stands
            pass
        finally:
            a.close()
        err = p.stderr.read()
        p.wait(wait)
        return got, err.decode(), time.monotonic() - t0

    def test_a_good_run_id_gets_its_control_group(self):
        got, err, _ = self.ask(b'abc\n')
        self.assertEqual(got, (GOOD + '\n').encode(), err)
        self.assertEqual(self.calls(), [['--user', '-M', 'dvtest@', 'show', '-p', 'ControlGroup', '--value', '--',
                                         'dvt-abc.scope']])

    def test_bad_lines_get_none_and_no_systemctl_call(self):
        for line in (b'$(touch x)\n', b' x\n', b'x y\n', b'X\n', b'../x\n', b'dvt-x.scope\n', b'a' * 256 + b'\n',
                     b'\n', b'abc\r\n', b'abc;id\n', b'`touch x`\n', b'a' * 65 + b'\n', b'-\xff\n'):
            got, err, _ = self.ask(line)
            self.assertEqual(got, b'none\n', (line, err))
            self.assertEqual(self.calls(), [], line)
            self.assertFalse(os.path.lexists(os.path.join(self.t.root, 'x')))
            self.assertNotIn('sh:', err)
            self.assertNotIn('Traceback', err)

    def test_more_than_80_bytes_with_no_newline_get_none(self):
        got, err, _ = self.ask(b'a' * 81, close=False)
        self.assertEqual(got, b'none\n', err)
        self.assertEqual(self.calls(), [])

    def test_control_the_longest_run_id_is_asked(self):
        rid = 'a' * 64
        self.units({'dvt-%s.scope' % rid: GOOD.replace('dvt-abc', 'dvt-' + rid)})
        got, err, _ = self.ask(rid.encode() + b'\n')
        self.assertEqual(got, (GOOD.replace('dvt-abc', 'dvt-' + rid) + '\n').encode(), err)

    def test_a_silent_peer_is_closed_at_2_s_with_no_answer(self):
        got, err, lived = self.ask(None, close=False)
        self.assertEqual(got, b'')
        self.assertGreaterEqual(lived, 1.9)
        self.assertLess(lived, 3.0)
        self.assertEqual(self.calls(), [])

    def test_a_part_line_then_silence_is_closed_with_no_answer(self):
        got, err, lived = self.ask(b'abc', close=False)
        self.assertEqual(got, b'')
        self.assertLess(lived, 3.0)
        self.assertEqual(self.calls(), [])

    def test_a_part_line_then_eof_gets_no_answer(self):
        got, err, lived = self.ask(b'abc')
        self.assertEqual(got, b'')
        self.assertEqual(self.calls(), [])

    def test_a_missing_unit_gets_none(self):
        """A mkdir-made dvt-x has no unit: systemctl answers an empty ControlGroup."""
        got, err, _ = self.ask(b'x\n')
        self.assertEqual(got, b'none\n', err)
        self.assertEqual(len(self.calls()), 1)

    def test_a_value_outside_dvtest_s_manager_gets_none(self):
        for value in ('/system.slice/x.service', '/user.slice/user-1002.slice/user@1002.service/app.slice/dvt-abc.scope',
                      '/user.slice/user-1001.slice/session-3.scope/dvt-abc.scope', 'user.slice/user-1001.slice/user@1001.service/dvt-abc.scope',
                      GOOD.replace('dvt-abc.scope', 'dvt-abd.scope'), GOOD + '\n' + GOOD, GOOD + ' x',
                      '/user.slice/user-1001.slice/user@1001.service/../user@1001.service/dvt-abc.scope'):
            self.units({'dvt-abc.scope': value})
            got, err, _ = self.ask(b'abc\n')
            self.assertEqual(got, b'none\n', (value, err))

    def test_a_refused_conf_answers_nothing(self):
        os.chmod(self.t.conf, 0o666)
        got, err, _ = self.ask(b'abc\n')
        self.assertEqual(got, b'')
        self.assertIn('REFUSE', err)
        self.assertEqual(self.calls(), [])


if __name__ == '__main__':
    unittest.main()
