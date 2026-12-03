"""linux-docker/bin/runner-token's COMMON START and `rotate` (the token-rotation plan, rev 5: "The change" and "TDD").

- THE COMMON START, both verbs, in this order: pool-image.sh's lock (pool-image.lock, fd 8, flock -n; held: exit 4,
  nothing read) and its pid written into it; a window journal refuses; runner-facts.sh sourced and the jq checked
  (tested_jq: "jq <version> is not tested"); THE NAMES: config.toml's token env and [[scaleset]] names must be
  host.conf's TOKEN_ENV, TOKEN_FILE (runner-start's own rule) and MAIN_SET/SMALL_SET, and the live token file must be
  there.
- `rotate` reads the token from stdin only (never argv, env or a shell variable: the leak cell runs it under `bash -x`)
  into `<file>_next` (O_EXCL, 0600), strips at most one trailing newline, and refuses unless it is 20-255 of
  [A-Za-z0-9_] or is not the live token already. A refusal leaves the live file's inode and ctime as they were and no
  `_next`. A `_next` already there, a live file not RS_USER's and a `.old` already there (each state with its own exit,
  none with the way back) refuse first.
- It VALIDATES BEFORE ANY SWAP: a temp copy of config.toml whose every `token = "env:<TOKEN_ENV>"` line (whole line)
  names `<TOKEN_ENV>_NEXT` (runner-start reads that env from `<file>_next`), `runner-start validate` with it, the class
  by `validate-class`: only PASS installs; API-ONLY is tried 3 times; a refusal shows the verdict and runscaler's
  `  ✗ ` line only. On PASS: `ln -f live live.old`, `mv -f _next live` (the rename sets the ctime `restart` reads),
  and the ctime after it must not be before the clock read before it, else it refuses with the way back.
- SIGKILL at each step leaves the live file the old token or the validated new one, never absent, never unvalidated;
  the cell then follows each printed fix until a rotate installs.
Every cell runs the real scripts (support.Pool's production run, tests/hetzner/tokenlib.py's taps) in a throwaway
container, as RS_USER. Named for its CI part, test_token_*.py (.github/workflows/release-check.yml).
"""
import fcntl
import json
import os
import re
import signal
import time
import unittest

from tests.hetzner.support import REPO, needs_container
from tests.hetzner.tokenlib import Host, NEW, OLD, WAY_BACK, mode

API = '  ✗ scaleset[0] "linux-ci-main" GitHub API: failed to create new actions service request: 401 Unauthorized\n'
HINT = '    Check that your token has the correct scopes (admin:org or repo)\n'
API_OUT = {'rc': 1, 'out': API + HINT + 'Error: validation failed\n'}
PASS_OUT = {'rc': 0, 'out': '  ✓ scaleset[0] "linux-ci-main"\n  ✓ Docker connectivity\n\nAll checks passed.\n'}
CONFIG_OUT = {'rc': 1, 'out': '  ✗ config: unknown key "runner-imag" in [[scaleset]]\nError: validation failed\n'}


def validates(h):
    """The validate calls runscaler got (the pool substitute's log)."""
    return [c for c in h.calls('runner') if c['argv'][:1] == ['validate']]


def unchanged(test, h, before, r):
    """A refusal: the live file's bytes, inode and ctime as BEFORE, no `_next` and no `.old`."""
    test.assertEqual((h.bytes(h.live), h.stamp()), before, r.stdout + r.stderr)
    test.assertFalse(os.path.lexists(h.next), r.stdout)
    test.assertFalse(os.path.lexists(h.old), r.stdout)


def snap(h):
    return (h.bytes(h.live), h.stamp())


