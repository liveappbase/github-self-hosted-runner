"""linux-docker/setup/d81-root (the D81 docker plan, C1): RS_USER renders the D81's one root change, its go-live and
its undo, `d81-root NEW_HOST_CONF CONFIG OUT_DIR [--apparmor PROFILE]`, into OUT_DIR/root-change.sh,
OUT_DIR/root-live.sh (D4: only the Docker set's name and label change; only over C4's host config) and
OUT_DIR/root-undo.sh (from the host config before C4, after C4 or after D4, and no other),
prints their sha256s and, for each, THE OPERATOR'S LINE: it refuses a script that is a symlink, a FIFO or over 1 MiB;
RS_USER reads it (bounded) into a fresh folder only root can write; the sha256 of THAT copy must be the one shown; the
line shows that copy, asks on the terminal, and runs that same copy only on `yes`.
- The render refuses, writing nothing: NEW_HOST_CONF with another RUN_USER or RS_USER; a DVTEST_USER that is RUN_USER,
  RS_USER or root, or an existing user of uid 0 or of RUN_USER's or RS_USER's uid (a WARN for a uid below 1000);
  a CONFIG that budget-check cannot count, or that is not NEW_HOST_CONF's (budget-check's agree); a pair that is not
  THE APPROVED CUTOVER (Cutover: the probe label, DVITEST=on, the reserve, split X), which --check reads back at C5;
  an AppArmor profile with an include from outside /etc/apparmor.d, or with a line the check cannot read as
  apparmor_parser does (a \\", a quote not closed on its line, a backslash in an include path).
- root-change.sh: refuses unless root and the host config is the one rendered from (or already the new one); then
  EVERY embedded file is unpacked into a root folder and checked by its sha256 BEFORE ANY CHANGE; (1) the new host
  config, byte for byte (a CR, no final newline too); (2) the dvtest user (0700 home, linger off) and its slice drop-in
  (budget-check's slice_text: one construction); (3) /etc/tmpfiles.d/ci-slots.conf, applied now; (4) random canaries,
  each written AS its user into a new file moved over the path (a symlink or a FIFO there is replaced, never followed
  or waited on), then checked to be that user's regular 0600 file, and the host marker (root, 0644), printing only
  their sha256s; (5) the reaper, its config (built at run time: the dvtest uid) and its four units, enabled; (6) with
  --apparmor, the profile, loaded.
- root-undo.sh: the host config back byte for byte; the files in /run/ci-slots removed AS RS_USER (root never walks a
  folder another user owns), then root removes the empty folder only when it is a folder and not a symlink; the
  canaries removed AS their users, the marker and the profile by root. A step that fails is reported and the later
  steps still run; the exit is 1 when any failed. dvtest, its slice and the reaper STAY.
- The render runs as RS_USER (never root), starts no program, and writes only OUT_DIR's three files.
Text cells and bash -n (portable); OperatorLineRun and RootRun EXECUTE the rendered lines and scripts as root
in a temporary root (paths outside the here-documents moved into it), with substitutes for runuser (setpriv to the
user's uid), id, useradd, loginctl, systemctl, systemd-tmpfiles and apparmor_parser: Linux as root only (the
container suite)."""
import contextlib
import hashlib
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

from tests.hetzner import dvtlib
from tests.hetzner.support import REPO
from tests.hetzner.test_budget_check import SMALL as BC_SMALL, SET as SET_TEMPLATE, TOP as TOP_TEMPLATE, split_x

SCRIPT = os.path.join(REPO, 'linux-docker', 'setup', 'd81-root')
LD = os.path.join(REPO, 'linux-docker')
# the D81's lanes (the T2 plan, steps 8c and 15): each set name with the label jobs dispatch to; today the pool is the
# small lane's set, and the cutover adds the small lane (SMALL) and moves the pool to an extra set
OLD = ('RUN_USER=ci-run\nRS_USER=ci-rs\nMAIN_SET=liveapp-linux-d81-gate\nMAIN_LABEL=liveapp-linux-gate\n'
       'SMALL_SET=liveapp-linux-d81-pool\nSMALL_LABEL=liveapp-linux\n')
PROBE = 'liveapp-linux-d81-docker-probe'     # C1's probe label: the Docker set's label and name (new label, new name)
# the small lane's dispatch label: a stand-in. The cutover pins the small lane's set name and takes its label from the
# host config's SMALL_LABEL (the public tree names no real one)
SMALL = 'test-lane-small'
NEW = ('RUN_USER=ci-run\nRS_USER=ci-rs\nMAIN_SET=liveapp-linux-d81-gate\nMAIN_LABEL=liveapp-linux-gate\n'
       'SMALL_SET=liveapp-linux-d81-small\nSMALL_LABEL=%s\n'
       'EXTRA1_SET=%s\nEXTRA1_LABEL=%s\nEXTRA1_DOCKER=yes\n' % (SMALL, PROBE, PROBE) +
       'EXTRA2_SET=liveapp-linux-d81-pool\nEXTRA2_LABEL=liveapp-linux\n'
             'HOST_RESERVE_MIB=16384\nDVITEST=on\nDVTEST_USER=dvtest\n')
# D4's go-live (PLAN D4; review r4, Codex P1): the Docker set's new label is a new set name; C1 renders that host config
# (NEW with only those two values changed) and root-live.sh puts it; the undo takes it back too
LIVE = ('liveapp-linux-d81-docker', 'liveapp-linux-docker')
NEW_LIVE = NEW.replace('EXTRA1_SET=%s\nEXTRA1_LABEL=%s\n' % (PROBE, PROBE), 'EXTRA1_SET=%s\nEXTRA1_LABEL=%s\n' % LIVE)
TMPFILES = 'd /run/ci-slots 2750 ci-rs dvtest -\nd /run/ci-slots/granted 0700 ci-rs ci-rs -\n'
UIDS = {'ci-run': 1300, 'ci-rs': 1400, 'dvtest': 1500}


# budget-check's split_x set -> (the D81's set name, its dispatch label), as 03 renders them (labels: self-hosted + it)
LANES = {'liveapp-linux-gate': ('liveapp-linux-d81-gate', 'liveapp-linux-gate'),
         'liveapp-linux-docker': (PROBE, PROBE),
         'liveapp-linux': ('liveapp-linux-d81-pool', 'liveapp-linux'),
         BC_SMALL: ('liveapp-linux-d81-small', SMALL)}


def probe_x(lanes=None, **kw):
    """PLAN 3.2's split X (budget-check's split_x) with the D81's set names and labels, the Docker set under C1's probe
    label; LANES: {split_x's set name: (name, label)} to change"""
    text = split_x(**kw)
    for base, (name, label) in LANES.items():
        name, label = (lanes or {}).get(base, (name, label))
        text = text.replace('name = "%s"\n' % base, 'name = "%s"\nlabels = ["self-hosted", "%s"]\n' % (name, label))
    return text


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


def heredocs(text):
    """each quoted here-document of TEXT: {delimiter: body}"""
    out = {}
    for m in re.finditer(r"<<'([A-Z0-9_]+)'\n", text):
        end = text.index('\n%s\n' % m.group(1), m.end() - 1)
        out[m.group(1)] = text[m.end():end + 1]
    return out


def strip_heredocs(text):
    for body in heredocs(text).values():
        text = text.replace(body, '')
    return text


