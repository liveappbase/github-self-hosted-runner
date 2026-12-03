"""linux-docker/bin/runner-token restart (the token-rotation plan, rev 5: "The change", `restart`, and "TDD"): runscaler
starts on the token file on disk, proven.

- REFUSALS (their own fix only, never the way back): a unit not enabled, not active or frozen (FreezerState); exit 5
  when config.toml was installed after the running process started (runner-facts.sh's unstarted + install_of), naming
  the next step, whose `~/bin/runner-updater status` line the cell runs; a clock more than 5 s behind the live file's
  ctime (no restart).
- SKIP: THE RUNS RULE alone (a start after the live file's ctime; /healthz lists every set): no restart; read again
  right before the restart, with FreezerState.
- QUIET: core/idle.jq alone over healthz_pair, an empty state (no set excused), 60 min of reads; not quiet: no
  restart, and the hand restart only when every reason of the last read is a readiness reason (a set not listed or
  not ready) by idle.jq's own texts.
- THE PROOF: the RUNS RULE with AFTER = the live file's CTIME (never its mtime, never a log line) and pool-ready READY
  (40 reads). YES and a `.old` of other bytes: THE DELETE LINE; NO: its cause, and the way back only with such a
  `.old`.
Every cell runs the real scripts (support.Pool's production run, tests/hetzner/tokenlib.py's taps) in a throwaway
container, as RS_USER. The cells whose run would wait for 60 min use the fake clock (Pool.fake_clock). Named for its
CI part, test_token_*.py (.github/workflows/release-check.yml).
"""
import os
import re
import subprocess
import time
import unittest

from tests.hetzner.support import needs_container
from tests.hetzner.tokenlib import DELETE, HAND, NEW, OLD, WAY_BACK, Host

SLOW = {'RUNNER_TOKEN_QUIET_PAUSE': '600'}   # with the fake clock: 60 min of reads in a few rounds


def nr(**over):
    """/healthz: both sets listed, not ready, every count 0 (OVER on each)."""
    sets = []
    for n in ('linux-ci-main', 'linux-ci-small'):
        d = dict(name=n, ready=False, idle=0, busy=0, provisioning=0, removing=0, metrics={})
        d.update(over)
        sets.append(d)
    return {'scale_sets': sets}


def rotated(test, fake=False):
    """A Host whose live file was just rotated (`.old` = OLD, live = NEW, its ctime the rename's) and whose runscaler
    started at or before that ctime; with FAKE, the fake clock from then on (10 s ahead of the real one)."""
    h = Host(test)
    h.rotated()
    if fake:
        h.fake_clock()
    return h


def ctime(h):
    return int(os.stat(h.live).st_ctime)


def say(r):
    return r.stdout + r.stderr