@needs_container
class CommonStart(unittest.TestCase):
    def test_a_held_lock_refuses_with_exit_4_and_reads_nothing(self):
        """The lock pool-image.sh and an install take, held: exit 4 "try later", stdin not read, no file written, no
        systemd or /healthz read, for both verbs. The control (the lock free): a rotate installs."""
        h = Host(self)
        b = snap(h)
        release = h.hold_lock()
        r = h.rotate()
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn('an image change or an install runs', r.stdout)
        unchanged(self, h, b, r)
        self.assertEqual(validates(h), [])
        r = h.restart()
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertEqual((h.lines('systemctl'), h.calls('curl')), ([], []))
        release()
        r = h.rotate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(h.bytes(h.live), NEW.encode())

    def test_the_lock_file_holds_runner_token_s_pid_after_the_start(self):
        h = Host(self)
        r, pid = h.token('rotate', stdin=NEW)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(h.read(os.path.join(h.R, 'pool-image.lock')), '%d\n' % pid)

    def test_an_untested_jq_refuses_and_reads_nothing(self):
        h = Host(self)
        b = snap(h)
        h.jq_version('jq-1.5')
        for verb in ('rotate', 'restart'):
            with self.subTest(verb):
                r = h.token(verb, stdin=NEW)[0]
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('jq jq-1.5 is not tested', r.stdout)
                unchanged(self, h, b, r)
                self.assertEqual((h.lines('systemctl'), h.calls('curl'), validates(h)), ([], [], []))

    def test_a_window_journal_refuses(self):
        h = Host(self)
        b = snap(h)
        os.makedirs(Host.STATE, mode=0o700, exist_ok=True)
        h.write(os.path.join(Host.STATE, 'window'), 'window 20261203120000-1\n', 0o600)
        for verb in ('rotate', 'restart'):
            with self.subTest(verb):
                r = h.token(verb, stdin=NEW)[0]
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('a window journal is there', r.stdout)
                unchanged(self, h, b, r)
                self.assertEqual((h.lines('systemctl'), validates(h)), ([], []))

    def test_host_conf_names_that_disagree_with_config_toml_refuse(self):
        """TOKEN_FILE, TOKEN_ENV or a set name of host.conf that config.toml does not name: refused before anything is
        read from stdin or validated."""
        for key, value in (('TOKEN_FILE', 'token-other'), ('TOKEN_ENV', 'RUNNER_TOKEN_OTHER'),
                           ('MAIN_SET', 'linux-ci-other'), ('SMALL_SET', 'linux-ci-tiny')):
            with self.subTest(key):
                h = Host(self)
                b = snap(h)
                conf = h.read(h.path('host.conf'))
                h.write(h.path('host.conf'), re.sub(r'(?m)^%s=.*$' % key, '%s=%s' % (key, value), conf), 0o644)
                r = h.rotate()
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('REFUSE', r.stdout)
                self.assertIn(key, r.stdout)
                unchanged(self, h, b, r)
                self.assertEqual(validates(h), [])

    def test_sets_that_name_two_token_envs_refuse(self):
        h = Host(self)
        cfg = h.config()
        h.write(h.rpath('config.toml'), cfg.replace('token = "env:RUNNER_TOKEN_OWNER"', 'token = "env:RUNNER_TOKEN_B"', 1),
                0o600)
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('the sets do not all name one token env', r.stdout)

    def test_a_live_token_file_that_is_absent_refuses(self):
        h = Host(self)
        os.remove(h.live)
        for verb in ('rotate', 'restart'):
            with self.subTest(verb):
                r = h.token(verb, stdin=NEW)[0]
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('no token file', r.stdout)
                self.assertFalse(os.path.lexists(h.next))
                self.assertFalse(os.path.lexists(h.live))

    def test_another_user_than_rs_user_refuses(self):
        h = Host(self)
        b = snap(h)
        conf = h.read(h.path('host.conf'))
        h.write(h.path('host.conf'), conf.replace('\nRS_USER=root\n', '\nRS_USER=ci-rs\n'), 0o644)
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('run me as ci-rs', r.stdout)
        unchanged(self, h, b, r)

    def test_a_usage_error_exits_2(self):
        h = Host(self)
        for args in ((), ('rotate', 'x'), ('rotat',), ('restart', '--now')):
            with self.subTest(args):
                r = h.token(*args)[0]
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn('usage: runner-token rotate|restart', r.stdout + r.stderr)