class Render:
    def __init__(self, test, old=OLD, new=NEW, config=None, nproc=32, euid=1400, uids=None):
        self.test = test
        self.root = os.path.realpath(tempfile.mkdtemp(prefix='d81root-'))
        test.addCleanup(shutil.rmtree, self.root, True)
        self.write('etc/host.conf', old)
        self.write('new.conf', new)
        self.write('config.toml', probe_x() if config is None else config)
        self.out = os.path.join(self.root, 'out')
        os.mkdir(self.out)
        self.m = dvtlib.load(SCRIPT, 'd81_root')
        for name, value in (('HOST_CONF', os.path.join(self.root, 'etc/host.conf')), ('nproc', lambda: nproc),
                            ('euid', lambda: euid), ('uid_of', ({'ci-rs': 1400} if uids is None else uids).get)):
            p = mock.patch.object(self.m, name, value)
            p.start()
            test.addCleanup(p.stop)

    def write(self, rel, text):
        os.makedirs(os.path.dirname(os.path.join(self.root, rel)), exist_ok=True)
        with open(os.path.join(self.root, rel), 'wb') as f:
            f.write(text if isinstance(text, bytes) else text.encode())

    def run(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = self.m.main([os.path.join(self.root, 'new.conf'), os.path.join(self.root, 'config.toml'), self.out]
                             + list(extra))
        return rc, out.getvalue() + err.getvalue()

    def texts(self, *extra):
        rc, out = self.run(*extra)
        self.test.assertEqual(rc, 0, out)
        with open(os.path.join(self.out, 'root-change.sh'), 'rb') as f:
            change = f.read()
        with open(os.path.join(self.out, 'root-undo.sh'), 'rb') as f:
            undo = f.read()
        with open(os.path.join(self.out, 'root-live.sh'), 'rb') as f:
            live = f.read()
        self.test.assertIn('root-change.sh sha256 %s' % sha(change), out)
        self.test.assertIn('root-undo.sh sha256 %s' % sha(undo), out)
        self.test.assertIn('root-live.sh sha256 %s' % sha(live), out)
        self.output = out
        self.live = live.decode('utf-8', 'surrogateescape')
        return change.decode('utf-8', 'surrogateescape'), undo.decode('utf-8', 'surrogateescape')

    def check(self, cfg):
        """`d81-root --check` of CFG (written as installed.toml) against this render's /etc host config: (rc, output)"""
        self.write('installed.toml', cfg)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = self.m.main(['--check', os.path.join(self.root, 'installed.toml')])
        return rc, out.getvalue() + err.getvalue()


class Change(unittest.TestCase):
    def setUp(self):
        self.r = Render(self)
        self.change, self.undo = self.r.texts()

    def test_both_parse_as_bash(self):
        for name in ('root-change.sh', 'root-undo.sh'):
            p = subprocess.run(['bash', '-n', os.path.join(self.r.out, name)], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)

    def test_it_refuses_unless_root(self):
        for t in (self.change, self.undo):
            self.assertIn('[ "$(id -u)" = 0 ] || { echo "REFUSE run as root (the line d81-root printed): nothing '
                          'changed" >&2; exit 1; }\n', t)
            self.assertLess(t.index('[ "$(id -u)" = 0 ]'), t.index('<<'))
        self.assertTrue(self.change.startswith('#!/bin/bash\nset -euo pipefail\n'), self.change[:80])
        self.assertTrue(self.undo.startswith('#!/bin/bash\nset -uo pipefail\n'), self.undo[:80])

    def test_the_host_config_is_checked_then_replaced_byte_for_byte(self):
        self.assertIn('OLD=%s\nNEW=%s\n' % (sha(OLD), sha(NEW)), self.change)
        self.assertIn('case $(hc) in "$OLD"|"$NEW") ;; *) echo "REFUSE /etc/liveapp-ci/host.conf is not the one this '
                      'change was rendered from (sha256 $OLD): nothing changed" >&2; exit 1 ;; esac\n', self.change)
        self.assertIn(NEW, heredocs(self.change).values())
        self.assertIn('unpack HOST_CONF %s 0 ' % sha(NEW), self.change)
        self.assertIn('\nput /etc/liveapp-ci/host.conf 0644 HOST_CONF\n', self.change)
        self.assertLess(self.change.index('case $(hc) in'), self.change.index('useradd'))

    def test_every_embedded_file_is_checked_before_any_change(self):
        last = max(m.start() for m in re.finditer(r'^unpack ', self.change, re.M))
        pre, post = strip_heredocs(self.change[:last]), strip_heredocs(self.change[last:])
        for tok in ('useradd', 'loginctl', 'systemctl', 'systemd-tmpfiles', '\ncanary ', '\nmarker ', '\nput ',
                    'mkdir -p', 'chmod 0700', '/etc/dvt-reaper.conf'):
            self.assertNotIn(tok, pre, tok)
            self.assertIn(tok, post, tok)
        self.assertEqual(len(re.findall(r'^unpack ', self.change, re.M)), len(heredocs(self.change)))
        self.assertIn('W=$(mktemp -d /run/d81-root.XXXXXX)', pre)

    def test_the_dvtest_user_and_its_slice(self):
        self.assertIn('id -u dvtest > /dev/null 2>&1 || useradd --create-home --home-dir /home/dvtest --shell /bin/bash '
                      '--user-group dvtest\n', self.change)
        self.assertIn('chmod 0700 /home/dvtest\n', self.change)
        self.assertIn('loginctl disable-linger dvtest\n', self.change)
        self.assertNotIn('enable-linger', self.change)
        self.assertIn('[Slice]\nMemorySwapMax=0\nMemoryMax=49152M\nCPUQuota=3200%\n', heredocs(self.change).values())
        self.assertIn('\nput /etc/systemd/system/user-$U.slice.d/50-dvtest.conf 0644 SLICE\n', self.change)

    def test_the_slice_text_is_budget_check_s(self):
        bc = dvtlib.load(os.path.join(LD, 'bin', 'budget-check'), 'budget_check')
        self.assertIn(bc.slice_text(4, 12288, 32), heredocs(self.change).values())

    def test_the_tmpfiles_lines_exactly(self):
        self.assertIn(TMPFILES, heredocs(self.change).values())
        self.assertIn('\nput /etc/tmpfiles.d/ci-slots.conf 0644 TMPFILES\n', self.change)
        self.assertIn('systemd-tmpfiles --create /etc/tmpfiles.d/ci-slots.conf\n', self.change)

    def test_the_canaries_are_written_as_their_users_and_only_their_sha256_printed(self):
        for user, path in (('dvtest', '/home/dvtest/.wall-canary'), ('ci-run', '/home/ci-run/.wall-canary'),
                           ('ci-rs', '/home/ci-rs/.config/runner/.wall-canary')):
            self.assertIn('canary %s %s\n' % (user, path), self.change)
        self.assertIn('marker /etc/.wall-host-marker\n', self.change)
        self.assertIn('runuser -u "$1" -- sh -c \'umask 077; t=$(mktemp "$1.XXXXXX") && cat > "$t" && chmod 0600 "$t" '
                      '&& mv -fT -- "$t" "$1"\' sh "$2"', self.change)
        self.assertIn('[ "$(stat -c \'%u %a %F\' -- "$2")" = "$(id -u "$1") 600 regular file" ]', self.change)
        # a value goes only to its file and to sha256sum: no echo or printf of it to the terminal
        uses = re.findall(r'^.*\$v\b.*$', self.change, re.M)
        self.assertTrue(uses)
        for line in uses:
            self.assertRegex(line, r'printf %s "\$v" (\| (runuser .*|sha256sum.*)|> "\$t".*)$|^ *(local )?v=\$\(', line)

    def test_the_reaper_and_its_units_byte_for_byte_and_enabled(self):
        docs = heredocs(self.change).values()
        with open(os.path.join(LD, 'sbin', 'dvt-reaper')) as f:
            reaper = f.read()
        self.assertIn(reaper, docs)
        self.assertIn('unpack REAPER %s 0 ' % sha(reaper), self.change)
        self.assertIn('\nput /usr/local/sbin/dvt-reaper 0644 REAPER\n', self.change)
        for unit in ('dvt-reaper.service', 'dvt-reaper.timer', 'dvt-check.socket', 'dvt-check@.service'):
            with open(os.path.join(LD, 'config', unit)) as f:
                text = f.read().replace('@RS_USER@', 'ci-rs')
            self.assertIn(text, docs)
            self.assertIn(' %s 0 ' % sha(text), self.change)
            self.assertIn('\nput /etc/systemd/system/%s 0644 ' % unit, self.change)
        self.assertNotIn('@RS_USER@', self.change)
        self.assertIn('SocketGroup=ci-rs\n', self.change)
        self.assertIn('printf \'DVTEST_USER=dvtest\\nDVTEST_UID=\'"$U"\'\\nMAX_MIN=95\\nUNCLAIMED_MIN=5\\nSLOT_CPUS=8\\n'
                      'SLOT_MEMORY_MIB=12288\\n\' > "$W/CONF"\n', self.change)
        self.assertIn('\nput /etc/dvt-reaper.conf 0644 CONF\n', self.change)
        self.assertIn('systemctl enable --now dvt-reaper.timer dvt-check.socket\n', self.change)

    def test_unpack_checks_each_file_s_sha256(self):
        for t in (self.change, self.undo):
            self.assertIn('[ "$(sha256sum < "$W/$1" | cut -d\' \' -f1)" = "$2" ] || { echo "REFUSE the embedded $1: '
                          'sha256 is not $2: nothing changed" >&2; exit 1; }', t)

    def test_no_apparmor_unless_asked(self):
        self.assertNotIn('apparmor', self.change)
        self.assertNotIn('apparmor', self.undo)


class Names(unittest.TestCase):
    def test_every_user_name_comes_from_the_host_configs(self):
        """another RS_USER, RUN_USER and DVTEST_USER: none of ci-rs, ci-run, dvtest is written anywhere"""
        old = OLD.replace('ci-run', 'ci-r2').replace('ci-rs', 'ci-s2')
        new = NEW.replace('ci-run', 'ci-r2').replace('ci-rs', 'ci-s2').replace('DVTEST_USER=dvtest', 'DVTEST_USER=dvt2')
        r = Render(self, old=old, new=new, uids={'ci-s2': 1400})
        change, undo = r.texts()
        for t in (change, undo):
            self.assertNotRegex(t, r'ci-rs|ci-run')
            for d, body in heredocs(t).items():          # the reaper's and the units' prose name dvtest as a role
                if d.startswith(('END_REAPER_', 'END_DVT_')):
                    t = t.replace(body, '')
            code = '\n'.join(l for l in t.splitlines() if not l.startswith('#'))
            self.assertNotRegex(code, r'\bdvtest\b(?!\.conf)')
        for line in ('id -u dvt2 > /dev/null 2>&1 || useradd --create-home --home-dir /home/dvt2', 'U=$(id -u dvt2)\n',
                     'chmod 0700 /home/dvt2\n', 'loginctl disable-linger dvt2\n', "DVTEST_USER=dvt2\\nDVTEST_UID='\"$U\"'"):
            self.assertIn(line, change)
        self.assertIn('d /run/ci-slots 2750 ci-s2 dvt2 -\nd /run/ci-slots/granted 0700 ci-s2 ci-s2 -\n', change)
        self.assertIn('SocketGroup=ci-s2\n', change)
        self.assertIn('canary ci-s2 /home/ci-s2/.config/runner/.wall-canary\n', change)
        self.assertIn('canary ci-r2 /home/ci-r2/.wall-canary\n', change)
        self.assertIn('canary dvt2 /home/dvt2/.wall-canary\n', change)
        self.assertIn('runuser -u ci-s2 -- rm -f -- /home/ci-s2/.config/runner/.wall-canary || fail', undo)
        self.assertIn("runuser -u ci-s2 -- sh -c 'cd /run/ci-slots", undo)


class Undo(unittest.TestCase):
    def setUp(self):
        self.r = Render(self)
        self.change, self.undo = self.r.texts()

    def test_the_host_config_back_byte_for_byte(self):
        """from the host config before, after C4 (the probe) or after D4 (root-live.sh): review r4, Codex P1"""
        self.assertIn('OLD=%s\nNEW=%s\nLIVE=%s\n' % (sha(OLD), sha(NEW), sha(NEW_LIVE)), self.undo)
        self.assertIn(OLD, heredocs(self.undo).values())
        self.assertIn('case $(hc) in "$OLD"|"$NEW"|"$LIVE") ;; *) echo "REFUSE /etc/liveapp-ci/host.conf is not the '
                      'one before the change, after it, or after the go-live: nothing changed" >&2; exit 1 ;; esac\n',
                      self.undo)
        self.assertIn('unpack HOST_CONF %s 0 ' % sha(OLD), self.undo)
        self.assertIn('\nput /etc/liveapp-ci/host.conf 0644 HOST_CONF || fail', self.undo)

    def test_no_root_removal_inside_a_folder_another_user_owns(self):
        """root removes only /etc files, its own unpack folder and the empty /run/ci-slots (a folder, not a symlink);
        what is in /run/ci-slots and in the homes goes AS its owner"""
        self.assertIn("runuser -u ci-rs -- sh -c 'cd /run/ci-slots", self.undo)
        self.assertIn('if [ -d /run/ci-slots ] && [ ! -L /run/ci-slots ]; then', self.undo)
        self.assertIn('rmdir /run/ci-slots || fail', self.undo)
        for user, path in (('dvtest', '/home/dvtest/.wall-canary'), ('ci-run', '/home/ci-run/.wall-canary'),
                           ('ci-rs', '/home/ci-rs/.config/runner/.wall-canary')):
            self.assertIn('runuser -u %s -- rm -f -- %s || fail' % (user, path), self.undo)
        self.assertIn('rm -f /etc/.wall-host-marker || fail', self.undo)
        for line in strip_heredocs(self.undo).splitlines():
            if re.match(r'\s*(rm|rmdir)\b', line):
                self.assertRegex(line, r'^\s*(rm -f (/etc/|"\$t")|rmdir /run/ci-slots \|\|)', line)
        self.assertNotRegex(self.undo, r'rm -[a-zA-Z]*[rR]')

    def test_a_failing_step_does_not_stop_the_later_ones(self):
        self.assertNotIn('set -e', self.undo)
        self.assertIn('fail() {', self.undo)
        self.assertIn('[ "$bad" = 0 ] || { echo "UNDO INCOMPLETE', self.undo)

    def test_dvtest_its_slice_and_the_reaper_stay(self):
        for gone in ('userdel', 'dvt-reaper', 'dvt-check', '50-dvtest.conf', 'disable'):
            self.assertNotIn(gone, self.undo)


class Live(unittest.TestCase):
    """root-live.sh, D4's go-live (review r4, Codex P1): C1 renders it with the others; it puts the host config of the
    go-live, NEW with only the Docker set's EXTRA<n>_SET and EXTRA<n>_LABEL changed to liveapp-linux-d81-docker and
    liveapp-linux-docker (a new label is a new set name), byte for byte, and only over NEW (or itself: a second run).
    The change refuses it (C4 runs once); the undo takes it back."""

    def setUp(self):
        self.r = Render(self)
        self.change, self.undo = self.r.texts()
        self.live = self.r.live

    def test_it_parses_as_bash_and_refuses_unless_root(self):
        p = subprocess.run(['bash', '-n', os.path.join(self.r.out, 'root-live.sh')], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(self.live.startswith('#!/bin/bash\nset -euo pipefail\n'), self.live[:80])
        self.assertIn('[ "$(id -u)" = 0 ] || { echo "REFUSE run as root', self.live)

    def test_the_go_live_host_config_is_the_new_one_with_the_docker_set_s_name_and_label_only(self):
        self.assertEqual(list(heredocs(self.live).values()), [NEW_LIVE])
        self.assertIn('unpack HOST_CONF %s 0 ' % sha(NEW_LIVE), self.live)
        self.assertIn('NEW=%s\nLIVE=%s\n' % (sha(NEW), sha(NEW_LIVE)), self.live)
        self.assertIn('case $(hc) in "$NEW"|"$LIVE") ;; *) echo "REFUSE /etc/liveapp-ci/host.conf is not the one C4 '
                      'installed (sha256 $NEW): nothing changed" >&2; exit 1 ;; esac\n', self.live)
        self.assertIn('\nput /etc/liveapp-ci/host.conf 0644 HOST_CONF\n', self.live)
        for gone in ('useradd', 'canary', 'systemctl', 'runuser', 'apparmor', 'rmdir /run/ci-slots'):
            self.assertNotIn(gone, strip_heredocs(self.live), gone)

    def test_the_change_does_not_take_the_go_live_host_config(self):
        self.assertIn('case $(hc) in "$OLD"|"$NEW") ;;', self.change)
        self.assertNotIn('"$LIVE"', self.change)

    def test_an_odd_new_host_config_keeps_its_other_bytes(self):
        """a comment with a CR and no final newline: only the two values change"""
        odd = '# from another editor\r\n' + NEW.rstrip('\n')
        r = Render(self, new=odd)
        r.texts()
        want = odd.replace('EXTRA1_SET=%s\nEXTRA1_LABEL=%s\n' % (PROBE, PROBE), 'EXTRA1_SET=%s\nEXTRA1_LABEL=%s\n' % LIVE)
        self.assertNotEqual(want, odd)
        self.assertIn('unpack HOST_CONF %s 1 ' % sha(want), r.live)

    def test_the_operator_line_is_printed_for_it(self):
        self.assertIn(self.r.m.operator_line(os.path.join(self.r.out, 'root-live.sh'),
                                             sha(self.live.encode('utf-8', 'surrogateescape')), 'ci-rs'), self.r.output)
        self.assertIn('Only at D4', self.r.output)


class Refuse(unittest.TestCase):
    def test_not_as_root_and_nothing_written(self):
        r = Render(self, euid=0)
        rc, out = r.run()
        self.assertEqual(rc, 1, out)
        self.assertIn('REFUSE', out)
        self.assertEqual(os.listdir(r.out), [])
        rc, out = Render(self).run()          # control
        self.assertEqual(rc, 0, out)

    def test_not_as_another_user(self):
        r = Render(self, euid=1401)
        self.assertEqual(r.run()[0], 1)
        self.assertEqual(os.listdir(r.out), [])

    def refused(self, cases):
        for name, kw in cases:
            with self.subTest(name):
                r = Render(self, **kw)
                rc, out = r.run()
                self.assertEqual(rc, 1, out)
                self.assertIn('REFUSE', out)
                self.assertEqual(os.listdir(r.out), [])

    def test_a_new_host_config_it_cannot_take(self):
        self.refused((('another RS_USER', dict(new=NEW.replace('RS_USER=ci-rs', 'RS_USER=ci-rx'))),
                      ('another RUN_USER', dict(new=NEW.replace('RUN_USER=ci-run', 'RUN_USER=root'))),
                      ('no DVTEST_USER', dict(new=NEW.replace('DVTEST_USER=dvtest\n', ''))),
                      ('DVITEST yes', dict(new=NEW.replace('DVITEST=on', 'DVITEST=yes'))),
                      ('no reserve', dict(new=NEW.replace('HOST_RESERVE_MIB=16384\n', ''))),
                      ('not KEY=value', dict(new=NEW + 'x y\n')),
                      ('a key twice', dict(new=NEW + 'DVITEST=off\n')),
                      ('a CR in a key line', dict(new=NEW.replace('DVITEST=on\n', 'DVITEST=on\r\n')))))

    def test_a_dvtest_user_that_is_another_account(self):
        """the change would chmod 0700 its home, end its linger and cap its slice: never RUN_USER, RS_USER or root"""
        self.refused((('RUN_USER', dict(new=NEW.replace('DVTEST_USER=dvtest', 'DVTEST_USER=ci-run'))),
                      ('RS_USER', dict(new=NEW.replace('DVTEST_USER=dvtest', 'DVTEST_USER=ci-rs'))),
                      ('root', dict(new=NEW.replace('DVTEST_USER=dvtest', 'DVTEST_USER=root'))),
                      ('uid 0', dict(uids={'ci-rs': 1400, 'dvtest': 0})),
                      ("RS_USER's uid", dict(uids={'ci-rs': 1400, 'dvtest': 1400})),
                      ("RUN_USER's uid", dict(uids={'ci-rs': 1400, 'ci-run': 1300, 'dvtest': 1300}))))
        rc, out = Render(self, uids={'ci-rs': 1400, 'ci-run': 1300, 'dvtest': 999}).run()     # renders, with a WARN
        self.assertEqual(rc, 0, out)
        self.assertIn('WARN', out)
        rc, out = Render(self, uids={'ci-rs': 1400, 'ci-run': 1300, 'dvtest': 1500}).run()    # control
        self.assertEqual(rc, 0, out)
        self.assertNotIn('WARN', out)

    def test_a_config_that_is_not_the_new_host_config_s(self):
        self.refused((('slot-cpus one less', dict(config=probe_x().replace('slot-cpus = 8', 'slot-cpus = 7'))),
                      ('another set', dict(new=NEW.replace('EXTRA2_SET=liveapp-linux-d81-pool\n',
                                                           'EXTRA2_SET=liveapp-linux-x\n'))),
                      ('DVITEST off, [slots] on', dict(new=NEW.replace('DVITEST=on', 'DVITEST=off'))),
                      ('the Docker set not marked', dict(new=NEW.replace('EXTRA1_DOCKER=yes\n', '')))))

    def test_a_config_budget_check_cannot_count(self):
        self.refused((('no cpu', dict(config=probe_x().replace('cpu = 8\n', '', 1))),
                      ('dind-cpu 0', dict(config=probe_x().replace('dind-cpu = 6\n', 'dind-cpu = 0\n')))))

    def test_it_starts_no_program_and_writes_only_its_three_files(self):
        r = Render(self)
        before = sorted(os.path.join(d, f) for d, _, fs in os.walk(r.root) for f in fs)
        boom = mock.Mock(side_effect=AssertionError('a program was started'))
        with mock.patch.object(subprocess, 'Popen', boom), mock.patch.object(os, 'system', boom), \
                mock.patch.object(os, 'execv', boom), mock.patch.object(os, 'fork', boom):
            rc, out = r.run()
        self.assertEqual(rc, 0, out)
        after = sorted(os.path.join(d, f) for d, _, fs in os.walk(r.root) for f in fs)
        self.assertEqual(sorted(set(after) - set(before)),
                         [os.path.join(r.out, n) for n in ('root-change.sh', 'root-live.sh', 'root-undo.sh')])
        boom.assert_not_called()


class Cutover(unittest.TestCase):
    """The approved cutover (PLAN C1, 3.2; review r2, Codex P2-7): NEW_HOST_CONF has DVITEST=on, HOST_RESERVE_MIB=16384
    and ONE Docker set whose EXTRA<n>_SET and EXTRA<n>_LABEL are the probe label; the CONFIG is split X: concurrent 4,
    the gate 4 x 8/12288, the Docker set 4 x 2+6/2048+10240 under the probe label, the pool 4 x 4/4096, the small lane
    4 x 2/2048. Anything else: refused, nothing written. `d81-root --check CONFIG` (C5, before C6) judges the installed
    config and /etc's host config by the same rules. Every lane keeps its set name; the small lane's label is the host
    config's SMALL_LABEL (the cells use a stand-in), every other lane's is pinned."""

    def test_the_render_prints_the_small_lane_s_label_for_the_operator_to_compare(self):
        """no code knows the small lane's real label (review r7, Opus P3-1): the render prints the one it accepted,
        before the operator lines, so the operator compares it with the plan at C4; a refused render prints none"""
        for label in (SMALL, 'test-lane-small-2'):
            with self.subTest(label):
                r = Render(self, new=NEW.replace('SMALL_LABEL=%s\n' % SMALL, 'SMALL_LABEL=%s\n' % label),
                           config=probe_x({BC_SMALL: ('liveapp-linux-d81-small', label)}))
                rc, out = r.run()
                self.assertEqual(rc, 0, out)
                line =('The small lane (set liveapp-linux-d81-small) takes the jobs labelled %s, from SMALL_LABEL: '
                        'compare it with the plan before you run the change.' % label)
                self.assertIn(line, out)
                self.assertLess(out.index(line), out.index('Only on this host'))
        r = Render(self, new=NEW.replace('SMALL_LABEL=%s\n' % SMALL, 'SMALL_LABEL=liveapp-linux\n'),
                   config=probe_x({BC_SMALL: ('liveapp-linux-d81-small', 'liveapp-linux')}))
        rc, out = r.run()
        self.assertEqual(rc, 1, out)
        self.assertNotIn('takes the jobs labelled', out)

    def refused(self, cases):
        for name, kw in cases:
            with self.subTest(name):
                r = Render(self, **kw)
                rc, out = r.run()
                self.assertEqual(rc, 1, out)
                self.assertIn('approved cutover', out)
                self.assertEqual(os.listdir(r.out), [])

    def test_a_host_config_that_is_not_the_approved_one_is_refused(self):
        prod = NEW.replace('EXTRA1_SET=%s\nEXTRA1_LABEL=%s\n' % (PROBE, PROBE),
                           'EXTRA1_SET=liveapp-linux-docker\nEXTRA1_LABEL=liveapp-linux-docker\n')
        self.refused((('DVITEST off', dict(new=NEW.replace('DVITEST=on', 'DVITEST=off'),
                                           config=probe_x().replace('dvitest = "on"', 'dvitest = "off"'))),
                      ('reserve 8192', dict(new=NEW.replace('HOST_RESERVE_MIB=16384', 'HOST_RESERVE_MIB=8192'))),
                      ('the production label', dict(new=prod, config=probe_x(
                          {'liveapp-linux-docker': ('liveapp-linux-docker', 'liveapp-linux-docker')}))),
                      ('the probe name, another label', dict(new=NEW.replace('EXTRA1_LABEL=%s' % PROBE,
                                                                            'EXTRA1_LABEL=liveapp-linux-docker'))),
                      ('two Docker sets', dict(new=NEW.replace('EXTRA2_LABEL=liveapp-linux\n',
                                                               'EXTRA2_LABEL=liveapp-linux\nEXTRA2_DOCKER=yes\n'),
                                               config=probe_x().replace('[scaleset.docker]\ncpu = 4\nmemory = 4096\n',
                                                                        '[scaleset.docker]\ncpu = 2\nmemory = 2048\n'
                                                                        'daemon-mode = "dind"\ndind-cpu = 6\n'
                                                                        'dind-memory = 10240\n')))))

    def test_a_config_that_is_not_split_x_is_refused(self):
        self.refused((('concurrent 3', dict(config=probe_x(concurrent=3))),
                      ('the gate max 3', dict(config=probe_x(gate_max=3))),
                      ('the pool max 3', dict(config=probe_x(pool_max=3))),
                      ('the small max 2', dict(config=probe_x(small_max=2))),
                      ('the Docker max 1', dict(config=probe_x(docker_max=1))),
                      ('the pool 4097 MiB', dict(config=probe_x().replace('memory = 4096', 'memory = 4097'))),
                      ('the daemon 5 cpus', dict(config=probe_x().replace('dind-cpu = 6', 'dind-cpu = 5'))),
                      ('no probe label in the TOML', dict(config=probe_x().replace(
                          'labels = ["self-hosted", "%s"]\n' % PROBE, 'labels = ["self-hosted", "liveapp-linux-docker"]\n')))))

    def test_a_lane_s_set_name_or_dispatch_label_that_is_not_the_d81_s_is_refused(self):
        """review r3, Codex P2-3: the existing lanes keep their approved set names AND the labels jobs dispatch to (the
        gate set liveapp-linux-d81-gate takes liveapp-linux-gate jobs; the small lane's label is the host config's): a
        label that is its set name, a renamed set, or a TOML label that is not the host config's is refused, in the
        host config and in the TOML (03 renders both)"""
        def lane(key, value, base, name_label):
            return dict(new=re.sub(r'(?m)^%s=.*$' % key, '%s=%s' % (key, value), NEW, count=1),
                        config=probe_x({base: name_label}))
        self.refused((('the gate label is its set name',
                       lane('MAIN_LABEL', 'liveapp-linux-d81-gate', 'liveapp-linux-gate',
                            ('liveapp-linux-d81-gate', 'liveapp-linux-d81-gate'))),
                      ('the gate set renamed', lane('MAIN_SET', 'liveapp-linux-gate', 'liveapp-linux-gate',
                                                    ('liveapp-linux-gate', 'liveapp-linux-gate'))),
                      ('the pool label', lane('EXTRA2_LABEL', 'liveapp-linux-pool', 'liveapp-linux',
                                              ('liveapp-linux-d81-pool', 'liveapp-linux-pool'))),
                      ('the pool set renamed', lane('EXTRA2_SET', 'liveapp-linux-d81', 'liveapp-linux',
                                                    ('liveapp-linux-d81', 'liveapp-linux'))),
                      ('the small set renamed', lane('SMALL_SET', SMALL, BC_SMALL, (SMALL, SMALL))),
                      ('the small label is its set name', lane('SMALL_LABEL', 'liveapp-linux-d81-small', BC_SMALL,
                                                               ('liveapp-linux-d81-small', 'liveapp-linux-d81-small'))),
                      ('the host config\'s gate label alone (a later render reads it)', dict(
                          new=NEW.replace('MAIN_LABEL=liveapp-linux-gate\n', 'MAIN_LABEL=liveapp-linux-d81-gate\n'))),
                      ('the host config\'s small set alone', dict(
                          new=NEW.replace('SMALL_SET=liveapp-linux-d81-small\n', 'SMALL_SET=%s\n' % SMALL),
                          config=probe_x({BC_SMALL: (SMALL, SMALL)}))),
                      ('a TOML gate label that is not the host config\'s', dict(config=probe_x(
                          {'liveapp-linux-gate': ('liveapp-linux-d81-gate', 'liveapp-linux-d81-gate')}))),
                      ('a second label on the gate', dict(config=probe_x().replace(
                          'labels = ["self-hosted", "liveapp-linux-gate"]',
                          'labels = ["self-hosted", "liveapp-linux-gate", "x"]'))),
                      ('the gate with no labels', dict(config=probe_x().replace(
                          'labels = ["self-hosted", "liveapp-linux-gate"]\n', '')))))

    def test_check_refuses_an_installed_gate_label_that_is_its_set_name(self):
        """review r3, Codex P2-3: --check (C5) reads the lanes' names and labels too; the control is GREEN"""
        bad = NEW.replace('MAIN_LABEL=liveapp-linux-gate\n', 'MAIN_LABEL=liveapp-linux-d81-gate\n')
        for name, host, cfg, want in (
                ('the gate label is its set name', bad,
                 probe_x({'liveapp-linux-gate': ('liveapp-linux-d81-gate', 'liveapp-linux-d81-gate')}), 1),
                ('control', NEW, probe_x(), 0)):
            with self.subTest(name):
                r = Render(self, old=host)
                r.write('installed.toml', cfg)
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    rc = r.m.main(['--check', os.path.join(r.root, 'installed.toml')])
                self.assertEqual(rc, want, out.getvalue() + err.getvalue())
                self.assertIn('GREEN' if want == 0 else 'RED', out.getvalue())

    def test_control_the_approved_cutover_renders(self):
        rc, out = Render(self).run()
        self.assertEqual(rc, 0, out)

    def test_the_small_lane_s_label_is_the_host_config_s(self):
        """the cutover pins the small lane's SET name and takes its dispatch label from NEW_HOST_CONF's SMALL_LABEL (the
        public tree names no real one), which the TOML must carry: two stand-in labels each render, and --check (C5)
        reads each installed pair GREEN"""
        for label in (SMALL, 'test-lane-small-2'):
            with self.subTest(label):
                new = NEW.replace('SMALL_LABEL=%s\n' % SMALL, 'SMALL_LABEL=%s\n' % label)
                cfg = probe_x({BC_SMALL: ('liveapp-linux-d81-small', label)})
                r = Render(self, new=new, config=cfg)
                rc, out = r.run()
                self.assertEqual(rc, 0, out)
                self.assertEqual(sorted(os.listdir(r.out)), ['root-change.sh', 'root-live.sh', 'root-undo.sh'])
                rc, out = Render(self, old=new).check(cfg)
                self.assertEqual(rc, 0, out)
                self.assertIn('GREEN', out)

    def test_a_small_label_that_is_missing_or_another_lane_s_is_refused(self):
        """the small lane's label (SMALL_LABEL) is refused at C1 and at C5 when the host config has none, when the
        TOML's is not the host config's, and when it is another lane's label (the gate's, the pool's, the probe's, the
        go-live label; case ignored, as GitHub matches labels), self-hosted, or a set name (its own, the gate's, the
        pool's, the go-live one): two lanes on one label take each other's jobs. Control: a changed gate label is still
        refused (the other lanes keep their pins)."""
        def small(label, toml):
            new = NEW.replace('SMALL_LABEL=%s\n' % SMALL, '' if label is None else 'SMALL_LABEL=%s\n' % label)
            return new, probe_x({BC_SMALL: ('liveapp-linux-d81-small', toml)})
        gate = (NEW.replace('MAIN_LABEL=liveapp-linux-gate\n', 'MAIN_LABEL=test-lane-gate\n'),
                probe_x({'liveapp-linux-gate': ('liveapp-linux-d81-gate', 'test-lane-gate')}))
        for name, (new, cfg) in (
                ('missing', small(None, '')),
                ('the TOML\'s is not the host config\'s', small(SMALL, 'test-lane-small-2')),
                ('the gate\'s label', small('liveapp-linux-gate', 'liveapp-linux-gate')),
                ('the gate\'s label in another case', small('LiveApp-Linux-Gate', 'LiveApp-Linux-Gate')),
                ('the pool\'s label', small('liveapp-linux', 'liveapp-linux')),
                ('the probe\'s label', small(PROBE, PROBE)),
                ('the go-live label', small(LIVE[1], LIVE[1])),
                ('self-hosted', small('self-hosted', 'self-hosted')),
                ('its own set name', small('liveapp-linux-d81-small', 'liveapp-linux-d81-small')),
                ('the gate\'s set name', small('liveapp-linux-d81-gate', 'liveapp-linux-d81-gate')),
                ('the pool\'s set name', small('liveapp-linux-d81-pool', 'liveapp-linux-d81-pool')),
                ('the go-live set name', small(LIVE[0], LIVE[0])),
                ('control: a changed gate label', gate)):
            with self.subTest(name):
                r = Render(self, new=new, config=cfg)
                rc, out = r.run()
                self.assertEqual(rc, 1, out)
                self.assertIn('approved cutover', out)
                self.assertEqual(os.listdir(r.out), [])
                rc, out = Render(self, old=new).check(cfg)
                self.assertEqual(rc, 1, out)
                self.assertIn('RED', out)

    def test_a_small_label_the_host_config_reader_would_refuse_is_refused(self):
        """the label's shape is budget-check's host-config reader's (one construction): cutover() refuses one that
        reader would refuse, also when handed keys that reader never read (the reader refuses such a file first)"""
        m = Render(self).m
        bc = m.budget()
        keys = bc.parse_host(NEW.encode(), 'NEW')
        self.assertEqual(m.cutover(keys, tomllib.loads(probe_x()), bc), [])     # control: the stand-in
        for label in ('', 'a b', '-x', 'x"y', 'x,y'):
            with self.subTest(label):
                cfg = tomllib.loads(probe_x())
                for x in cfg['scaleset']:
                    if x['name'] == 'liveapp-linux-d81-small':
                        x['labels'] = ['self-hosted', label]
                bad = m.cutover(dict(keys, SMALL_LABEL=label), cfg, bc)
                self.assertTrue([b for b in bad if b.startswith('SMALL_LABEL=')], bad)

    def test_check_judges_the_installed_config_by_the_same_rules(self):
        r = Render(self, old=NEW)
        for name, cfg, want in (('control', probe_x(), 0), ('the pool max 3', probe_x(pool_max=3), 1),
                                ('DVITEST off', probe_x().replace('dvitest = "on"', 'dvitest = "off"'), 1)):
            with self.subTest(name):
                r.write('installed.toml', cfg)
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    rc = r.m.main(['--check', os.path.join(r.root, 'installed.toml')])
                self.assertEqual(rc, want, out.getvalue() + err.getvalue())
                self.assertIn('GREEN' if want == 0 else 'RED', out.getvalue() + err.getvalue())
                self.assertEqual(os.listdir(r.out), [])

    def test_check_refuses_another_user(self):
        r = Render(self, old=NEW, euid=0)
        r.write('installed.toml', probe_x())
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(r.m.main(['--check', os.path.join(r.root, 'installed.toml')]), 1)


LINE_RUNUSER = """#!/bin/sh
[ "$1" = -u ] && [ "$3" = -- ] || { echo "runuser substitute: want -u USER -- CMD" >&2; exit 2; }
[ "$2" = ci-rs ] || { echo "runuser: user $2 does not exist" >&2; exit 1; }
shift 3
exec setpriv --reuid=1400 --regid=1400 --clear-groups -- "$@"
"""


def line_body(m, src, digest, t):
    """the operator's line for SRC, as `sh -c` runs it after sudo: /root and /dev/tty moved into T (T/root, T/tty)"""
    line = m.operator_line(src, digest, 'ci-rs')
    assert line.startswith("sudo sh -c '") and line.endswith("'"), line
    return line[len("sudo sh -c '"):-1].replace('/root/', t + '/root/').replace('/dev/tty', t + '/tty')


class OperatorLine(unittest.TestCase):
    """THE OPERATOR'S LINE, printed for each script after its sha256 (review r3, Codex P1-1 and Opus P3-1): RS_USER
    reads the script (runuser: root never opens RS_USER's path) into a fresh folder only root can write, at most 1 MiB +
    1 bytes in 10 s; the copy's size and sha256 are checked; then the line SHOWS that copy (cat -v: a control character
    cannot hide a line), asks `Run this as root? Type yes:` on the terminal, and runs that same copy only on `yes`. Exit
    1 on any refusal, else bash's code; the copy and its folder are removed in every case."""

    def test_the_render_prints_each_line_after_its_conditions(self):
        r = Render(self)
        change, undo = r.texts()
        for name, text in (('root-change.sh', change), ('root-undo.sh', undo)):
            self.assertIn(r.m.operator_line(os.path.join(r.out, name), sha(text.encode('utf-8', 'surrogateescape')),
                                            'ci-rs'), r.output)
        self.assertLess(r.output.index('Only on this host'), r.output.index('sudo sh -c'))
        self.assertIn('shows you that copy', r.output)

    def test_the_line_s_form(self):
        line = Render(self).m.operator_line('/home/ci-rs/d81-docker/root-change.sh', 'a' * 64, 'ci-rs')
        self.assertEqual(line, "sudo sh -c 'p=/home/ci-rs/d81-docker/root-change.sh; "
                               "[ -f \"$p\" ] && [ ! -L \"$p\" ] && [ \"$(stat -c %%s -- \"$p\")\" -le 1048576 ] "
                               "|| { echo \"REFUSE $p: not a regular file of at most 1 MiB: nothing run\" >&2; exit 1; }; "
                               "d=$(mktemp -d /root/d81-root.XXXXXX) || exit 1; f=$d/run.sh; rc=1; a=; "
                               "if (umask 077; runuser -u ci-rs -- timeout 10 head -c 1048577 -- \"$p\" > \"$f\") "
                               "&& [ \"$(stat -c %%s -- \"$f\")\" -le 1048576 ] "
                               "&& echo \"%s  $f\" | sha256sum -c --quiet -; then "
                               "echo \"---- $p, as ci-rs read it (sha256 %s): what root runs ----\"; cat -v -- \"$f\"; "
                               "echo \"---- end of $p ----\"; printf \"Run this as root? Type yes: \" >&2; "
                               "read -r a < /dev/tty; "
                               "if [ \"$a\" = yes ]; then bash \"$f\"; rc=$?; else echo \"nothing run\" >&2; fi; "
                               "else echo \"REFUSE $p: no copy of at most 1 MiB with sha256 %s: nothing run\" >&2; fi; "
                               "rm -f \"$f\"; rmdir \"$d\"; exit $rc'" % (('a' * 64,) * 3))

    def test_an_out_dir_a_shell_would_read_otherwise_is_refused(self):
        r = Render(self)
        for bad in ("o'ut", 'o ut', 'o$ut'):
            with self.subTest(bad):
                r.out = os.path.join(r.root, bad)
                os.mkdir(r.out)
                rc, out = r.run()
                self.assertEqual(rc, 1, out)
                self.assertEqual(os.listdir(r.out), [])


@unittest.skipUnless(sys.platform.startswith('linux') and os.geteuid() == 0 and shutil.which('setpriv'),
                     'the line as root, ci-rs by setpriv: Linux as root only (the container suite)')
class OperatorLineRun(unittest.TestCase):
    """The rendered line EXECUTED (sh -c, its body after sudo) as root in a temporary folder T (0755): T/root stands for
    /root, T/tty for the terminal (the answer in it), runuser for ci-rs (uid 1400) by setpriv."""

    def setUp(self):
        self.m = Render(self).m
        self.t = t = os.path.realpath(tempfile.mkdtemp(prefix='opline-'))
        self.addCleanup(shutil.rmtree, t, True)
        os.chmod(t, 0o755)
        os.mkdir(os.path.join(t, 'root'), 0o700)
        os.mkdir(os.path.join(t, 'stubs'))
        with open(os.path.join(t, 'stubs', 'runuser'), 'w') as f:
            f.write(LINE_RUNUSER)
        os.chmod(os.path.join(t, 'stubs', 'runuser'), 0o755)
        self.script = ('echo the script ran from "$0"\ntouch %s/ran\n' % t).encode()

    def src(self, name, data=None, mode=0o644, owner=1400):
        path = os.path.join(self.t, name)
        with open(path, 'wb') as f:
            f.write(self.script if data is None else data)
        os.chmod(path, mode)
        os.chown(path, owner, owner)
        return path

    def run_line(self, src, digest, answer='yes\n', **env):
        """-> (rc, stdout, stderr, ran): the line for SRC and DIGEST with ANSWER on the terminal (None: no terminal);
        ENV: more of the line's environment"""
        tty = os.path.join(self.t, 'tty')
        if answer is None:
            if os.path.lexists(tty):
                os.unlink(tty)
        else:
            with open(tty, 'w') as f:
                f.write(answer)
        env = dict(env, PATH=os.path.join(self.t, 'stubs') + ':/usr/bin:/bin:/usr/sbin:/sbin', LC_ALL='C')
        try:
            p = subprocess.run(['sh', '-c', line_body(self.m, src, digest, self.t)], capture_output=True, text=True,
                               env=env, stdin=subprocess.DEVNULL, timeout=30)
        except subprocess.TimeoutExpired:
            self.fail('the line hangs on %s' % src)
        ran = os.path.exists(os.path.join(self.t, 'ran'))
        if ran:
            os.unlink(os.path.join(self.t, 'ran'))
        self.assertEqual(os.listdir(os.path.join(self.t, 'root')), [])      # the copy and its folder are gone
        return p.returncode, p.stdout, p.stderr, ran

    def shown(self, out, src):
        head = out.index('---- %s, as ci-rs read it' % src)
        start = out.index('\n', head) + 1
        return out[start:out.index('---- end of %s ----' % src)]

    def test_yes_runs_the_copy_it_showed(self):
        src = self.src('script.sh')
        rc, out, err, ran = self.run_line(src, sha(self.script))
        self.assertEqual((rc, ran), (0, True), err)
        self.assertEqual(self.shown(out, src), self.script.decode())     # the shown bytes are the run bytes
        self.assertIn('Run this as root? Type yes: ', err)
        self.assertRegex(out.split('---- end of')[1], r'the script ran from %s/root/d81-root\.\w+/run\.sh\n'
                         % re.escape(self.t))                           # the copy root holds, not ci-rs's file

    def test_any_other_answer_runs_nothing(self):
        src = self.src('script.sh')
        for answer in ('no\n', '', 'YES\n', 'yes please\n', 'y\n', None):
            with self.subTest(answer):
                rc, out, err, ran = self.run_line(src, sha(self.script), answer)
                self.assertEqual((rc, ran), (1, False), (out, err))
                self.assertEqual(self.shown(out, src), self.script.decode())
                self.assertNotIn('the script ran', out.split('---- end of')[1])

    def test_no_terminal_and_a_from_the_environment_runs_nothing(self):
        src = self.src('script.sh')
        rc, out, err, ran = self.run_line(src, sha(self.script), None, a='yes')
        self.assertEqual((rc, ran), (1, False), (out, err))

    def test_the_exit_code_is_the_script_s(self):
        data = self.script + b'exit 3\n'
        rc, out, err, ran = self.run_line(self.src('script.sh', data), sha(data))
        self.assertEqual((rc, ran), (3, True), err)

    def test_a_control_character_is_shown_not_sent_to_the_terminal(self):
        data = b'touch ' + self.t.encode() + b'/ran\n# \x1b[1A\x1b[2K on a terminal, this erases the line above\n'
        src = self.src('script.sh', data)
        rc, out, err, ran = self.run_line(src, sha(data))
        self.assertNotIn('\x1b', self.shown(out, src))
        self.assertIn('# ^[[1A^[[2K on a terminal', self.shown(out, src))
        self.assertEqual((rc, ran), (0, True), err)

    def test_a_wrong_digest_shows_nothing_asks_nothing_runs_nothing(self):
        src = self.src('script.sh')
        rc, out, err, ran = self.run_line(src, '0' * 64)
        self.assertEqual((rc, ran), (1, False), (out, err))
        self.assertNotIn('touch', out)
        self.assertNotIn('Run this as root?', err)
        self.assertIn('REFUSE', err)

    def test_root_never_opens_the_path_ci_rs_reads_it(self):
        """a path to a file only root can read gives no copy, as a symlink (refused before the copy) and as a hard
        link (a regular file there: only ci-rs's read stops it); the control: ci-rs's own file is copied"""
        secret = b'echo a root-only file ran\ntouch ' + self.t.encode() + b'/ran\n'
        root_only = self.src('root-only.sh', secret, mode=0o600, owner=0)
        link = os.path.join(self.t, 'link.sh')
        os.symlink(root_only, link)
        hard = os.path.join(self.t, 'hard.sh')
        os.link(root_only, hard)
        for name, src, data, runs in (('symlink', link, secret, False), ('hard link', hard, secret, False),
                                      ('control', self.src('own.sh'), self.script, True)):
            with self.subTest(name):
                rc, out, err, ran = self.run_line(src, sha(data))
                self.assertEqual(ran, runs, (out, err))
                self.assertEqual(rc == 0, runs, err)
                self.assertEqual('Run this as root?' in err, runs, err)
                if not runs:
                    self.assertNotIn('a root-only file', out)

    def test_a_source_that_is_a_fifo_or_over_1_mib_is_refused_and_nothing_hangs(self):
        """review r2, Codex P2-6: checked before the copy (a regular file, at most 1 MiB), and the copy bounded (head -c
        1 MiB + 1 under a time limit, then its size), so no source fills /root or hangs the line"""
        big = self.src('big.sh', self.script + b'#' * (1 << 20))
        fifo = os.path.join(self.t, 'fifo.sh')
        os.mkfifo(fifo)
        with open(big, 'rb') as f:
            bigsha = sha(f.read())
        for name, src, digest, runs in (('fifo', fifo, sha(self.script), False), ('over 1 MiB', big, bigsha, False),
                                        ('control', self.src('real.sh'), sha(self.script), True)):
            with self.subTest(name):
                rc, out, err, ran = self.run_line(src, digest)
                self.assertEqual(ran, runs, (out, err))
                self.assertEqual(rc == 0, runs, err)


class Bytes(unittest.TestCase):
    """The host configs are hashed and embedded as BYTES: a comment line with a CR and a last line with no newline
    (both of which 03's bash reader takes) render, and the scripts put back exactly those bytes (RootRun runs it)."""
    ODD = (b'# a comment from another editor\r\nRUN_USER=ci-run\nRS_USER=ci-rs\nMAIN_SET=liveapp-linux-gate\n'
           b'SMALL_SET=liveapp-linux-d81-pool')

    def test_an_odd_old_host_config_renders_with_its_own_sha256(self):
        change, undo = Render(self, old=self.ODD).texts()
        self.assertIn('OLD=%s\n' % sha(self.ODD), change)
        self.assertIn('unpack HOST_CONF %s 1 ' % sha(self.ODD), undo)


class AppArmor(unittest.TestCase):
    def test_a_profile_is_installed_loaded_and_undone(self):
        r = Render(self)
        prof = 'abi <abi/4.0>,\nprofile bwrap /usr/bin/bwrap flags=(unconfined) {\n  userns,\n}\n'
        r.write('bwrap.profile', prof)
        change, undo = r.texts('--apparmor', os.path.join(r.root, 'bwrap.profile'))
        self.assertIn(prof, heredocs(change).values())
        self.assertIn('unpack APPARMOR %s 0 ' % sha(prof), change)
        self.assertIn('\nput /etc/apparmor.d/d81-bwrap 0644 APPARMOR\n', change)
        self.assertIn('apparmor_parser -r /etc/apparmor.d/d81-bwrap\n', change)
        self.assertIn('apparmor_parser -R /etc/apparmor.d/d81-bwrap || fail', undo)
        self.assertIn('rm -f /etc/apparmor.d/d81-bwrap || fail', undo)

    def test_an_include_from_outside_etc_apparmor_d_is_refused(self):
        """apparmor_parser follows include lines at load time: a profile may include only files under /etc/apparmor.d
        (an <...> path, or a quoted or bare path under /etc/apparmor.d/), never with a .. (review r2, Opus P3-2)"""
        head = 'abi <abi/4.0>,\n%sprofile bwrap /usr/bin/bwrap flags=(unconfined) {\n  userns,\n}\n'
        for line, ok in (('include <tunables/global>\n', True), ('#include <abstractions/base>\n', True),
                         ('include "/etc/apparmor.d/tunables/global"\n', True),
                         ('include if exists <local/bwrap>\n', True), ('# include "/tmp/x" is a comment\n', True),
                         ('include "/home/ci-rs/x"\n', False), ('#include </tmp/x>\n', False),
                         ('include <../../tmp/x>\n', False), ('include if exists "/tmp/x"\n', False),
                         ('  include /etc/apparmor.d/../../tmp/x\n', False), ('include "rel/x"\n', False)):
            with self.subTest(line):
                r = Render(self)
                r.write('bwrap.profile', head % line)
                rc, out = r.run('--apparmor', os.path.join(r.root, 'bwrap.profile'))
                self.assertEqual(rc, 0 if ok else 1, out)
                if not ok:
                    self.assertIn('include', out)
                    self.assertEqual(os.listdir(r.out), [])

    def test_an_include_anywhere_on_a_line_outside_a_comment_is_refused(self):
        """review r3, Opus P3-2: AppArmor's lexer does not tie an include to the start of a line, so an include
        anywhere outside a comment counts (a one-line profile); one inside a comment, or a path that only contains the
        word, does not. Review r4, Opus P3-1: a # starts a comment only at the start of a token, outside a quoted
        string. Review r5, Opus P3-1: an escaped quote (\\") inside a quoted string does not end it. Review r6, Opus
        P3-1: a line that holds a \\" is refused (the scan fails closed there), so the r5 cell that kept "/a\\"b" is
        refused"""
        for prof, ok in (('profile x { include "/tmp/x" }\n', False), ('profile x { #include </tmp/x> }\n', False),
                         ('profile x /usr/bin/x { userns, include if exists "/tmp/x" }\n', False),
                         ('profile x { /usr/bin/y r, #include <../x> }\n', False),
                         ('profile x { include <abstractions/base> include "/tmp/x" }\n', False),
                         ('profile "a#b" { include "/tmp/x" }\n', False),          # review r4, Opus P3-1: a # in a
                         ('profile x { /a#b r, include "/tmp/x" }\n', False),      # quote or inside a token: no comment
                         ('profile x { "/a b#c" r, #include </tmp/x> }\n', False),
                         ('profile "a #b" { include "/tmp/x" }\n', False),
                         ('profile x { "/a\\" #" r, include "/tmp/x" }\n', False),  # review r5, Opus P3-1: a \" in
                         ('profile x { "/a#" r, include "/tmp/x" }\n', False),      # a quoted string ends nothing
                         ('profile x { "/a\\"b" r, }\n', False),                # review r6: a \" fails closed
                         ('profile x { include <abstractions/base> }\n', True),
                         ('profile x { /usr/include/** r, /opt/include r, }\n', True),
                         ('profile x { userns, } # include "/tmp/x"\n', True)):
            with self.subTest(prof):
                r = Render(self)
                r.write('bwrap.profile', prof)
                rc, out = r.run('--apparmor', os.path.join(r.root, 'bwrap.profile'))
                self.assertEqual(rc, 0 if ok else 1, out)
                if not ok:
                    self.assertIn('an include from outside', out)
                    self.assertEqual(os.listdir(r.out), [])

    def test_a_line_whose_quotes_or_escapes_the_scan_cannot_read_is_refused(self):
        """review r6, Opus P3-1: apparmor_parser decodes escapes (\\056 is a dot) in an include path, and its quoted
        strings may hold \\" and run across a newline. The scan does not copy its lexer: it FAILS CLOSED. A backslash
        in an include path, a \\" anywhere on a line, or a quote not closed on its line refuses the profile, and the
        refusal names the line and why"""
        for prof, why in ((r'profile x { include "/etc/apparmor.d/\056\056/home/ci-rs/x" }', 'a backslash in the path'),
                          (r'profile x { include <abstractions/\056\056/\056\056/home/ci-rs/x> }',
                           'a backslash in the path'),
                          (r'profile x { "/a\\" #" r, include "/tmp/x" }', 'a backslash before a quote'),
                          ('profile x { "/a\n#" r, include "/tmp/x" }', 'a quote that is not closed on its line'),
                          ('profile x { include <abstractions/base> }', None),
                          ('profile x { /usr/include/** r, }', None),
                          ('profile x { "/a b#c" r, }', None),
                          ('profile x { userns, } # a lone " in a comment', None)):
            with self.subTest(prof):
                r = Render(self)
                r.write('bwrap.profile', 'abi <abi/4.0>,\n%s\n' % prof)
                rc, out = r.run('--apparmor', os.path.join(r.root, 'bwrap.profile'))
                self.assertEqual(rc, 0 if why is None else 1, out)
                if why is not None:
                    self.assertIn('line 2: ', out)
                    self.assertIn(why, out)
                    self.assertEqual(os.listdir(r.out), [])


# ---- RootRun: the rendered scripts EXECUTED as root in a temporary root ----

STUB_LOG = '#!/bin/sh\nprintf "%%s\\n" "$*" >> %(T)s/logs/%(name)s.log\nexit 0\n'
STUBS = {
    'runuser': """#!/bin/sh
[ "$1" = -u ] && [ "$3" = -- ] || { echo "runuser substitute: want -u USER -- CMD" >&2; exit 2; }
u=$(awk -v n="$2" '$1 == n {print $2}' %(T)s/users)
[ -n "$u" ] || { echo "runuser: user $2 does not exist" >&2; exit 1; }
shift 3
exec setpriv --reuid="$u" --regid="$u" --clear-groups -- "$@"
""",
    'id': """#!/bin/sh
if [ "$#" = 1 ] && [ "$1" = -u ]; then echo 0; exit 0; fi
[ "$1" = -u ] || exit 2
u=$(awk -v n="$2" '$1 == n {print $2}' %(T)s/users)
[ -n "$u" ] || { echo "id: '$2': no such user" >&2; exit 1; }
echo "$u"
""",
    'useradd': """#!/bin/sh
for n; do :; done
echo "$n 1500" >> %(T)s/users
mkdir -p %(T)s/home/$n && chown 1500:1500 %(T)s/home/$n
""",
    'systemd-tmpfiles': """#!/bin/sh
printf "%%s\\n" "$*" >> %(T)s/logs/systemd-tmpfiles.log
install -d -m 2750 -o %(RS)s -g 1500 %(T)s/run/ci-slots && install -d -m 0700 -o %(RS)s -g %(RS)s %(T)s/run/ci-slots/granted
""",
}


def code_only(text, f):
    """TEXT with F applied to every line outside the here-documents"""
    out, end = [], None
    for line in text.split('\n'):
        if end is not None:
            out.append(line)
            if line == end:
                end = None
            continue
        m = re.search(r"<<'?([A-Z0-9_]+)'?$", line)
        out.append(f(line))
        if m:
            end = m.group(1)
    return '\n'.join(out)


class RootWorld:
    """A temporary root T (T/etc, T/run, T/home, T/usr/local/sbin) for the rendered root scripts, run as root: USERS
    ({name: uid}, T/users; useradd adds dvtest 1500); runuser runs a command as the user's uid (setpriv); substitutes
    for id, useradd, loginctl, systemctl, systemd-tmpfiles and apparmor_parser. HOST_CONF: the path the scripts'
    /etc/liveapp-ci/host.conf stands for (default T/etc/liveapp-ci/host.conf). Linux as root only (setpriv)."""

    def __init__(self, test, users=None, host_conf=None):
        self.T = T = os.path.realpath(tempfile.mkdtemp(prefix='d81run-'))
        test.addCleanup(shutil.rmtree, T, True)
        os.chmod(T, 0o755)
        self.host_conf = host_conf or self.p('etc/liveapp-ci/host.conf')
        users = {'ci-run': 1300, 'ci-rs': 1400} if users is None else users
        for d in ('etc/liveapp-ci', 'etc/systemd/system', 'etc/tmpfiles.d', 'etc/apparmor.d', 'run', 'usr/local/sbin',
                  'stubs', 'logs', 'home'):
            os.makedirs(os.path.join(T, d))
        with open(os.path.join(T, 'users'), 'w') as f:
            f.write(''.join('%s %d\n' % kv for kv in users.items()))
        for user, uid in users.items():
            os.mkdir(self.p('home/' + user), 0o750)
            os.chown(self.p('home/' + user), uid, uid)
        rs = 'ci-rs' if 'ci-rs' in users else 'root'
        for rel in ('home/%s/.config' % rs, 'home/%s/.config/runner' % rs):
            os.mkdir(self.p(rel), 0o700)
            os.chown(self.p(rel), users[rs], users[rs])
        for name in ('loginctl', 'systemctl', 'apparmor_parser'):
            self.stub(name, STUB_LOG % dict(T=T, name=name))
        for name, body in STUBS.items():
            self.stub(name, body % dict(T=T, RS=users[rs]))

    def p(self, rel):
        return os.path.join(self.T, rel)

    def stub(self, name, body):
        with open(self.p('stubs/' + name), 'w') as f:
            f.write(body)
        os.chmod(self.p('stubs/' + name), 0o755)

    def put_host(self, data):
        with open(self.host_conf, 'wb') as f:
            f.write(data if isinstance(data, bytes) else data.encode())

    def host(self):
        with open(self.host_conf, 'rb') as f:
            return f.read()

    def run_script(self, text):
        def local(line):
            line = line.replace('/etc/liveapp-ci/host.conf', '@HOST_CONF@')
            line = re.sub(r'(?<![\w.])/(etc|run|home|usr/local/sbin)/', self.T + r'/\1/', line)
            return line.replace('@HOST_CONF@', self.host_conf)
        path = self.p('script.sh')
        with open(path, 'wb') as f:
            f.write(code_only(text, local).encode('utf-8', 'surrogateescape'))
        env = {'PATH': self.p('stubs') + ':/usr/bin:/bin:/usr/sbin:/sbin', 'LC_ALL': 'C'}
        return subprocess.run(['bash', path], capture_output=True, text=True, env=env, timeout=60,
                              stdin=subprocess.DEVNULL)


@unittest.skipUnless(sys.platform.startswith('linux') and os.geteuid() == 0 and shutil.which('setpriv'),
                     'executes the rendered root scripts: root on Linux (the container suite)')
class RootRun(unittest.TestCase):
    """The rendered scripts in a RootWorld: the users ci-run 1300, ci-rs 1400."""

    def setUp(self):
        w = self.w = RootWorld(self)
        self.T, self.p, self.stub, self.put_host, self.host, self.run_script = (w.T, w.p, w.stub, w.put_host, w.host,
                                                                                w.run_script)
        self.put_host(OLD)

    def changed(self, old=OLD, apparmor=True):
        r = Render(self, old=old)
        extra = ()
        if apparmor:
            r.write('bwrap.profile', 'profile bwrap {}\n')
            extra = ('--apparmor', os.path.join(r.root, 'bwrap.profile'))
        change, undo = r.texts(*extra)
        p = self.run_script(change)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return change, undo

    def slots_folder(self):
        g = self.p('run/ci-slots/granted')
        with open(os.path.join(g, 'r1'), 'w') as f:
            f.write('/user.slice/x 1\n')
        os.chown(os.path.join(g, 'r1'), 1400, 1400)
        return g

    def undone(self, undo, rc):
        p = self.run_script(undo)
        self.assertEqual(p.returncode, rc, p.stdout + p.stderr)
        for rel in ('home/dvtest/.wall-canary', 'home/ci-run/.wall-canary', 'home/ci-rs/.config/runner/.wall-canary',
                    'etc/.wall-host-marker', 'etc/tmpfiles.d/ci-slots.conf', 'etc/apparmor.d/d81-bwrap'):
            self.assertFalse(os.path.lexists(self.p(rel)), rel)       # the later steps ran
        self.assertEqual(self.host(), OLD.encode())
        return p

    # -- the change

    def test_control_the_change_runs_through(self):
        self.changed()
        self.assertEqual(self.host(), NEW.encode())
        for user, rel in (('dvtest', 'home/dvtest/.wall-canary'), ('ci-run', 'home/ci-run/.wall-canary'),
                          ('ci-rs', 'home/ci-rs/.config/runner/.wall-canary')):
            st = os.lstat(self.p(rel))
            self.assertTrue(stat.S_ISREG(st.st_mode), rel)
            self.assertEqual((st.st_uid, st.st_mode & 0o7777), (UIDS[user], 0o600), rel)
        self.assertEqual(os.stat(self.p('etc/.wall-host-marker')).st_mode & 0o7777, 0o644)
        with open(self.p('etc/dvt-reaper.conf')) as f:
            self.assertEqual(f.read(), 'DVTEST_USER=dvtest\nDVTEST_UID=1500\nMAX_MIN=95\nUNCLAIMED_MIN=5\nSLOT_CPUS=8\n'
                                       'SLOT_MEMORY_MIB=12288\n')
        self.assertEqual(os.listdir(self.p('run')), ['ci-slots'])        # the unpack folder is gone

    def test_a_tampered_embedded_file_changes_nothing(self):
        change, undo = Render(self).texts()
        d, body = next((k, v) for k, v in heredocs(change).items() if k.startswith('END_REAPER_'))
        bad = change.replace(body, body.replace('MAX_DIRS = 2000', 'MAX_DIRS = 2001'), 1)
        self.assertNotEqual(bad, change)
        p = self.run_script(bad)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn('REFUSE the embedded REAPER', p.stderr)
        self.assertEqual(self.host(), OLD.encode())
        self.assertFalse(os.path.exists(self.p('home/dvtest')))
        self.assertEqual(os.listdir(self.p('etc/systemd/system')), [])
        self.assertEqual(os.listdir(self.p('logs')), [])
        self.assertEqual(os.listdir(self.p('run')), [])

    def test_a_canary_path_that_is_a_symlink_or_a_fifo_is_replaced_never_followed(self):
        victim = self.p('etc/victim')
        with open(victim, 'w') as f:
            f.write("root's\n")
        os.symlink(victim, self.p('home/ci-run/.wall-canary'))
        os.lchown(self.p('home/ci-run/.wall-canary'), 1300, 1300)
        os.mkfifo(self.p('home/ci-rs/.config/runner/.wall-canary'))
        os.chown(self.p('home/ci-rs/.config/runner/.wall-canary'), 1400, 1400)
        self.changed()
        with open(victim) as f:
            self.assertEqual(f.read(), "root's\n")
        for rel, uid in (('home/ci-run/.wall-canary', 1300), ('home/ci-rs/.config/runner/.wall-canary', 1400)):
            st = os.lstat(self.p(rel))
            self.assertTrue(stat.S_ISREG(st.st_mode), rel)
            self.assertEqual((st.st_uid, st.st_mode & 0o7777), (uid, 0o600), rel)

    def test_an_odd_host_config_goes_and_comes_back_byte_for_byte(self):
        self.put_host(Bytes.ODD)
        change, undo = self.changed(old=Bytes.ODD)
        self.assertEqual(self.host(), NEW.encode())
        p = self.run_script(undo)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.host(), Bytes.ODD)

    # -- the undo

    def test_control_the_undo_removes_the_folder(self):
        change, undo = self.changed()
        self.slots_folder()
        self.undone(undo, 0)
        self.assertFalse(os.path.lexists(self.p('run/ci-slots')))

    def test_a_granted_symlink_to_another_folder_removes_nothing_there(self):
        change, undo = self.changed()
        g = self.slots_folder()
        os.rename(g, self.p('old-granted'))
        victim = self.p('etc/victimdir')
        os.mkdir(victim)
        with open(os.path.join(victim, 'passwd'), 'w') as f:
            f.write('root:x:0:0\n')
        os.symlink(victim, g)
        os.lchown(g, 1400, 1400)
        self.undone(undo, 0)
        self.assertTrue(os.path.exists(os.path.join(victim, 'passwd')))
        self.assertFalse(os.path.lexists(self.p('run/ci-slots')))

    def test_a_missing_granted_still_runs_every_step(self):
        change, undo = self.changed()
        g = self.slots_folder()
        os.unlink(os.path.join(g, 'r1'))
        os.rmdir(g)
        self.undone(undo, 0)
        self.assertFalse(os.path.lexists(self.p('run/ci-slots')))

    def test_a_step_that_fails_is_reported_and_the_later_steps_run(self):
        change, undo = self.changed()
        g = self.slots_folder()
        os.mkdir(os.path.join(g, 'sub'))
        os.chown(os.path.join(g, 'sub'), 1400, 1400)
        p = self.undone(undo, 1)
        self.assertIn('UNDO INCOMPLETE', p.stderr)
        self.assertTrue(os.path.isdir(os.path.join(g, 'sub')))

    def test_the_way_back_from_the_go_live(self):
        """review r4, Codex P1: C4's change, D4's go-live, then the undo: today's host config, byte for byte"""
        r = Render(self)
        change, undo = r.texts()
        for text, want in ((change, NEW), (r.live, NEW_LIVE), (r.live, NEW_LIVE)):     # the go-live twice: a re-run
            p = self.run_script(text)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(self.host(), want.encode())
        self.undone(undo, 0)

    def test_the_go_live_refuses_any_host_config_but_c4_s(self):
        r = Render(self)
        change, undo = r.texts()
        for name, host in (('today\'s (no C4)', OLD), ('C4\'s with another edit', NEW + 'X=1\n')):
            with self.subTest(name):
                self.put_host(host)
                p = self.run_script(r.live)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertIn('REFUSE', p.stderr)
                self.assertEqual(self.host(), host.encode())

    def test_the_undo_refuses_an_unrelated_edit(self):
        r = Render(self)
        change, undo = r.texts()
        self.assertEqual(self.run_script(change).returncode, 0)
        for name, host in (('the go-live with another edit', NEW_LIVE + 'X=1\n'),
                           ('another Docker label', NEW_LIVE.replace('EXTRA1_LABEL=liveapp-linux-docker',
                                                                     'EXTRA1_LABEL=liveapp-linux-x'))):
            with self.subTest(name):
                self.put_host(host)
                p = self.run_script(undo)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertIn('REFUSE', p.stderr)
                self.assertEqual(self.host(), host.encode())
                self.assertTrue(os.path.exists(self.p('etc/.wall-host-marker')))      # nothing removed

    def test_a_ci_slots_symlink_is_not_removed_by_root(self):
        change, undo = self.changed()
        self.slots_folder()
        os.rename(self.p('run/ci-slots'), self.p('ci-slots-real'))
        os.symlink(self.p('ci-slots-real'), self.p('run/ci-slots'))
        self.undone(undo, 1)
        self.assertTrue(os.path.isfile(self.p('ci-slots-real/granted/r1')))      # its target is left as it is


# -- THE DVITEST-ONLY CHANGE (`--dvitest-only`): a host whose lanes this public tree may not name (Hetzner's are
# private): the new host config is today's bytes and exactly three added lines; the config agrees and fits the budget
HZ_OLD = ('RUN_USER=ci-run\nRS_USER=ci-rs\nMAIN_SET=test-hz-main\nMAIN_LABEL=test-hz-main-label\n'
          'SMALL_SET=test-hz-small\nSMALL_LABEL=test-hz-small-label\n')
HZ_ADD = 'DVITEST=on\nHOST_RESERVE_MIB=3072\nDVTEST_USER=dvtest\n'
HZ_NEW = HZ_OLD + HZ_ADD
HZ_MEM = 15608          # Hetzner's MemTotal, MiB; nproc 8


def hz_config(concurrent=2, cpu=4, memory=6144, main_max=2, small_max=2, slots=True, extra=''):
    """Hetzner's config: two sets of the top [docker] slot (cpu, memory), [slots] for that slot (or none)"""
    text = (TOP_TEMPLATE % dict(concurrent=concurrent)).replace('cpu = 8\n', 'cpu = %d\n' % cpu, 1) \
        .replace('memory = 12288\n', 'memory = %d\n' % memory, 1) \
        .replace('slot-cpus = 8', 'slot-cpus = %d' % cpu).replace('slot-memory-mib = 12288', 'slot-memory-mib = %d' % memory)
    text += SET_TEMPLATE % ('test-hz-main', main_max) + extra + SET_TEMPLATE % ('test-hz-small', small_max)
    if not slots:
        a, b = text.split('\n[slots]\n')
        text = a + '\n' + b.split('slot-memory-mib = %d\n' % memory, 1)[1]
    return text


class DvRender(Render):
    """d81-root --dvitest-only, on a host of nproc 8 and MemTotal HZ_MEM (MEM) MiB"""

    def __init__(self, test, old=HZ_OLD, new=HZ_NEW, config=None, nproc=8, mem=HZ_MEM, uids=None, **kw):
        super().__init__(test, old=old, new=new, config=hz_config() if config is None else config, nproc=nproc,
                         uids={'ci-rs': 1400, 'dvtest': 1500} if uids is None else uids, **kw)
        for name, value in (('mem_total', lambda bc, c: mem),
                            ('dropin', lambda bc, uid: os.path.join(self.root, 'etc/user-%d.slice.d.conf' % uid)),
                            ('REAPER_CONF', os.path.join(self.root, 'etc/dvt-reaper.conf'))):
            p = mock.patch.object(self.m, name, value, create=True)
            p.start()
            test.addCleanup(p.stop)

    def installed(self, con=2, cpu=4, mem=6144, user='dvtest'):
        """what root-change.sh writes for a slot of CPU cpus and MEM MiB: the slice drop-in and the reaper's config"""
        self.write('etc/user-1500.slice.d.conf', '[Slice]\nMemorySwapMax=0\nMemoryMax=%dM\nCPUQuota=800%%\n'
                   % (con * mem))
        self.write('etc/dvt-reaper.conf', 'DVTEST_USER=%s\nDVTEST_UID=1500\nMAX_MIN=95\nUNCLAIMED_MIN=5\n'
                   'SLOT_CPUS=%d\nSLOT_MEMORY_MIB=%d\n' % (user, cpu, mem))

    def run(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = self.m.main(['--dvitest-only', os.path.join(self.root, 'new.conf'),
                              os.path.join(self.root, 'config.toml'), self.out] + list(extra))
        return rc, out.getvalue() + err.getvalue()

    def texts(self, *extra):
        rc, out = self.run(*extra)
        self.test.assertEqual(rc, 0, out)
        self.test.assertEqual(sorted(os.listdir(self.out)), ['root-change.sh', 'root-undo.sh'])
        texts = []
        for name in ('root-change.sh', 'root-undo.sh'):
            with open(os.path.join(self.out, name), 'rb') as f:
                data = f.read()
            self.test.assertIn('%s sha256 %s' % (name, sha(data)), out)
            self.test.assertIn(self.m.operator_line(os.path.join(self.out, name), sha(data), 'ci-rs'), out)
            texts.append(data.decode('utf-8', 'surrogateescape'))
        self.output = out
        return texts

    def check(self, cfg):
        self.write('installed.toml', cfg)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = self.m.main(['--check', '--dvitest-only', os.path.join(self.root, 'installed.toml')])
        return rc, out.getvalue() + err.getvalue()


class DvitestOnly(unittest.TestCase):
    """--dvitest-only: names no set or label; root installs nothing but the three dvitest lines"""

    def refused(self, cases):
        for name, kw in cases:
            with self.subTest(name):
                r = DvRender(self, **kw)
                rc, out = r.run()
                self.assertEqual(rc, 1, out)
                self.assertIn('REFUSE', out)
                self.assertEqual(os.listdir(r.out), [])

    def test_control_it_renders_the_change_and_the_undo_only(self):
        r = DvRender(self)
        change, undo = r.texts()
        self.assertEqual(heredocs(change)[next(k for k in heredocs(change) if k.startswith('END_HOST_CONF_'))],
                         HZ_NEW)
        self.assertEqual(heredocs(undo)[next(k for k in heredocs(undo) if k.startswith('END_HOST_CONF_'))], HZ_OLD)
        slice_ = heredocs(change)[next(k for k in heredocs(change) if k.startswith('END_SLICE_'))]
        self.assertEqual(slice_, '[Slice]\nMemorySwapMax=0\nMemoryMax=12288M\nCPUQuota=800%\n')
        self.assertEqual(heredocs(change)[next(k for k in heredocs(change) if k.startswith('END_TMPFILES_'))], TMPFILES)
        self.assertIn('dvitest slot: 4 cpus, 6144 MiB; reserve 3072 MiB', r.output)
        self.assertNotIn('go-live', r.output)
        told = r.output[r.output.index('The change turns dvitest on'):]
        for name in ('test-hz-main', 'test-hz-small'):      # what the operator is told names no set or label
            self.assertNotIn(name, told)
        for text in (change, undo):
            self.assertEqual(subprocess.run(['bash', '-n'], input=text, text=True).returncode, 0)

    def test_the_undo_takes_only_the_host_config_of_before_or_after(self):
        change, undo = DvRender(self).texts()
        self.assertIn('case $(hc) in "$OLD"|"$NEW") ;;', undo)
        self.assertIn('OLD=%s\nNEW=%s\n' % (sha(HZ_OLD), sha(HZ_NEW)), undo)
        self.assertNotIn('"$LIVE"', undo)

    def test_a_new_host_config_with_any_other_byte_changed_is_refused(self):
        self.refused((('a set name', dict(new=HZ_NEW.replace('MAIN_SET=test-hz-main', 'MAIN_SET=test-hz-x'))),
                      ('a label', dict(new=HZ_NEW.replace('SMALL_LABEL=test-hz-small-label', 'SMALL_LABEL=x'))),
                      ('a comment', dict(new='# x\n' + HZ_NEW)),
                      ('the three lines in another order',
                       dict(new=HZ_OLD + 'HOST_RESERVE_MIB=3072\nDVITEST=on\nDVTEST_USER=dvtest\n')),
                      ('a fourth line', dict(new=HZ_NEW + 'RS_HEALTH_PORT=1\n')),
                      ('a line missing', dict(new=HZ_OLD + 'DVITEST=on\nHOST_RESERVE_MIB=3072\n')),
                      ('the lines inside', dict(new=HZ_OLD.replace('SMALL_SET', HZ_ADD + 'SMALL_SET'))),
                      ('no final newline', dict(new=HZ_NEW[:-1]))))

    def test_today_s_host_config_with_no_final_newline(self):
        r = DvRender(self, old=HZ_OLD[:-1], new=HZ_OLD + HZ_ADD)      # a newline added, then the three lines
        change, undo = r.texts()
        self.assertEqual(heredocs(undo)[next(k for k in heredocs(undo) if k.startswith('END_HOST_CONF_'))],
                         HZ_OLD)     # the here-document's newline; `unpack ... 1` cuts it
        self.assertIn('unpack HOST_CONF %s 1' % sha(HZ_OLD[:-1]), undo)
        self.refused((('joined to the last line', dict(old=HZ_OLD[:-1], new=HZ_OLD[:-1] + HZ_ADD)),))

    def test_dvitest_off_or_a_reserve_below_1024_is_refused(self):
        self.refused((('DVITEST=off', dict(new=HZ_NEW.replace('DVITEST=on', 'DVITEST=off'),
                                           config=hz_config().replace('dvitest = "on"', 'dvitest = "off"'))),
                      ('reserve 1023', dict(new=HZ_NEW.replace('HOST_RESERVE_MIB=3072', 'HOST_RESERVE_MIB=1023'))),
                      ('reserve 0', dict(new=HZ_NEW.replace('HOST_RESERVE_MIB=3072', 'HOST_RESERVE_MIB=0')))))
        r = DvRender(self, new=HZ_NEW.replace('HOST_RESERVE_MIB=3072', 'HOST_RESERVE_MIB=1024'))     # control
        self.assertEqual(r.run()[0], 0)

    def test_today_s_host_config_already_with_dvitest_or_an_extra_set_is_refused(self):
        for key in ('DVITEST=off\n', 'HOST_RESERVE_MIB=3072\n', 'DVTEST_USER=dvtest\n', 'EXTRA1_SET=test-hz-x\n'):
            with self.subTest(key):
                self.refused(((key, dict(old=HZ_OLD + key, new=HZ_OLD + key + HZ_ADD)),))
        # the extra set also in the config (agree holds): only the dvitest-only rule refuses it
        self.refused((('an extra set the config has', dict(old=HZ_OLD + 'EXTRA1_SET=test-hz-x\n',
                                                            new=HZ_OLD + 'EXTRA1_SET=test-hz-x\n' + HZ_ADD,
                                                            config=hz_config(extra=SET_TEMPLATE % ('test-hz-x', 1)))),))

    def test_a_dvtest_user_that_is_another_account_is_refused(self):
        self.refused((('RS_USER', dict(new=HZ_NEW.replace('DVTEST_USER=dvtest', 'DVTEST_USER=ci-rs'))),
                      ('root', dict(new=HZ_NEW.replace('DVTEST_USER=dvtest', 'DVTEST_USER=root'))),
                      ('uid 0', dict(uids={'ci-rs': 1400, 'dvtest': 0}))))

    def test_a_config_that_is_not_the_host_config_s_is_refused(self):
        self.refused((('a Docker set', dict(config=hz_config(extra='\n[scaleset.docker]\ndaemon-mode = "dind"\n'
                                                                    'dind-cpu = 1\ndind-memory = 1024\n'))),
                      ('another set', dict(config=hz_config().replace('test-hz-small', 'test-hz-y'))),
                      ('no [slots]', dict(config=hz_config(slots=False))),
                      ('[slots] dvitest off', dict(config=hz_config().replace('dvitest = "on"', 'dvitest = "off"'))),
                      ('slot-memory-mib not the largest',
                       dict(config=hz_config().replace('slot-memory-mib = 6144', 'slot-memory-mib = 4096')))))

    def test_a_config_over_the_budget_is_refused(self):
        self.refused((('cpu: 3 x 4 > 8', dict(config=hz_config(concurrent=3))),
                      ('memory: 2 x 6144 + 4096 > 15608',
                       dict(new=HZ_NEW.replace('HOST_RESERVE_MIB=3072', 'HOST_RESERVE_MIB=4096'))),
                      ('memory: a smaller host', dict(mem=15000))))
        rc, out = DvRender(self).run()      # control
        self.assertEqual(rc, 0, out)
        self.assertIn('cpu: 2 x 4 = 8 <= 8', out)
        self.assertIn('memory: 2 x 6144 + 3072 = 15360 MiB <= 15608 MiB', out)

    def test_the_two_modes_do_not_take_each_other_s_pairs(self):
        r = DvRender(self, old=OLD, new=NEW, config=probe_x(), nproc=32, mem=124071)
        rc, out = r.run()
        self.assertEqual(rc, 1, out)
        self.assertEqual(os.listdir(r.out), [])
        r = Render(self, old=HZ_OLD, new=HZ_NEW, config=hz_config(), nproc=8)
        rc, out = r.run()
        self.assertEqual(rc, 1, out)
        self.assertIn('not the approved cutover', out)
        self.assertEqual(os.listdir(r.out), [])

    def test_it_starts_no_program_and_writes_only_its_two_files(self):
        r = DvRender(self)
        before = sorted(os.path.join(d, f) for d, _, fs in os.walk(r.root) for f in fs)
        boom = mock.Mock(side_effect=AssertionError('a program was started'))
        with mock.patch.object(subprocess, 'Popen', boom), mock.patch.object(os, 'system', boom), \
                mock.patch.object(os, 'execv', boom), mock.patch.object(os, 'fork', boom):
            rc, out = r.run()
        self.assertEqual(rc, 0, out)
        after = sorted(os.path.join(d, f) for d, _, fs in os.walk(r.root) for f in fs)
        self.assertEqual(sorted(set(after) - set(before)),
                         [os.path.join(r.out, n) for n in ('root-change.sh', 'root-undo.sh')])
        boom.assert_not_called()

    def test_check(self):
        r = DvRender(self, old=HZ_NEW)
        r.installed()
        rc, out = r.check(hz_config())
        self.assertEqual(rc, 0, out)
        self.assertIn('GREEN', out)
        # each case fires one rule only: the config agrees with the host config (budget-check's agree) and fits
        for name, host, cfg in (('an extra set', HZ_NEW + 'EXTRA1_SET=test-hz-x\n', hz_config(extra=SET_TEMPLATE % ('test-hz-x', 1))),
                                ('DVITEST off', HZ_NEW.replace('DVITEST=on', 'DVITEST=off'),
                                 hz_config().replace('dvitest = "on"', 'dvitest = "off"')),
                                ('no reserve', HZ_NEW.replace('HOST_RESERVE_MIB=3072\n', ''), hz_config()),
                                ('reserve 1023', HZ_NEW.replace('=3072', '=1023'), hz_config()),
                                ('reserve 03072', HZ_NEW.replace('=3072', '=03072'), hz_config()),
                                ('no DVTEST_USER', HZ_NEW.replace('DVTEST_USER=dvtest\n', ''), hz_config()),
                                ('over the budget', HZ_NEW, hz_config(concurrent=3)),     # installed() for 3 below
                                ('not the host config\'s', HZ_NEW, hz_config().replace('test-hz-small', 'test-hz-y'))):
            with self.subTest(name):
                r.write('etc/host.conf', host)
                r.installed(con=3 if name == 'over the budget' else 2)
                rc, out = r.check(cfg)
                self.assertEqual(rc, 1, out)
                self.assertIn('RED', out)
        r.installed()
        r.write('etc/host.conf', HZ_NEW)
        rc, out = r.check(hz_config())      # control: GREEN again
        self.assertEqual(rc, 0, out)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = r.m.main(['--check', os.path.join(r.root, 'installed.toml')])     # the D81 rules: RED
        self.assertEqual(rc, 1)

    def test_check_reads_back_the_slot_root_installed(self):
        """review r1, Opus P2-1: the render took the slot from the config it was given; a config installed later with
        another slot leaves dvitest a slice and a reaper limit the broker does not count: RED"""
        r = DvRender(self, old=HZ_NEW)
        drop_red, reaper_red = r'(?m)^RED dvtest slice drop-in ', r'(?m)^RED .*dvt-reaper\.conf has '
        r.installed(mem=4096)                          # control: what root wrote is that slot
        rc, out = r.check(hz_config(memory=4096))
        self.assertEqual(rc, 0, out)
        self.assertNotRegex(out, drop_red)
        self.assertNotRegex(out, reaper_red)
        # review r1 code, Opus P2-2: only the drop-in's CONTENT is wrong (the reaper is right): its own RED line
        r.installed(mem=6144)
        r.write('etc/dvt-reaper.conf', 'DVTEST_USER=dvtest\nSLOT_CPUS=4\nSLOT_MEMORY_MIB=4096\n')
        rc, out = r.check(hz_config(memory=4096))      # 03 real installed 2 x 4/4096 after a 6144 render
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, drop_red)
        self.assertNotRegex(out, reaper_red)
        for name, kw in (('the reaper\'s slot', dict(mem=4096, cpu=2)), ('another dvtest user', dict(mem=4096, user='x'))):
            with self.subTest(name):
                r.installed(**kw)                      # the drop-in is right: only the reaper's line is RED
                rc, out = r.check(hz_config(memory=4096))
                self.assertEqual(rc, 1, out)
                self.assertRegex(out, reaper_red)
                self.assertNotRegex(out, drop_red)
        r.installed(mem=4096)
        os.unlink(os.path.join(r.root, 'etc/user-1500.slice.d.conf'))
        rc, out = r.check(hz_config(memory=4096))      # no drop-in: the change has not run
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, drop_red)
        r2 = DvRender(self, old=HZ_NEW, uids={'ci-rs': 1400})
        r2.installed()
        rc, out = r2.check(hz_config())                # no dvtest user
        self.assertEqual(rc, 1, out)
        self.assertIn('the root change has not run', out)

    def test_the_way_back_names_the_runscaler_steps_around_the_undo(self):
        """review r1 code, Opus P2-1: the undo puts back a host config with no DVITEST while the installed config keeps
        dvitest on, which runner-start refuses; the steps around it are named, in order, where the operator reads them"""
        r = DvRender(self)
        _, undo = r.texts()
        stop, real, start = ('systemctl --user disable --now runscaler', 'bash ~/build/setup/03-runscaler.sh real',
                             'systemctl --user enable --now runscaler')
        tail = r.output[r.output.index('Only to go back'):]
        self.assertLess(tail.index(stop), tail.index(r.m.operator_line(os.path.join(r.out, 'root-undo.sh'),
                                                                        sha(undo.encode('utf-8', 'surrogateescape')),
                                                                        'ci-rs')))
        self.assertLess(tail.index('root-undo.sh'), tail.index(real))
        self.assertLess(tail.index(real), tail.index(start))
        done = [l for l in undo.splitlines() if l.startswith('echo "DONE')]
        self.assertEqual(len(done), 1, undo)
        self.assertIn(real, done[0])
        self.assertLess(done[0].index(real), done[0].index(start))
        _, d81_undo = Render(self).texts()               # control: the D81 way back is unchanged
        self.assertNotIn(real, d81_undo)

    def test_no_apparmor_profile_in_the_dvitest_only_change(self):
        """review r2 code, Opus P3-1: the change says it changes nothing else; a profile is not part of it"""
        r = DvRender(self)
        rc, out = r.run('--apparmor', os.path.join(r.root, 'profile'))
        self.assertEqual(rc, 2, out)
        self.assertIn('usage', out)
        self.assertEqual(os.listdir(r.out), [])
        rc, out = r.run()                                 # control: the same render without it
        self.assertEqual(rc, 0, out)

    def test_the_check_reads_the_paths_the_change_writes(self):
        """review r2 code, Opus P3-2: the tests point the check's reads at test files; the real paths it reads are the
        ones root-change.sh puts (with $U for dvtest's uid)"""
        change, _ = DvRender(self).texts()
        real = dvtlib.load(SCRIPT, 'd81_root')            # a fresh copy: DvRender patches its own
        puts = {l.split()[1].replace('$U', '1500') for l in change.splitlines() if l.startswith('put ')}
        self.assertIn(real.dropin(real.budget(), 1500), puts)
        self.assertIn(real.REAPER_CONF, puts)
        self.assertNotIn('/etc/x', puts)                  # control: a path it does not write

    def test_a_reserve_with_a_leading_zero_or_memtotal_unread_is_refused(self):
        self.refused((('reserve 03072', dict(new=HZ_NEW.replace('=3072', '=03072'))),
                      ('MemTotal not read', dict(mem=None))))