@needs_container
class Refusals(unittest.TestCase):
    def test_a_unit_that_is_frozen_disabled_or_inactive_refuses_with_its_fix_and_no_way_back(self):
        for why, unit, text in (('frozen', {'freezer': 'frozen'}, 'systemctl --user thaw runscaler'),
                                ('frozen, a process that already runs the file', {'freezer': 'frozen', 'start': 1},
                                 'systemctl --user thaw runscaler'),
                                ('disabled', {'enabled': False}, 'systemctl --user enable --now runscaler'),
                                ('inactive', {'active': False}, 'systemctl --user start runscaler')):
            with self.subTest(why):
                h = rotated(self)
                if 'start' in unit:
                    unit = dict(unit, start=ctime(h) + 1)   # SKIP would say yes: the proof would say NO, exit 3
                h.set_unit(**unit)
                r = h.restart()
                self.assertEqual(r.returncode, 1, say(r))
                self.assertIn(text, r.stdout)
                self.assertEqual(h.restarts(), [])
                self.assertNotIn(WAY_BACK, r.stdout)
                self.assertNotIn('mv -f', r.stdout)
                # refused before the first /healthz read: no 60 min of reads first
                self.assertEqual(json_tap(h).get('hz_reads', 0), 0, 'it read /healthz before it refused')

    def test_a_live_token_file_runner_start_would_refuse_is_never_restarted_on(self):
        """F5: the live token file must be a non-empty regular 0600 file of RS_USER (what runner-start starts on) at the
        start of `restart` and again right before the restart, and a stat of it that fails is a refusal (never
        arithmetic on an empty value): an empty file, mode 0644, another owner, a stat that fails, and the file removed
        after the quiet pair's last read: exit 1, no restart (a restart would stop a healthy runscaler for one that
        cannot start)."""
        def failing_stat(h):
            h.write(h.path('stubs', 'stat'), '#!/bin/bash\ncase " $* " in *" %s "*) exit 1 ;; esac\n'
                    'exec /usr/bin/stat "$@"\n' % h.live, 0o755)
        cases = {
            'empty': lambda h: h.write(h.live, '', 0o600),
            'mode 0644': lambda h: os.chmod(h.live, 0o644),
            'another owner': lambda h: os.chown(h.live, 1234, 1234),
            'a stat that fails': failing_stat,
            'removed after the last quiet read': lambda h: h.tap(at_read={'2': ['rm:' + h.live]}),
        }
        for why, setup in cases.items():
            with self.subTest(why):
                h = rotated(self)
                setup(h)
                r = h.restart()
                self.assertEqual(r.returncode, 1, say(r))
                self.assertIn('REFUSE', r.stdout)
                self.assertIn(h.live, r.stdout)
                self.assertEqual(h.restarts(), [])
                self.assertNotIn('YES', r.stdout)
                if 'removed' not in why:              # refused at the start: before the first /healthz read
                    self.assertEqual(json_tap(h).get('hz_reads', 0), 0, 'it read /healthz before it refused')

    def test_a_unit_that_sets_runner_start_config_refuses(self):
        """F14: runner-start honours RUNNER_START_CONFIG, so a unit whose Environment names it may start runscaler on
        another config (and another token file) than the one this proves: refused before any /healthz read, no
        restart. The control: the unit's own Environment (TZ=UTC) and another variable are no refusal."""
        for env, refused in (('TZ=UTC RUNNER_START_CONFIG=/home/root/.config/runner/other.toml', True),
                             ('RUNNER_START_CONFIG=/home/root/.config/runner/config.toml', True),
                             ('TZ=UTC', False), ('TZ=UTC LANG=C.UTF-8', False)):
            with self.subTest(env):
                h = rotated(self)
                h.set_unit(environment=env)
                r = h.restart()
                if refused:
                    self.assertEqual(r.returncode, 1, say(r))
                    self.assertIn('RUNNER_START_CONFIG', r.stdout)
                    self.assertEqual(h.restarts(), [])
                    self.assertEqual(json_tap(h).get('hz_reads', 0), 0, 'it read /healthz before it refused')
                else:
                    self.assertEqual(r.returncode, 0, say(r))
                    self.assertEqual(len(h.restarts()), 1)

    def test_a_config_installed_after_the_start_refuses_with_exit_5_and_a_next_step_that_runs(self):
        h = rotated(self)
        m = int(os.stat(h.rpath('config.toml')).st_mtime)
        h.set_unit(start=m - 5)
        r = h.restart()
        self.assertEqual(r.returncode, 5, say(r))
        self.assertIn('config.toml is newer than the running runscaler', r.stdout)
        self.assertIn('at a QUIET time (a restart is a drain of up to 70 min): `systemctl --user restart runscaler`, then '
                      '`~/build/bin/runner-token restart` again for the proof', r.stdout)
        self.assertEqual(h.restarts(), [])
        self.assertNotIn(WAY_BACK, r.stdout)
        line = re.search(r'As root run `([^`]+)`', r.stdout).group(1)
        self.assertEqual(line, '~/bin/runner-updater status')
        p = subprocess.run(['bash', '-c', line], env=h.env(), cwd=h.HOME, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=300)
        self.assertNotIn(p.returncode, (2, 127), p.stdout + p.stderr)
        # the control: a command that is not there (pool-image.sh has no status mode) exits 2
        c = subprocess.run(['bash', '-c', 'bash ~/build/setup/pool-image.sh status'], env=h.env(), cwd=h.HOME,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        self.assertEqual(c.returncode, 2, c.stdout + c.stderr)

    def test_a_clock_behind_the_token_file_refuses_within_5_s_and_restarts_nothing(self):
        h = Host(self)
        h.rotated()
        h.fake_clock(ahead=-60)
        r = h.restart()
        self.assertEqual(r.returncode, 1, say(r))
        self.assertIn('the clock is behind the token file', r.stdout)
        self.assertEqual(h.restarts(), [])
        waits = [e for e in h.events() if e == 'sleep 0.2']
        self.assertLessEqual(len(waits), 26, 'the wait is bounded to 5 s')


@needs_container
class Quiet(unittest.TestCase):
    def run_quiet(self, setup):
        h = rotated(self, fake=True)
        setup(h)
        r = h.restart(env=SLOW)
        return h, r

    def test_a_pool_that_is_not_quiet_is_not_restarted(self):
        cases = {
            'idle 1': lambda h: h.both(idle=1),
            'provisioning 1': lambda h: h.both(provisioning=1),
            'assigned_jobs 1': lambda h: h.both(metrics={'assigned_jobs': 1}),
            'busy 1 on one set': lambda h: h.healthz_sets({'name': 'linux-ci-main', 'busy': 1}, {'name': 'linux-ci-small'}),
            'not ready and removing 1': lambda h: h.both(ready=False, removing=1),
            'not ready and desired_runners 1': lambda h: h.both(ready=False, metrics={'desired_runners': 1}),
            'no answer': lambda h: h.curl.update(healthz=None),
            'metrics null': lambda h: h.both(metrics=None),
            'absent, then not ready and busy 1': lambda h: h.curl.update(healthz_seq=[{'scale_sets': []}, nr(busy=1)] * 200),
        }
        for why, setup in cases.items():
            with self.subTest(why):
                h, r = self.run_quiet(setup)
                self.assertEqual(r.returncode, 1, say(r))
                self.assertIn('REFUSE not quiet within 60 min of reads', r.stdout)
                self.assertEqual(h.restarts(), [])
                self.assertNotIn(HAND, r.stdout)
                self.assertGreaterEqual(len([e for e in h.events() if e == 'healthz read']), 6, 'it read again')

    def test_readiness_alone_gets_the_hand_restart_and_no_restart(self):
        """F12: also a line idle.jq joins from the two reads ("SET: absent from /healthz, not ready") when each of its
        reasons is a readiness reason; any work reason (test_a_pool_that_is_not_quiet_is_not_restarted) gets none."""
        cases = {
            'listed, not ready, every count 0': lambda h: h.both(ready=False),
            'a set not listed, every count 0': lambda h: h.healthz_sets({'name': 'linux-ci-main'}),
            'no set listed at all': lambda h: h.healthz_sets(),
            'absent on one read, not ready on the other': lambda h: h.curl.update(healthz_seq=[{'scale_sets': []}, nr()] * 200),
        }
        for why, setup in cases.items():
            with self.subTest(why):
                h, r = self.run_quiet(setup)
                self.assertEqual(r.returncode, 1, say(r))
                self.assertEqual(h.restarts(), [])
                self.assertIn(HAND + ', then `~/build/bin/runner-token restart` again for the proof', r.stdout)

    def test_the_control_a_quiet_pool_is_restarted_once_and_the_lock_stays_with_the_restart(self):
        h, r = self.run_quiet(lambda h: h.both())
        self.assertEqual(r.returncode, 0, say(r))
        self.assertEqual(len(h.restarts()), 1)
        self.assertIn('YES: runscaler runs the token file now on disk', r.stdout)
        fds = [c for c in h.systemctl_fds() if c['argv'][:2] == ['--user', 'try-restart']]
        self.assertEqual([(c['fd8'], c['fd9']) for c in fds], [(True, False)], 'the drain keeps the lock (fd 8)')
        shows = [c for c in h.systemctl_fds() if c['argv'][1:2] == ['show']]
        self.assertTrue(shows)
        self.assertEqual([c for c in shows if c['fd8'] or c['fd9']], [], 'no read holds a lock')


@needs_container
class Skip(unittest.TestCase):
    def test_a_process_that_already_runs_the_live_file_needs_no_quiet_pool(self):
        """SKIP comes before the quiet wait: the proof of a busy pool's process that started after the change is YES
        at once, not 60 min of reads and `not quiet`."""
        h = rotated(self, fake=True)
        h.set_unit(start=ctime(h) + 1)
        h.healthz_sets({'name': 'linux-ci-main', 'busy': 1}, {'name': 'linux-ci-small'})
        r = h.restart(env=SLOW)
        self.assertEqual(r.returncode, 0, say(r))
        self.assertIn('YES', r.stdout)
        self.assertEqual(h.restarts(), [])
        # the control: the same busy pool, its process started before the change: not quiet, no restart
        h = rotated(self, fake=True)
        h.set_unit(start=ctime(h))
        h.healthz_sets({'name': 'linux-ci-main', 'busy': 1}, {'name': 'linux-ci-small'})
        r = h.restart(env=SLOW)
        self.assertEqual(r.returncode, 1, say(r))
        self.assertIn('REFUSE not quiet', r.stdout)
        self.assertEqual(h.restarts(), [])

    def test_a_process_that_already_runs_the_live_file_is_not_restarted(self):
        h = rotated(self)
        h.set_unit(start=ctime(h) + 1)
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        self.assertEqual(h.restarts(), [])
        self.assertIn('YES', r.stdout)
        # the control: a start in the ctime's own second is no proof: one restart
        h = rotated(self)
        h.set_unit(start=ctime(h))
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        self.assertEqual(len(h.restarts()), 1)

    def test_skip_reads_the_change_time_live_ok_checked_not_a_second_stat(self):
        """G3: SKIP uses the token file's ctime that live_ok read and checked, not a second stat: a `stat -c %Z` of the
        live file that fails right after live_ok's read (here: every one before the first /healthz read is answered: a
        transient failure) still gives SKIP at once for a process that started after the change: YES on a busy pool,
        no restart, no quiet wait (a failed second read fell through to the quiet wait: 60 min of reads, then REFUSE).
        The control: the same stat, a process that started at the change: not quiet, REFUSE, no restart."""
        for after_change in (True, False):
            with self.subTest(started_after_the_change=after_change):
                h = rotated(self, fake=True)
                h.set_unit(start=ctime(h) + (1 if after_change else 0))
                h.healthz_sets({'name': 'linux-ci-main', 'busy': 1}, {'name': 'linux-ci-small'})
                h.write(h.path('stubs', 'stat'), '#!/bin/bash\nif [ "$*" = "-c %%Z -- %s" ] && ! grep -s -q hz_reads %s; then\n'
                        '  echo "stat failed" >> %s; exit 1\nfi\nexec /usr/bin/stat "$@"\n'
                        % (h.live, h.path('tap.json'), h.path('logs', 'events.log')), 0o755)
                r = h.restart(env=SLOW)
                self.assertEqual(h.restarts(), [])
                if after_change:
                    self.assertEqual(r.returncode, 0, say(r))
                    self.assertIn('YES', r.stdout)
                    self.assertNotIn('REFUSE', r.stdout)
                else:
                    self.assertEqual(r.returncode, 1, say(r))
                    self.assertIn('REFUSE not quiet', r.stdout)

    def test_a_unit_frozen_between_the_quiet_read_and_the_restart_is_not_restarted(self):
        h = rotated(self)
        h.tap(at_read={'2': ['freeze']})          # the quiet pair's second read (SKIP read none: start <= ctime)
        r = h.restart()
        self.assertEqual(r.returncode, 1, say(r))
        self.assertIn('FreezerState', r.stdout)
        self.assertEqual(h.restarts(), [])
        self.assertIn('tap read 2: freeze', h.events())

    def test_only_the_unit_read_comes_between_the_last_quiet_read_and_the_restart(self):
        """F4: the clock wait comes before the quiet pair, so between the pair's second /healthz read and the restart
        there is the unit's read again (F2: unit_read, FreezerState) and nothing else: no clock wait, no other read
        of systemd or /healthz (each would be time in which a job may start)."""
        for fake in (False, True):
            with self.subTest(fake_clock=fake):
                h = rotated(self, fake=fake)
                r = h.restart(env=SLOW if fake else None)
                self.assertEqual(r.returncode, 0, say(r))
                ev = h.events()
                i = ev.index('systemctl --user try-restart runscaler')
                last = max(n for n in range(i) if ev[n] == 'healthz read')
                prev = max(n for n in range(last) if ev[n] == 'healthz read')
                self.assertIn(ev[prev + 1:last], ([], ['sleep 3']), 'the pair (healthz_pair: 3 s apart): %r' % ev[:i + 1])
                self.assertEqual(ev[last + 1:i], [
                    'systemctl --user show runscaler -p ActiveState -p UnitFileState -p MainPID -p ActiveEnterTimestamp '
                    '--timestamp=unix', 'systemctl --user show runscaler -p FreezerState'], ev[:i + 1])

    def test_a_unit_disabled_or_stopped_at_the_last_quiet_read_is_not_restarted(self):
        """F2: the unit is read again right before the restart (enabled, active, not frozen), as pool-image.sh does
        before its start: a person's `disable --now`, `disable` or `stop` just after the quiet pair's last read gets
        no restart (a restart would start CI again), exit 1, and the unit stays as that person left it."""
        for act, enabled, active, text in (('disable', False, False, 'not enabled'),
                                           ('disable-only', False, True, 'not enabled'),
                                           ('stop', True, False, 'not active')):
            with self.subTest(act):
                h = rotated(self)
                h.tap(at_read={'2': [act]})
                r = h.restart()
                self.assertEqual(r.returncode, 1, say(r))
                self.assertIn('tap read 2: ' + act, h.events())
                self.assertIn(text, r.stdout)
                self.assertEqual(h.restarts(), [])
                self.assertNotIn(WAY_BACK, r.stdout)
                u = h.unit_now()
                self.assertEqual((u['enabled'], u['active']), (enabled, active))

    def test_a_unit_stopped_after_the_last_unit_read_is_never_started(self):
        """G2: a person's `stop` or `disable --now` after the last unit read (its FreezerState read, the 2nd) and
        before the restart call: the restart call is `try-restart`, which never starts a stopped unit, so the unit
        stays as the person left it, zero starts, and the proof says NO with its cause, no delete line. A `freeze`
        there: systemd thaws a frozen unit before it runs a job on it (systemctl(1), `freeze`), so try-restart thaws
        and restarts it: one restart, the unit running, and the proof (which reads FreezerState after the restart)
        says YES. The control: no action there: one restart, YES."""
        for act, enabled, active, cause in (('stop', True, False, 'the process did not restart'),
                                            ('disable', False, False, 'the process did not restart'),
                                            ('freeze', True, True, None),
                                            (None, True, True, None)):
            with self.subTest(act):
                h = rotated(self)
                if act:
                    h.tap(at_freezer={'2': [act]})
                r = h.restart()
                u = h.unit_now()
                if cause is None:
                    self.assertEqual(r.returncode, 0, say(r))
                    self.assertIn('YES', r.stdout)
                    self.assertEqual(len(h.restarts()), 1)
                    self.assertEqual(len(h.starts()), 1)
                    self.assertEqual((u['enabled'], u['active'], u.get('freezer', 'running')), (True, True, 'running'))
                    if act:
                        self.assertIn('tap freezer 2: ' + act, h.events())
                    continue
                self.assertEqual(r.returncode, 3, say(r))
                self.assertIn('tap freezer 2: ' + act, h.events())
                self.assertIn('NO: ', r.stdout)
                self.assertIn(cause, r.stdout)
                self.assertNotIn(DELETE, r.stdout)
                self.assertEqual(h.starts(), [], 'a start after the last unit read')
                self.assertEqual((u['enabled'], u['active']), (enabled, active))

    def test_a_restart_by_someone_else_between_the_quiet_read_and_ours_skips_ours(self):
        h = rotated(self, fake=True)
        h.tap(at_read={'2': ['restart']})
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        self.assertIn('tap read 2: restart', h.events())
        self.assertEqual(h.restarts(), [])
        self.assertIn('no restart', r.stdout)
        self.assertIn('YES', r.stdout)


@needs_container
class Proof(unittest.TestCase):
    def test_a_unit_frozen_after_the_restart_is_no(self):
        h = rotated(self)
        h.tap(on_restart='freeze')
        r = h.restart()
        self.assertEqual(r.returncode, 3, say(r))
        self.assertIn('NO: runscaler does not run the token file on disk', r.stdout)
        self.assertIn('FreezerState', r.stdout)
        self.assertNotIn(DELETE, r.stdout)

    def test_old_listening_lines_and_a_process_that_did_not_restart_are_no(self):
        h = rotated(self)
        with open(h.rpath('runner.log'), 'a') as f:
            f.write('%s INFO  linux-ci-main: Listening for jobs\n' % time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime()))
        h.tap(on_restart='noop')
        r = h.restart()
        self.assertEqual(r.returncode, 3, say(r))
        self.assertIn('the process did not restart', r.stdout)
        self.assertEqual(len(h.restarts()), 1)
        self.assertIn(WAY_BACK, r.stdout)
        self.assertNotIn(DELETE, r.stdout)

    def test_a_process_replaced_during_the_proof_s_reads_is_no_whatever_the_log_says(self):
        """THE RUNS RULE's own pair: runscaler started again between its two /healthz reads (a crash loop, a token
        GitHub refuses) is NO, even with fresh `Listening for jobs` lines and pool-ready READY just before."""
        h = rotated(self)
        with open(h.rpath('runner.log'), 'a') as f:
            f.write('%s INFO  linux-ci-main: Listening for jobs\n' % time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime()))
        h.tap(at_read={'4': ['restart']})   # quiet's pair 1-2, pool-ready 3, the runs pair 4-5
        r = h.restart()
        self.assertEqual(r.returncode, 3, say(r))
        self.assertIn('tap read 4: restart', h.events())
        self.assertIn('runscaler changed during the /healthz reads', r.stdout)
        self.assertEqual(len(h.restarts()), 1)
        self.assertNotIn(DELETE, r.stdout)
        # the control: the same run with no restart at read 4 is YES
        h = rotated(self)
        h.tap(at_read={'9': ['restart']})
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        self.assertIn(DELETE, r.stdout)

    def test_a_process_replaced_right_after_ready_is_no(self):
        """F3: one process throughout the proof: runscaler's "PID START" read before the READY wait must be the one
        the runs rule reads after it. A replacement right after READY (a crash-restart: it lists both sets, none
        ready) is NO, with no delete line. The control: the same run with no replacement is YES."""
        h = rotated(self)
        h.tap(after_ready=['restart', 'not-ready'])
        r = h.restart()
        self.assertEqual(r.returncode, 3, say(r))
        self.assertIn('tap after ready: restart', h.events())
        self.assertIn('NO: ', r.stdout)
        self.assertNotIn(DELETE, r.stdout)
        self.assertEqual(len(h.restarts()), 1)
        h = rotated(self)
        h.tap(after_ready=['not-ready'])
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        self.assertIn(DELETE, r.stdout)

    def test_a_start_between_next_s_write_and_the_rename_is_restarted_before_any_delete_line(self):
        """r4 N-1: the validate makes `_next`'s mtime 10 s older; a runscaler start after that mtime and at or before
        the rename (it read the OLD token) must not count: one restart, and the delete line only after it. Second
        row: rotate SIGKILLed right after its `mv`, then the printed fix (`restart`)."""
        for row in ('whole', 'cut after mv'):
            with self.subTest(row):
                h = Host(self)
                h.tap(age_next=h.next)
                if row == 'cut after mv':
                    h.kill('mv', 'after')
                r = h.rotate()
                self.assertEqual(r.returncode, 0 if row == 'whole' else -9, say(r))
                if row == 'cut after mv':
                    h.unkill()
                    r = h.rotate()
                    self.assertIn('If the old token still exists on GitHub: run `~/build/bin/runner-token restart`',
                                  r.stdout)
                s = os.stat(h.live)
                m, c = int(s.st_mtime), int(s.st_ctime)
                start = max(m, int(os.stat(h.rpath('config.toml')).st_mtime)) + 1   # after config.toml's install too
                h.set_unit(start=start)
                self.assertTrue(m < start <= c, (m, start, c))
                r = h.restart()
                self.assertEqual(r.returncode, 0, say(r))
                self.assertEqual(len(h.restarts()), 1)
                self.assertLess(r.stdout.index('restarting runscaler'), r.stdout.index(DELETE))

    def test_after_the_way_back_and_no_restart_the_proof_is_no(self):
        """The way back (`mv -f .old live`) with no restart: the process runs the NEW token, the file is the OLD one
        (its mtime the old write's, its ctime the way back's): NO, and no delete line (no .old)."""
        h = rotated(self)
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        self.assertIn(DELETE, r.stdout)
        os.rename(h.old, h.live)
        h.tap(on_restart='noop')
        r = h.restart()
        self.assertEqual(r.returncode, 3, say(r))
        self.assertIn('the process did not restart', r.stdout)
        self.assertNotIn(DELETE, r.stdout)
        self.assertNotIn(WAY_BACK, r.stdout)

    def test_never_ready_with_a_process_that_already_runs_the_file_is_no_with_zero_restarts(self):
        h = rotated(self)
        h.set_unit(start=ctime(h) + 1)
        h.tap(ready=False)
        r = h.restart()
        self.assertEqual(r.returncode, 3, say(r))
        self.assertIn('not READY within', r.stdout)
        self.assertEqual(h.restarts(), [])
        self.assertIn(WAY_BACK, r.stdout)
        self.assertEqual(json_tap(h)['ready_calls'], 40)

    def test_a_pause_with_leading_zeros_is_decimal_and_another_word_is_a_usage_error(self):
        """F9: a pause knob of 1-4 digits is read as decimal (10#): RUNNER_TOKEN_READY_PAUSE=0008 waits 8 s between
        READY reads and ends the READY timeout by the NO path (exit 3, its minutes, the way back), not by an arithmetic
        error; a value that is not 1-4 digits refuses at the start (usage, exit 2), for every knob."""
        h = rotated(self, fake=True)
        h.set_unit(start=ctime(h) + 1)
        h.tap(ready=False)
        r = h.restart(env={'RUNNER_TOKEN_READY_PAUSE': '0008'})
        self.assertEqual(r.returncode, 3, say(r))
        self.assertIn('not READY within 6 min (40 reads of pool-ready)', r.stdout)
        self.assertIn(WAY_BACK, r.stdout)
        self.assertEqual(len([e for e in h.events() if e == 'sleep 8']), 39)
        for knob in ('RUNNER_TOKEN_READY_PAUSE', 'RUNNER_TOKEN_QUIET_PAUSE', 'RUNNER_TOKEN_RETRY_PAUSE'):
            for v in ('x', '12345', '-1', '8 9'):   # (an empty value is the default)
                with self.subTest(knob, value=v):
                    r = h.restart(env={knob: v})
                    self.assertEqual(r.returncode, 2, say(r))
                    self.assertIn('usage: runner-token', say(r))

    def test_ready_on_the_third_read_is_yes(self):
        h = rotated(self)
        h.tap(ready_from=3)
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        self.assertIn('YES', r.stdout)
        self.assertEqual(json_tap(h)['ready_calls'], 3)