@needs_container
class Input(unittest.TestCase):
    def test_a_token_that_is_not_20_to_255_word_bytes_refuses_and_changes_nothing(self):
        h = Host(self)
        b = snap(h)
        bad = {'empty': '', 'a newline only': '\n', 'a CR inside': NEW[:15] + '\r' + NEW[15:] + '\n',
               'a CR at its end': NEW + '\r\n', 'a space': NEW[:10] + ' ' + NEW[10:] + '\n',
               'a dash': NEW + '-x\n', '256 bytes': 'a' * 256, '256 bytes and a newline': 'a' * 256 + '\n',
               '10000 bytes': 'a' * 10000, 'two newlines': NEW + '\n\n', 'a newline inside': NEW + '\nx',
               '19 bytes': 'a' * 19 + '\n', 'a NUL': NEW + '\0\n', 'UTF-8': NEW + 'é\n'}
        for why, text in bad.items():
            with self.subTest(why):
                r = h.rotate(text)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('the token on stdin is not 20 to 255 letters, digits and _', r.stdout)
                unchanged(self, h, b, r)
        self.assertEqual(validates(h), [])

    def test_one_trailing_newline_or_none_is_accepted_and_the_file_holds_the_token_alone(self):
        for why, text, want in (('a newline', NEW + '\n', NEW), ('none', NEW, NEW),
                                ('255 bytes and a newline', 'b' * 255 + '\n', 'b' * 255), ('20 bytes', 'c' * 20, 'c' * 20)):
            with self.subTest(why):
                h = Host(self)
                ino = h.stamp()[0]
                r = h.rotate(text)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn('NEW TOKEN WRITTEN AND VALID', r.stdout)
                self.assertEqual(h.bytes(h.live), want.encode())
                self.assertEqual(mode(h.live), 0o600)
                self.assertEqual(h.bytes(h.old), OLD.encode())
                self.assertEqual(os.stat(h.old).st_ino, ino, 'the old inode is .old, by a link')
                self.assertFalse(os.path.lexists(h.next))

    def test_a_live_file_with_trailing_newlines_and_the_same_token_refuses_already(self):
        """F1: runner-start loads the token as `$(cat FILE)`, so its trailing newlines are no part of it: a live file of
        OLD and one or two newlines, and OLD pasted, is the same token (no validate, no install)."""
        for why, live in (('one newline', OLD + '\n'), ('two newlines', OLD + '\n\n')):
            with self.subTest(why):
                h = Host(self)
                h.write(h.live, live, 0o600)
                b = snap(h)
                r = h.rotate(OLD + '\n')
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('already this token', r.stdout)
                unchanged(self, h, b, r)
                self.assertEqual(validates(h), [])

    def test_a_compare_that_fails_before_it_compares_is_never_another_token(self):
        """G1: Python exits 1 for an uncaught exception too, so only the compare itself may say "another token": a
        python3 that exits 1 before it compares (the pasted token = the live one) refuses, no validate, no swap, no
        `_next`. The control: the real compare and a new token installs."""
        h = Host(self)
        b = snap(h)
        h.compare_fails()
        r = h.rotate(OLD + '\n')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('cannot be read', r.stdout)
        unchanged(self, h, b, r)
        self.assertEqual(validates(h), [])
        os.remove(h.path('stubs', 'python3'))
        r = h.rotate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(h.bytes(h.live), NEW.encode())

    def test_the_same_token_refuses_already_and_writes_nothing(self):
        h = Host(self)
        b = snap(h)
        r = h.rotate(OLD + '\n')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('already this token', r.stdout)
        unchanged(self, h, b, r)
        self.assertEqual(validates(h), [])


@needs_container
class Leftovers(unittest.TestCase):
    def test_a_next_file_refuses_naming_its_removal(self):
        h = Host(self)
        h.write(h.next, 'x', 0o600)
        b = snap(h)
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('`rm %s`' % h.next, r.stdout)
        self.assertEqual(snap(h), b)
        self.assertEqual(h.bytes(h.next), b'x')

    def test_a_next_file_made_during_the_run_is_never_written_over(self):
        """`_next` made by another process after the step-1 check (here: while rotate reads the live file's owner):
        the write refuses (O_EXCL) and leaves that file as it is."""
        h = Host(self)
        h.write(h.path('stubs', 'stat'), '#!/bin/bash\nif [ "$*" = "-c %%u -- %s" ]; then printf x > %s; fi\n'
                'exec /usr/bin/stat "$@"\n' % (h.live, h.next), 0o755)
        b = snap(h)
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('cannot write %s' % h.next, r.stdout)
        self.assertEqual(h.bytes(h.next), b'x')
        self.assertEqual(snap(h), b)
        self.assertEqual(validates(h), [])

    def test_a_write_that_fails_midway_leaves_no_next_file(self):
        """F7: `_next` is this run's from its creation: a write that fails after some bytes (here head writes 5, then
        exits 1) refuses and removes it, so the next rotate is not blocked. (A `_next` that was there before the run, or
        was made by another process before the write, is never removed: the two cells above.)"""
        h = Host(self)
        b = snap(h)
        h.write(h.path('stubs', 'head'), '#!/bin/bash\nif [ "$*" = "-c 257" ]; then /usr/bin/head -c 5; exit 1; fi\n'
                'exec /usr/bin/head "$@"\n', 0o755)
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('cannot write %s' % h.next, r.stdout)
        unchanged(self, h, b, r)
        self.assertEqual(validates(h), [])
        os.remove(h.path('stubs', 'head'))       # the control: the next rotate installs
        r = h.rotate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(h.bytes(h.live), NEW.encode())

    def test_an_old_file_of_the_live_token_names_rm_old_and_no_way_back(self):
        """`.old` the same inode as the live file (a cut between `ln` and `mv`), or the same bytes: "nothing to go back
        to: rm .old"; no way back is offered (`mv -f .old live` fails on one inode: measured)."""
        for why in ('one inode', 'the same bytes', 'the same token and a newline'):
            with self.subTest(why):
                h = Host(self)
                if why == 'one inode':
                    os.link(h.live, h.old)
                else:
                    h.write(h.old, OLD + ('\n' if 'newline' in why else ''), 0o600)
                b = snap(h)
                r = h.rotate()
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('nothing to go back to: `rm %s`, then rotate again' % h.old, r.stdout)
                self.assertNotIn(WAY_BACK, r.stdout)
                self.assertNotIn('mv -f', r.stdout)
                self.assertEqual(snap(h), b)
                self.assertFalse(os.path.lexists(h.next))

    def test_an_old_file_of_another_token_names_both_exits_and_no_way_back(self):
        h = Host(self)
        h.write(h.old, 'decoytoken_' + 'q' * 30, 0o600)
        b = snap(h)
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('a rotate is not finished', r.stdout)
        self.assertIn('If the old token still exists on GitHub: run `~/build/bin/runner-token restart`', r.stdout)
        self.assertIn('If you already deleted the old token on GitHub: `rm %s`' % h.old, r.stdout)
        self.assertNotIn(WAY_BACK, r.stdout)
        self.assertNotIn('mv -f', r.stdout)
        self.assertEqual(snap(h), b)

    def test_a_live_file_of_another_user_refuses_with_the_fix_as_root(self):
        h = Host(self)
        os.chown(h.live, 1234, 1234)
        b = snap(h)
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('as root: `chown root: %s`' % h.live, r.stdout)
        self.assertEqual(snap(h), b)
        self.assertFalse(os.path.lexists(h.next))
        os.chown(h.live, 0, 0)                     # the control: RS_USER's own file
        r = h.rotate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