@unittest.skipUnless(sys.platform.startswith('linux') and os.geteuid() == 0 and shutil.which('setpriv'),
                     'executes the rendered root scripts: root on Linux (the container suite)')
class DvitestOnlyRootRun(unittest.TestCase):
    def setUp(self):
        w = self.w = RootWorld(self)
        self.p, self.put_host, self.host, self.run_script = w.p, w.put_host, w.host, w.run_script
        self.put_host(HZ_OLD)

    def test_the_change_and_the_way_back(self):
        change, undo = DvRender(self).texts()
        p = self.run_script(change)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.host(), HZ_NEW.encode())
        with open(self.p('etc/dvt-reaper.conf')) as f:
            self.assertEqual(f.read(), 'DVTEST_USER=dvtest\nDVTEST_UID=1500\nMAX_MIN=95\nUNCLAIMED_MIN=5\nSLOT_CPUS=4\n'
                                       'SLOT_MEMORY_MIB=6144\n')
        p = self.run_script(undo)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.host(), HZ_OLD.encode())

    def test_the_undo_refuses_any_other_host_config(self):
        change, undo = DvRender(self).texts()
        self.assertEqual(self.run_script(change).returncode, 0)
        for name, host in (('another edit', HZ_NEW + 'X=1\n'), ('the D81\'s', NEW)):
            with self.subTest(name):
                self.put_host(host)
                p = self.run_script(undo)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertIn('REFUSE', p.stderr)
                self.assertEqual(self.host(), host.encode())
        os.unlink(self.w.host_conf)       # review r1, Opus P3-1: no host config is not one of the two
        p = self.run_script(undo)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertFalse(os.path.lexists(self.w.host_conf))


if __name__ == '__main__':
    unittest.main()