def json_tap(h):
    import json
    return json.loads(h.read(h.path('tap.json')) or '{}')


@needs_container
class DeleteLine(unittest.TestCase):
    def test_yes_with_an_old_file_of_another_token_prints_the_delete_line(self):
        h = rotated(self)
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        self.assertIn('this host now runs the new token: ' + DELETE + ' (if no other host uses it); then `rm %s`' % h.old,
                      r.stdout)
        self.assertNotIn(WAY_BACK, r.stdout)

    def test_yes_with_an_old_file_of_the_same_bytes_prints_no_delete_line(self):
        h = rotated(self)
        os.remove(h.old)
        h.write(h.old, NEW, 0o600)
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        self.assertIn('YES', r.stdout)
        self.assertNotIn(DELETE, r.stdout)

    def test_an_old_file_of_the_same_token_and_a_newline_or_unreadable_prints_no_delete_line(self):
        """F1: `.old` is compared as runner-start loads a token (trailing newlines stripped), and a compare that cannot
        read it is "not different": `.old` = the live token and a newline, or a `.old` no read can open (a folder),
        gets no delete line on YES and no way back on NO."""
        for why in ('the live token and a newline', 'a folder'):
            for ready in (True, False):
                with self.subTest(why, ready=ready):
                    h = rotated(self)
                    os.remove(h.old)
                    if why == 'a folder':
                        os.mkdir(h.old, 0o700)
                    else:
                        h.write(h.old, NEW + '\n', 0o600)
                    if not ready:
                        h.tap(ready=False)
                    r = h.restart()
                    self.assertEqual(r.returncode, 0 if ready else 3, say(r))
                    self.assertIn('YES' if ready else 'NO: ', r.stdout)
                    self.assertNotIn(DELETE, r.stdout)
                    self.assertNotIn(WAY_BACK, r.stdout)

    def test_a_compare_that_fails_before_it_compares_prints_no_delete_line(self):
        """G1: a python3 that exits 1 before it compares (Python's exit for an uncaught exception) is not "another
        token": `.old` = the live token gets no delete line on YES and no way back on NO. The control: the real compare
        and a `.old` of another token prints the delete line on YES and the way back on NO."""
        for fails in (True, False):
            for ready in (True, False):
                with self.subTest(compare_fails=fails, ready=ready):
                    h = rotated(self)
                    if fails:
                        os.remove(h.old)
                        h.write(h.old, NEW, 0o600)
                        h.compare_fails()
                    if not ready:
                        h.tap(ready=False)
                    r = h.restart()
                    self.assertEqual(r.returncode, 0 if ready else 3, say(r))
                    self.assertIn('YES' if ready else 'NO: ', r.stdout)
                    if ready:
                        (self.assertNotIn if fails else self.assertIn)(DELETE, r.stdout)
                    else:
                        (self.assertNotIn if fails else self.assertIn)(WAY_BACK, r.stdout)

    def test_yes_after_the_way_back_prints_no_delete_line(self):
        h = rotated(self)
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        os.rename(h.old, h.live)                   # the way back
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        self.assertEqual(len(h.restarts()), 2)
        self.assertIn('it runs the token on disk', r.stdout)
        self.assertNotIn(DELETE, r.stdout)
        self.assertEqual(h.bytes(h.live), OLD.encode())

    def test_a_plain_restart_with_no_old_file_prints_no_delete_line(self):
        h = Host(self)
        h.write(h.live + '.tmp', OLD, 0o600)
        os.rename(h.live + '.tmp', h.live)
        r = h.restart()
        self.assertEqual(r.returncode, 0, say(r))
        self.assertEqual(len(h.restarts()), 1)
        self.assertNotIn(DELETE, r.stdout)
        self.assertNotIn(WAY_BACK, r.stdout)

    def test_no_by_the_ready_timeout_names_its_cause_and_the_way_back_with_its_condition(self):
        h = rotated(self)
        h.tap(ready=False)
        r = h.restart()
        self.assertEqual(r.returncode, 3, say(r))
        self.assertIn('not READY within', r.stdout)
        self.assertIn('the new token may be refused by GitHub, or GitHub is slow', r.stdout)
        self.assertIn(WAY_BACK + ': `mv -f %s %s` (the rename sets the change time), then '
                      '`~/build/bin/runner-token restart`. The OLD token then runs again: do not delete it.'
                      % (h.old, h.live), r.stdout)
        self.assertNotIn(DELETE, r.stdout)


if __name__ == '__main__':
    unittest.main()