@needs_container
class Verdict(unittest.TestCase):
    def test_three_api_only_answers_install_nothing(self):
        h = Host(self)
        b = snap(h)
        h.runner = {'seq': [API_OUT, API_OUT, API_OUT, PASS_OUT]}
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('GitHub did not accept the new token, or did not answer: nothing changed', r.stdout)
        self.assertIn(API.rstrip('\n'), r.stdout)
        self.assertNotIn(HINT.strip(), r.stdout, 'only the verdict and the ✗ line')
        self.assertEqual(len(validates(h)), 3)
        unchanged(self, h, b, r)

    def test_api_only_twice_then_pass_installs(self):
        h = Host(self)
        h.runner = {'seq': [API_OUT, API_OUT, PASS_OUT]}
        r = h.rotate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(validates(h)), 3)
        self.assertEqual(h.bytes(h.live), NEW.encode())

    def test_a_non_api_answer_says_the_token_was_not_tested(self):
        for why in ('a config check', 'a runner-start REFUSE'):
            with self.subTest(why):
                h = Host(self)
                b = snap(h)
                if why == 'a config check':
                    h.runner = CONFIG_OUT
                    line = CONFIG_OUT['out'].split('\n')[0]
                else:
                    h.curl['registry_rc'] = 7
                    line = 'runner-start: REFUSE the local registry does not answer'
                r = h.rotate()
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('the token was NOT tested: ' + line, r.stdout)
                unchanged(self, h, b, r)

    def test_unknown_and_a_classifier_that_fails_or_says_nothing_refuse(self):
        for why, cls in (('UNKNOWN', None), ('exit 2 that prints PASS', {'rc': 2, 'out': 'PASS\n'}),
                         ('an empty class', {'rc': 0, 'out': ''})):
            with self.subTest(why):
                h = Host(self)
                b = snap(h)
                if cls is None:
                    h.runner = {'rc': 0, 'out': '  ✓ Docker connectivity\n'}
                else:
                    h.tap(**{'class': cls})
                r = h.rotate()
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('REFUSE', r.stdout)
                self.assertNotIn('NEW TOKEN WRITTEN', r.stdout)
                unchanged(self, h, b, r)

    def test_a_refusal_removes_its_temp_files(self):
        h = Host(self)
        h.write(os.path.join(h.R, "pool-image.lock"), "", 0o600)
        before = sorted(os.listdir(h.R)), sorted(os.listdir(h.path("tmp")))
        h.runner = CONFIG_OUT
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual((sorted(os.listdir(h.R)), sorted(os.listdir(h.path('tmp')))), before)


