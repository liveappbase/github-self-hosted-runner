"""bin/runner-disable: at most ONE SIGTERM per runscaler process (a 2nd signal cuts every busy job of the drain).

Before it signals pid P, runner-disable writes `P <start time>` to the record (sigterm.sent), the start time being the
RAW text of `TZ=UTC0 LC_ALL=C /bin/ps -o lstart= -p P`, compared byte for byte. A later run that finds the same pid
with the same start time sends nothing, says `already sent`, and only waits. FLAG removal, the lsof read and the
read-check-write-kill run under a lock (lockf -k sigterm.lock); the wait for the drain does not. Pinned here: the first
run signals and records (the record is written BEFORE the kill); the same pid and start time is never signalled again;
a reused pid (another start time) is; no record or a record line that does not parse is treated as absent (the
rewrite keeps every line that parses); a pid whose ps fails is neither signalled nor recorded; two runs at once send
one SIGTERM; a lockf failure exits 1 at once and changes nothing (FLAG stays), and only a lockf failure says `cannot
lock`; `no runscaler running` only when lsof lists no runscaler process; a record that cannot be written sends no
SIGTERM. The TZ cell runs the REAL /bin/ps on a live child under two zones.

A copy runs with every host path rewritten: FLAG, RUNNER (a file in the sandbox; lsof's stub lists its device and
inode for the cell's pids), runner-lock-free (a stub: free), the record and the lock (the sandbox), lsof, ps and kill
(stubs that log), and lockf (a stub that logs its call and runs the real lockf).
"""
import os
import subprocess
import unittest

from tests.studio.support import Sandbox

SCRIPT = 'bin/runner-disable'
START = 'Tue Dec  1 10:00:00 2026   '          # ps's lstart text: two spaces before a 1-digit day, trailing spaces
OTHER = 'Wed Dec  2 11:00:00 2026   '
SIGTERM = 'runner-disable: SIGTERM runscaler pid %s'
ALREADY = 'runner-disable: SIGTERM already sent to runscaler pid %s; waiting for the drain'
NONE = 'runner-disable: no runscaler running'
NOLOCK = 'runner-disable: cannot lock sigterm.lock'


class Rig:
    def __init__(self, test, real_ps=False, sent_dir=None):
        sb = self.sb = Sandbox(test)
        self.test = test
        self.fake = sb.mkdir('fake')
        self.scn = sb.mkdir('scenario')
        self.home = sb.mkdir('mac-runner')
        self.flag = sb.write(sb.path('enabled'), '')
        self.runner = sb.write(sb.path('bin', 'runner'), 'planted runscaler\n', 0o755)
        self.sent = os.path.join(sent_dir or self.home, 'sigterm.sent')
        self.lock = os.path.join(self.home, 'sigterm.lock')
        st = os.stat(self.runner)
        self.dev, self.ino = '0x%x' % st.st_dev, st.st_ino
        self.pids([])
        sb.stub('lsof', '[[ -f %(s)s/lsof-fail ]] && exit 1; /bin/cat %(s)s/lsof' % {'s': self.scn}, folder=self.fake)
        # ps: the scenario's lstart text for the pid (no file: ps fails); with scenario/block it waits for
        # scenario/release first (the concurrent cell)
        sb.stub('ps', '[[ $1 == -o && $2 == lstart= && $3 == -p ]] || exit 9\n'
                      'if [[ -e %(s)s/block ]]; then until [[ -e %(s)s/release ]]; do /bin/sleep 0.05; done; fi\n'
                      '[[ -f %(s)s/ps-$4 ]] || exit 1\n/bin/cat %(s)s/ps-$4' % {'s': self.scn}, folder=self.fake)
        # kill: logs, and logs whether the record already held the pid's line when the signal was sent
        sb.stub('kill', '[[ -f %(r)s ]] && /usr/bin/grep -q "^$2 " %(r)s && print -r -- "recorded $2" >> %(l)s'
                % {'r': self.sent, 'l': sb.path('logs', 'kill-recorded.log')}, folder=self.fake)
        sb.stub('lockf', '[[ -f %s/lockf-fail ]] && exit 73\nexec /usr/bin/lockf "$@"' % self.scn, folder=self.fake)
        sb.stub('runner-lock-free', 'print -r -- free', folder=self.fake)
        rewrites = [('FLAG=/Users/ci/.config/runner/enabled', 'FLAG=' + self.flag),
                    ('RUNNER=/Users/ci/bin/runner', 'RUNNER=' + self.runner),
                    ('LOCKFREE=/Users/ci/bin/runner-lock-free', 'LOCKFREE=' + os.path.join(self.fake, 'runner-lock-free')),
                    ('SENT=/Users/ci/mac-runner/sigterm.sent', 'SENT=' + self.sent),
                    ('SIGLOCK=/Users/ci/mac-runner/sigterm.lock', 'SIGLOCK=' + self.lock),
                    ('LOCKF=/usr/bin/lockf', 'LOCKF=' + os.path.join(self.fake, 'lockf')),
                    ('/usr/sbin/lsof', os.path.join(self.fake, 'lsof')),
                    ('kill -TERM $p', os.path.join(self.fake, 'kill') + ' -TERM $p')]
        if not real_ps:
            rewrites.append(('/bin/ps', os.path.join(self.fake, 'ps')))
        self.script = sb.copy_script(SCRIPT, rewrites, allow=['the holder of /tmp/runner.lock'])

    def pids(self, runscaler, others=()):
        """lsof lists these pids as running RUNNER's executable, and OTHERS as running another file."""
        text = ''.join('p%s\nD%s\ni%s\n' % (p, self.dev, self.ino) for p in runscaler)
        text += ''.join('p%s\nD%s\ni%s\n' % (p, self.dev, self.ino + 1) for p in others)
        self.sb.write(os.path.join(self.scn, 'lsof'), text)

    def ps(self, pid, text):
        self.sb.write(os.path.join(self.scn, 'ps-%s' % pid), text + '\n')

    def record(self, text):
        self.sb.write(self.sent, text)

    def read_record(self):
        with open(self.sent) as f:
            return f.read()

    def run(self, extra_env=None):
        r = self.sb.run(['/bin/zsh', '-f', self.script], extra_env=extra_env)
        return r.returncode, r.stdout.splitlines(), r.stderr

    def kills(self):
        return self.sb.calls('kill')