@needs_container
class TempConfig(unittest.TestCase):
    def test_every_set_s_token_line_names_the_next_env_and_config_toml_stays(self):
        h = Host(self)
        cfg = h.bytes(h.rpath('config.toml'))
        r = h.rotate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        v = h.read(h.path('logs', 'validated-1.toml'))
        self.assertEqual(re.findall(r'(?m)^token = .*$', v), ['token = "env:RUNNER_TOKEN_OWNER_NEXT"'] * 2)
        self.assertEqual(v.replace('RUNNER_TOKEN_OWNER_NEXT', 'RUNNER_TOKEN_OWNER').encode(), cfg)
        self.assertEqual(h.bytes(h.rpath('config.toml')), cfg)
        self.assertEqual(validates(h)[0]['tokens'], ['RUNNER_TOKEN_OWNER_NEXT'])

    def test_validate_passes_only_on_the_new_token_under_the_next_env(self):
        """F10: the validate substitute answers PASS only when the value runner-start loaded under
        <TOKEN_ENV>_NEXT is the token the cell pasted (compared in its memory, by sha256, never logged): a rotate of NEW
        installs; the same rotate while the substitute expects OLD there (what a rotate that validates the live file
        would hand it) is refused and changes nothing."""
        h = Host(self)
        r = h.rotate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(h.lines('next'), ['match'])
        h = Host(self)
        b = snap(h)
        h.expect_next(OLD)
        r = h.token('rotate', stdin=NEW + '\n')[0]
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('GitHub did not accept the new token', r.stdout)
        unchanged(self, h, b, r)
        self.assertEqual(h.lines('next'), ['other'] * 3)

    def test_a_line_that_names_a_longer_env_is_not_touched(self):
        """TOKEN_ENV RUNNER_TOKEN_X; a comment line naming RUNNER_TOKEN_XY stays as it is (a whole-line match)."""
        h = Host(self, conf={'TOKEN_ENV': 'RUNNER_TOKEN_X', 'TOKEN_FILE': 'token-x'})
        h.write(h.live, OLD, 0o600)
        with open(h.rpath('config.toml'), 'a') as f:
            f.write('# token = "env:RUNNER_TOKEN_XY"\n')
        r = h.rotate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        v = h.read(h.path('logs', 'validated-1.toml'))
        self.assertEqual(re.findall(r'(?m)^token = .*$', v), ['token = "env:RUNNER_TOKEN_X_NEXT"'] * 2)
        self.assertIn('\n# token = "env:RUNNER_TOKEN_XY"\n', v)
        self.assertEqual(h.bytes(os.path.join(h.R, 'token-x')), NEW.encode())


@needs_container
class Leak(unittest.TestCase):
    def test_the_token_is_in_no_output_and_no_log_under_bash_x(self):
        """rotate and restart under `bash -x`: neither token appears in stdout, stderr or any stub log."""
        h = Host(self)
        r1 = h.rotate(x=True)
        self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
        self.assertIn('+ ', r1.stderr, 'the trace ran')
        r2 = h.restart(x=True)
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        text = r1.stdout + r1.stderr + r2.stdout + r2.stderr
        for d, _, names in os.walk(h.path('logs')):
            for n in names:
                with open(os.path.join(d, n), errors='replace') as f:
                    text += f.read()
        for t in (NEW, OLD):
            self.assertEqual(text.count(t), 0)


@needs_container
class LeakInRefusal(unittest.TestCase):
    def test_a_validate_line_that_holds_the_token_is_never_shown_traced_or_logged(self):
        """F6: a refusal shows runscaler's first `  ✗ ` line or runner-start's REFUSE line; one that holds the new token
        (or the live one) is dropped before it reaches a shell variable: under `bash -x`, neither token is in stdout,
        stderr (the trace) or any log, and the refusal still says what was refused."""
        for why, out, cls, text in (
                ('an API-ONLY line', '  ✗ scaleset[0] "linux-ci-main" GitHub API: token %s: 401 Unauthorized\n'
                 'Error: validation failed\n', None, 'GitHub did not accept the new token'),
                ('a REFUSE line', 'runner-start: REFUSE the token %s is refused\n', 'NON-API\n', 'the token was NOT tested'),
                ('a REFUSE line of the live token', 'runner-start: REFUSE the token %s is refused\n', 'NON-API\n',
                 'the token was NOT tested')):
            with self.subTest(why):
                h = Host(self)
                b = snap(h)
                h.runner = {'rc': 1, 'out': out % (OLD if 'live' in why else NEW)}
                if cls:
                    h.tap(**{'class': {'rc': 0, 'out': cls}})
                r = h.rotate(x=True)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn(text, r.stdout)
                self.assertIn('+ ', r.stderr, 'the trace ran')
                unchanged(self, h, b, r)
                seen = r.stdout + r.stderr
                for d, _, names in os.walk(h.path('logs')):
                    for n in names:
                        with open(os.path.join(d, n), errors='replace') as f:
                            seen += f.read()
                for t in (NEW, OLD):
                    self.assertEqual(seen.count(t), 0, t)

    def test_an_empty_line_in_the_live_file_hides_no_validate_line(self):
        """G6: the live file's empty line (OLD and two newlines, a shape runner-start loads as OLD) is no pattern: the
        filter would drop every line with it. Under `bash -x`: an API `  ✗ ` line that holds no token is shown; the
        validate line that holds OLD is not, and OLD is in no output, trace or log. The control: a `  ✗ ` line that
        holds OLD is not shown. And a pattern file the filter cannot read shows nothing (here a grep that fails on the
        live file's read: a plain live file, a `  ✗ ` line that holds OLD)."""
        for why, out, shown in (
                ('a ✗ line with no token', API + 'Error: the token %s was refused\n' % OLD, True),
                ('a ✗ line that holds the live token', API.replace('401', OLD + ' 401') + 'Error: validation failed\n',
                 False),
                ('the live file cannot be read by the filter', API.replace('401', OLD + ' 401'), False)):
            with self.subTest(why):
                h = Host(self)
                if 'cannot be read' in why:
                    h.write(h.path('stubs', 'grep'), '#!/bin/bash\nif [ "$*" = "-v ^$ -- %s" ]; then exit 2; fi\n'
                            'exec /usr/bin/grep "$@"\n' % h.live, 0o755)
                else:
                    h.write(h.live, OLD + '\n\n', 0o600)
                b = snap(h)
                h.runner = {'rc': 1, 'out': out}
                r = h.rotate(x=True)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('GitHub did not accept the new token', r.stdout)
                self.assertIn('+ ', r.stderr, 'the trace ran')
                unchanged(self, h, b, r)
                (self.assertIn if shown else self.assertNotIn)('  ✗ scaleset[0]', r.stdout)
                seen = r.stdout + r.stderr
                for d, _, names in os.walk(h.path('logs')):
                    for n in names:
                        with open(os.path.join(d, n), errors='replace') as f:
                            seen += f.read()
                for t in (NEW, OLD):
                    self.assertEqual(seen.count(t), 0, t)

    def test_a_pattern_read_that_dies_or_fails_shows_no_validate_line(self):
        """H3: the filter's two pattern files (`_next` and the live file, their empty lines dropped) are written first;
        a pattern read that dies, fails or gives nothing shows no validate line (the verdict only): an empty pattern
        stream would pass every line. Each row, under `bash -x`, a `grep` that acts on its `-v ^$ -- FILE` read only:
        it dies with no output (and so does a subshell of runner-token that ran it), it writes part of a pattern and
        fails (exit 2), or it ends 1 with no output; the `  ✗ ` line holds that file's token: the refusal is shown,
        the `  ✗ ` line is not, neither token is in any output, trace or log, the live file and `.old` are as they
        were, no `_next`. The control: the same grep for a file no read names: the `  ✗ ` line with no token is shown,
        the line that holds OLD is not."""
        live_line = API.replace('401', OLD + ' 401') + 'Error: validation failed\n'
        for why, which, how, out, shown in (
                ('the live pattern read dies', 'live', 'dies', live_line, False),
                ('the _next pattern read dies', 'next', 'dies', API.replace('401', NEW + ' 401'), False),
                ('the live pattern read fails after a part', 'live', 'partial', live_line, False),
                ('the live pattern read gives nothing', 'live', 'none', live_line, False),
                ('control: no pattern read fails', 'none', 'dies', API + 'Error: the token %s was refused\n' % OLD,
                 True)):
            with self.subTest(why):
                h = Host(self)
                f = {'live': h.live, 'next': h.next, 'none': h.live + '.nothing'}[which]
                stub = GREP_PATTERN_READ.replace('@FILE@', repr(f)).replace('@HOW@', repr(how))
                h.write(h.path('stubs', 'grep'), stub, 0o755)
                b = snap(h)
                h.runner = {'rc': 1, 'out': out}
                r = h.rotate(x=True)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('GitHub did not accept the new token', r.stdout)
                self.assertIn('+ ', r.stderr, 'the trace ran')
                unchanged(self, h, b, r)
                (self.assertIn if shown else self.assertNotIn)('  ✗ scaleset[0]', r.stdout)
                seen = r.stdout + r.stderr
                for d, _, names in os.walk(h.path('logs')):
                    for n in names:
                        with open(os.path.join(d, n), errors='replace') as fh:
                            seen += fh.read()
                for t in (NEW, OLD):
                    self.assertEqual(seen.count(t), 0, t)