class TestOneSigterm(unittest.TestCase):
    def test_no_record_file_one_kill_and_a_record_written_before_it(self):
        r = Rig(self)
        r.pids([4242])
        r.ps(4242, START)
        rc, out, err = r.run()
        self.assertEqual((rc, err), (0, ''), out)
        self.assertEqual(r.kills(), [['-TERM', '4242']])
        self.assertIn(SIGTERM % 4242, out)
        self.assertEqual(r.read_record(), '4242 %s\n' % START)
        self.assertEqual(r.sb.calls('kill-recorded'), [['recorded', '4242']])   # written BEFORE the kill
        self.assertFalse(os.path.exists(r.flag))
        self.assertEqual(out[-1], 'runner-disable: disabled; the lock is free')

    def test_second_run_same_pid_same_start_sends_nothing(self):
        r = Rig(self)
        r.pids([4242])
        r.ps(4242, START)
        r.run()
        rc, out, _ = r.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(r.kills(), [['-TERM', '4242']])   # the first run's only
        self.assertIn(ALREADY % 4242, out)
        self.assertNotIn(SIGTERM % 4242, out)
        self.assertEqual(r.read_record(), '4242 %s\n' % START)

    def test_the_start_time_is_compared_raw_not_word_split(self):
        # a record of `Tue Dec  1 …` (two spaces) is the same start time: no kill
        r = Rig(self)
        r.pids([4242])
        r.ps(4242, START)
        r.record('4242 %s\n' % START)
        rc, out, _ = r.run()
        self.assertEqual((rc, r.kills()), (0, []), out)
        self.assertIn(ALREADY % 4242, out)

    def test_control_a_reused_pid_is_signalled_and_its_line_replaced(self):
        r = Rig(self)
        r.pids([4242])
        r.ps(4242, OTHER)
        r.record('4242 %s\n' % START)
        rc, out, _ = r.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(r.kills(), [['-TERM', '4242']])
        self.assertIn(SIGTERM % 4242, out)
        self.assertEqual(r.read_record(), '4242 %s\n' % OTHER)

    def test_a_new_pid_is_signalled_and_the_old_lines_kept(self):
        r = Rig(self)
        r.pids([5151])
        r.ps(5151, OTHER)
        r.record('4242 %s\n' % START)
        rc, out, _ = r.run()
        self.assertEqual(r.kills(), [['-TERM', '5151']])
        self.assertEqual(r.read_record(), '4242 %s\n5151 %s\n' % (START, OTHER))

    def test_an_unparsable_record_is_absent_one_kill_and_rewritten(self):
        r = Rig(self)
        r.pids([4242])
        r.ps(4242, START)
        r.record('4242\ngarbage line\n777 %s\n' % OTHER)
        rc, out, _ = r.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(r.kills(), [['-TERM', '4242']])
        self.assertEqual(r.read_record(), '777 %s\n4242 %s\n' % (OTHER, START))   # every line that parses is kept
        r.run()
        self.assertEqual(len(r.kills()), 1)   # and the rewritten record holds: no second kill

    def test_a_pid_whose_ps_fails_is_neither_signalled_nor_recorded(self):
        r = Rig(self)
        r.pids([4242])
        rc, out, _ = r.run()
        self.assertEqual((rc, r.kills()), (0, []), out)
        self.assertFalse(os.path.exists(r.sent))
        self.assertEqual([l for l in out if 'SIGTERM' in l or l == NONE], [])   # no line for it, and not "none"

    def test_two_pids_one_ps_fails_one_kill_one_record(self):
        r = Rig(self)
        r.pids([4242, 5151])
        r.ps(5151, START)
        rc, out, _ = r.run()
        self.assertEqual(r.kills(), [['-TERM', '5151']])
        self.assertEqual(r.read_record(), '5151 %s\n' % START)
        self.assertNotIn(NONE, out)

    def test_no_runscaler_running_is_said(self):
        r = Rig(self)
        r.pids([], others=[999])
        rc, out, _ = r.run()
        self.assertEqual((rc, r.kills()), (0, []), out)
        self.assertEqual(out, [NONE, 'runner-disable: disabled; the lock is free'])

    def test_a_failing_lsof_is_not_no_runscaler_running(self):
        r = Rig(self)
        r.sb.write(os.path.join(r.scn, 'lsof-fail'), '')
        rc, out, _ = r.run()
        self.assertEqual(r.kills(), [])
        self.assertNotIn(NONE, out)
        self.assertIn('runner-disable: lsof failed: cannot tell whether runscaler runs', out)

    def test_a_record_that_cannot_be_written_sends_no_sigterm(self):
        sb_missing = '/nonexistent-runner-disable-dir'
        r = Rig(self, sent_dir=sb_missing)
        r.pids([4242])
        r.ps(4242, START)
        rc, out, _ = r.run()
        self.assertEqual((rc, r.kills()), (1, []), out)
        self.assertIn('runner-disable: cannot write the record sigterm.sent: no SIGTERM sent', out)