GREP_PATTERN_READ = r'''#!/usr/bin/python3 -I
# grep, for H3's cell: on `grep -v ^$ -- FILE` (the filter's pattern read of FILE) it acts by HOW; else the real grep
import os, signal, sys
a = sys.argv[1:]
if a == ['-v', '^$', '--', @FILE@]:
    how = @HOW@
    if how == 'dies':      # no output; a subshell of runner-token that ran it (not runner-token itself) dies with it
        if os.getppid() != os.getsid(0):
            os.kill(os.getppid(), signal.SIGKILL)
        sys.exit(137)
    if how == 'partial':   # part of a pattern, then a read error
        sys.stdout.write('partial\n')
        sys.exit(2)
    sys.exit(1)            # `none`: no line selected, no output
os.execv('/usr/bin/grep', ['grep'] + a)
'''


def lock_free(h):
    """pool-image.lock can be taken now (a new open, flock -n): no process holds it."""
    fd = os.open(os.path.join(h.R, 'pool-image.lock'), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


def alive(pid):
    try:
        with open('/proc/%d/stat' % pid) as f:
            return f.read().split(') ', 1)[1][0] != 'Z'
    except (OSError, IndexError):
        return False


@needs_container
class ValidateLimit(unittest.TestCase):
    def hang_pids(self, h):
        return [int(x) for x in (h.read(h.path('logs', 'hang.pid')) or '').split()]

    def test_a_validate_that_hangs_is_ended_within_its_limit_and_refused(self):
        """F8: each validate runs under `timeout -k 10 LIMIT` (RUNNER_TOKEN_VALIDATE_LIMIT, default 300 s): one that
        hangs and ignores SIGTERM (here the direct child of timeout: runscaler, after runner-start's exec) is killed, the
        rotate refuses within LIMIT + 10 s and a margin, nothing changed, the validate is gone and the lock is free.
        On Ubuntu 26.04, timeout (uutils) signals only its direct child, not its process group, so a TERM-ignoring
        grandchild may outlive the refusal; this cell does not cover one (runner-token's LIMITS)."""
        h = Host(self)
        b = snap(h)
        h.runner = {'hang': True, 'rc': 0, 'out': PASS_OUT['out']}
        t0 = time.monotonic()
        r = h.rotate(env={'RUNNER_TOKEN_VALIDATE_LIMIT': '2'})
        took = time.monotonic() - t0
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('validate did not end within 2 s', r.stdout)
        self.assertLess(took, 40, 'bounded: 2 s, then 10 s to the KILL')
        unchanged(self, h, b, r)
        pids = self.hang_pids(h)
        self.assertEqual(len(pids), 1, 'the validate hung once, and was not tried again')
        self.assertFalse(alive(pids[0]), 'the validate that hung is gone')
        self.assertTrue(lock_free(h))

    def test_a_validate_that_hangs_does_not_keep_the_lock_when_runner_token_alone_is_killed(self):
        """F8: the validate gets no fd 8: runner-token SIGKILLed alone (not its group) while the validate hangs, the lock
        is free at once, while that validate still runs (the control that the kill came during it)."""
        h = Host(self)
        h.runner = {'hang': True, 'rc': 0, 'out': PASS_OUT['out']}
        seen = []

        def kill_parent(pid):
            end = time.monotonic() + 60
            while not self.hang_pids(h) and time.monotonic() < end:
                time.sleep(0.05)
            seen.extend(self.hang_pids(h))
            os.kill(pid, signal.SIGKILL)
        r = h.token('rotate', stdin=NEW + '\n', during=kill_parent)[0]
        self.assertEqual(r.returncode, -9, r.stdout + r.stderr)
        self.assertEqual(len(seen), 1, 'the kill came while the validate hung')
        try:
            self.assertTrue(alive(seen[0]), 'the validate still runs')
            self.assertTrue(lock_free(h), 'a validate that outlives runner-token holds the lock')
        finally:
            os.kill(seen[0], signal.SIGKILL)

    def test_a_limit_that_is_not_1_to_9999_is_a_usage_error(self):
        h = Host(self)
        for v in ('0', '0000', 'x', '10000', '-5'):
            with self.subTest(v):
                r = h.rotate(env={'RUNNER_TOKEN_VALIDATE_LIMIT': v})
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertEqual(validates(h), [])


# THE KILLS: (command, when, Nth call, text in its arguments, after the rename?) -> each step of rotate. Only a kill
# after the rename (`mv`) may leave the new token in the live file; at every step before it, only the old one (F13)
KILLS = [('head', 'after', 1, '257', False), ('truncate', 'after', 1, '', False),
         ('python3', 'after', 1, '_next', False),   # same_token: the "already this token" compare
         ('sed', 'after', 1, '_NEXT', False), ('runner-start', 'before', 1, 'validate', False),
         ('runner-start', 'after', 1, 'validate', False), ('validate-class', 'after', 1, '', False),
         ('sync', 'after', 1, '', False), ('ln', 'before', 1, '', False), ('ln', 'after', 1, '', False),
         ('mv', 'before', 1, '', False), ('mv', 'after', 1, '', True), ('stat', 'after', 1, '%Z', True)]


def follow(test, h):
    """Run rotate with NEW again, following each printed fix (an `rm` of the file it names), until it installs or says
    `already this token`; a refusal that repeats is a failure. Returns the outputs."""
    seen, outs = set(), []
    for _ in range(6):
        r = h.rotate()
        outs.append(r.stdout)
        if r.returncode == 0 or 'already this token' in r.stdout:
            return outs
        test.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        test.assertNotIn(r.stdout, seen, 'a refusal that repeats: %r' % outs)
        seen.add(r.stdout)
        m = re.search(r'`rm (\S+)`', r.stdout)
        test.assertIsNotNone(m, 'a refusal with no fix to follow: ' + r.stdout)
        test.assertIn(m.group(1), (h.next, h.old))
        os.remove(m.group(1))
    test.fail('no install after the fixes: %r' % outs)


@needs_container
class Kill(unittest.TestCase):
    def test_a_sigkill_at_each_step_leaves_the_old_or_the_validated_token_and_a_way_on(self):
        for name, when, n, text, renamed in KILLS:
            with self.subTest('%s %s' % (when, name)):
                h = Host(self)
                h.kill(name, when, n, text)
                r = h.rotate()
                self.assertEqual(r.returncode, -9, r.stdout + r.stderr)
                self.assertIn('kill %s %s %d' % (when, name, n), h.events())
                live = h.bytes(h.live)
                self.assertIn(live, (OLD.encode(), NEW.encode()) if renamed else (OLD.encode(),),
                              'the live file after a kill %s %s' % (when, name))
                h.unkill()
                outs = follow(self, h)
                self.assertEqual(h.bytes(h.live), NEW.encode(), outs)
                self.assertFalse(os.path.lexists(h.next), outs)


@needs_container
class Stamp(unittest.TestCase):
    def test_a_ctime_before_the_clock_read_before_the_rename_refuses_with_the_way_back(self):
        """The rename must stamp the live file (restart's AFTER): a %Z after the `mv` older than the second read just
        before it (a stubbed stat) refuses, exit 1, and prints the way back with its condition."""
        h = Host(self)
        h.stat_z(1000000000)
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('REFUSE', r.stdout)
        self.assertNotIn('NEW TOKEN WRITTEN', r.stdout)
        self.assertIn(WAY_BACK + ': `mv -f %s %s`' % (h.old, h.live), r.stdout)
        os.remove(h.path('stubs', 'stat'))         # the control: the real stat
        os.rename(h.old, h.live)
        r = h.rotate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class Release(unittest.TestCase):
    def test_the_readme_rotate_line_keeps_the_exit_of_ssh_after_unset_t(self):
        """F15: linux-docker/README.md's rotate line (zsh, on the operator's machine) ends with `unset t`, which must
        not hide a failed ssh or rotate: it prints that exit and the line ends with it. Run in zsh where there is one
        (the operator's macOS; the CI containers have none: skipped), with `ssh` a function that reads the token from
        stdin and exits 3 (and the control: 0)."""
        import shutil
        import subprocess
        with open(os.path.join(REPO, 'linux-docker', 'README.md')) as f:
            lines = [l.strip() for l in f if "~/build/bin/runner-token rotate'" in l]
        self.assertEqual(len(lines), 1, lines)
        zsh = shutil.which('zsh')
        if not zsh:
            self.skipTest('no zsh here (the line is zsh)')
        for rc in (3, 0):
            with self.subTest(ssh_exit=rc):
                body = 'ssh() { [ "$(cat)" = %s ] || return 9; return %d; }\n' % (NEW, rc)
                p = subprocess.run([zsh, '-f', '-c', body + lines[0].replace('<RS_USER>@<host>', 'u@h')],
                                   input=NEW + '\n', capture_output=True, text=True, timeout=60)
                self.assertEqual(p.returncode, rc, p.stdout + p.stderr)
                self.assertIn('exit %d' % rc, p.stdout)
                self.assertNotIn(NEW, p.stdout + p.stderr)

    def test_runner_token_is_an_executable_bash_file_of_the_tree(self):
        p = os.path.join(REPO, 'linux-docker', 'bin', 'runner-token')
        self.assertEqual(mode(p), 0o755)
        with open(p) as f:
            self.assertEqual(f.readline(), '#!/usr/bin/env bash\n')


if __name__ == '__main__':
    unittest.main()