class TestTheLock(unittest.TestCase):
    def test_lockf_fails_exit_1_at_once_and_nothing_changes(self):
        r = Rig(self)
        r.pids([4242])
        r.ps(4242, START)
        r.sb.write(os.path.join(r.scn, 'lockf-fail'), '')
        rc, out, _ = r.run()
        self.assertEqual((rc, out), (1, [NOLOCK]))
        self.assertTrue(os.path.exists(r.flag))          # the lock comes before FLAG's removal
        self.assertEqual(r.sb.calls('lsof'), [])
        self.assertEqual(r.sb.calls('runner-lock-free'), [])   # no wait
        self.assertEqual(r.kills(), [])

    def test_control_a_failure_inside_the_lock_is_not_cannot_lock(self):
        r = Rig(self)
        os.remove(r.runner)
        rc, out, _ = r.run()
        self.assertEqual(rc, 1, out)
        self.assertEqual(out, ['runner-disable: no %s' % r.runner])
        self.assertEqual(len(r.sb.calls('lockf')), 1)   # lockf ran, and took the lock

    def test_two_concurrent_runs_send_one_sigterm(self):
        r = Rig(self)
        r.pids([4242])
        r.ps(4242, START)
        r.sb.write(os.path.join(r.scn, 'block'), '')
        a = r.sb.start(['/bin/zsh', '-f', r.script], name='a')
        r.sb.wait_for(lambda: len(r.sb.calls('ps')) == 1, 'run A in ps, inside the lock')
        b = r.sb.start(['/bin/zsh', '-f', r.script], name='b')
        # B waits for the lock (its lockf call is logged), or, with no lock, reaches ps too
        r.sb.wait_for(lambda: len(r.sb.calls('lockf')) == 2 or len(r.sb.calls('ps')) == 2, 'run B at the lock')
        r.sb.write(os.path.join(r.scn, 'release'), '')
        r.sb.wait_for(lambda: a.poll() is not None and b.poll() is not None, 'both runs to end')
        outs = r.sb.output('a')[0].splitlines() + r.sb.output('b')[0].splitlines()
        self.assertEqual((a.returncode, b.returncode), (0, 0), outs)
        self.assertEqual(r.kills(), [['-TERM', '4242']], outs)
        self.assertEqual(sorted(l for l in outs if '4242' in l), [ALREADY % 4242, SIGTERM % 4242])


class TestTheZone(unittest.TestCase):
    """The REAL /bin/ps on a live child: a run under one zone records, a run under another reads the same text."""

    def test_two_zones_read_the_same_start_time(self):
        r = Rig(self, real_ps=True)
        child = subprocess.Popen(['/bin/sleep', '600'], stdin=subprocess.DEVNULL)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        r.pids([child.pid])
        rc, out, _ = r.run({'TZ': 'America/New_York'})
        self.assertEqual(r.kills(), [['-TERM', str(child.pid)]], out)
        utc = subprocess.run(['/bin/ps', '-o', 'lstart=', '-p', str(child.pid)], capture_output=True, text=True,
                             env={'TZ': 'UTC0', 'LC_ALL': 'C'}).stdout.rstrip('\n')
        self.assertEqual(r.read_record(), '%d %s\n' % (child.pid, utc))
        rc, out, _ = r.run({'TZ': 'Asia/Tokyo'})
        self.assertEqual(len(r.kills()), 1, out)
        self.assertIn(ALREADY % child.pid, out)
        # control: the two zones do print different local start times for the same child
        local = [subprocess.run(['/bin/ps', '-o', 'lstart=', '-p', str(child.pid)], capture_output=True, text=True,
                                env={'TZ': z, 'LC_ALL': 'C'}).stdout for z in ('America/New_York', 'Asia/Tokyo')]
        self.assertNotEqual(local[0], local[1])


if __name__ == '__main__':
    unittest.main()
