"""linux-docker/sbin/dvt-reaper, the pass (the D81 docker plan, A2b; 3.4 rule 4): the root timer's walk of dvtest's
`user-<uid>.slice` cgroup tree. Each populated dir named exactly `dvt-<run-id>` or `dvt-<run-id>.scope` (a unit or a
plain mkdir) is killed through its cgroup.kill when it has no live grant marker 5 min after its first sight, is past
95 min since its first sight, or has cpu.max or memory.max unset or above the slot. A marker
(/run/ci-slots/granted/<run-id>, the broker's, the golden form in fixtures/marker.golden) spares only the walked dir
whose path AND inode it names; a malformed one, a symlink, a FIFO, or one that names another path or inode spares
nothing. A marker folder that is missing or unreadable, or a read error on one marker, stops the no-marker rule
there (logged); the 95-min and limits rules still apply. Each cell has its control. Portable: a fake tree
(dvtlib.Tree), the reaper loaded with its host paths pointed into it."""
import contextlib
import errno
import fcntl
import io
import json
import os
import re
import signal
import threading
import time
import unittest
from unittest import mock

from tests.hetzner import dvtlib
from tests.hetzner.dvtlib import GOLDEN, SLOT_CPU, SLOT_MEM, MIB, Tree

T0 = 1800000000
MIN = 60
SCOPE = 'user@1001.service/app.slice/dvt-abc.scope'


class Golden(unittest.TestCase):
    def test_the_golden_marker_is_the_shared_bytes(self):
        """The one form the fork's writer cell produces byte for byte: the cgroup path relative to /sys/fs/cgroup, one
        space, the inode in decimal, a newline."""
        with open(GOLDEN, 'rb') as f:
            self.assertEqual(f.read(), b'/user.slice/user-1001.slice/user@1001.service/app.slice/dvt-r1a2b3.scope 4242\n')

    def test_the_reaper_reads_the_golden_file(self):
        with open(GOLDEN, 'rb') as f:
            data = f.read()
        m = dvtlib.load()
        self.assertEqual(m.parse_marker(data), ('/user.slice/user-1001.slice/user@1001.service/app.slice/dvt-r1a2b3.scope',
                                                4242))

    def test_other_forms_are_not_read(self):
        m = dvtlib.load()
        for bad in (b'/user.slice/user-1001.slice/dvt-a.scope 4242',                   # no newline
                    b'/user.slice/user-1001.slice/dvt-a.scope\t4242\n', b'/user.slice/user-1001.slice/dvt-a.scope  4242\n',
                    b'4242 /user.slice/user-1001.slice/dvt-a.scope\n', b'/user.slice/a b 4242\n',
                    b'/user.slice/user-1001.slice/dvt-a.scope 4242\n\n', b'/user.slice/user-1001.slice/dvt-a.scope 0x10\n',
                    b'user.slice/user-1001.slice/dvt-a.scope 4242\n', b'{"path": "/user.slice", "inode": 4242}\n', b''):
            self.assertIsNone(m.parse_marker(bad), bad)

    def test_a_marker_in_the_golden_form_spares_its_dir(self):
        """The pass reads the marker in the golden form (here with the walked dir's own path and inode)."""
        t = Tree(self)
        rel = t.cgroup('user@1001.service/app.slice/dvt-r1a2b3.scope')
        with open(GOLDEN, 'rb') as f:
            path, _ = f.read().decode().split(' ')
        self.assertEqual(path, rel)
        t.mark('r1a2b3', rel)
        t.reap(T0)
        t.reap(T0 + 10 * MIN)
        self.assertFalse(t.killed(rel))


class NoMarker(unittest.TestCase):
    def test_no_marker_at_5_min_is_killed(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        self.assertEqual(t.reap(T0)[0], 0)
        t.reap(T0 + 4 * MIN)
        self.assertFalse(t.killed(rel))          # control: 4 min -> kept
        rc, log = t.reap(T0 + 5 * MIN)
        self.assertEqual(rc, 0)
        self.assertTrue(t.killed(rel), log)
        self.assertIn('KILL', log)

    def test_a_mkdir_made_dvt_dir_with_a_process_is_killed(self):
        t = Tree(self)
        rel = t.cgroup('dvt-x')
        t.reap(T0)
        t.reap(T0 + 5 * MIN)
        self.assertTrue(t.killed(rel))

    def test_control_a_granted_scope_under_95_min_is_left_alone(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        t.mark('abc', rel)
        for m in (0, 5, 60, 94, 95):
            t.reap(T0 + m * MIN)
            self.assertFalse(t.killed(rel), m)

    def test_an_empty_cgroup_is_never_killed(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE, populated=False, cpu='max 100000\n')
        t.reap(T0)
        t.reap(T0 + 200 * MIN)
        self.assertFalse(t.killed(rel))

    def test_an_unreadable_events_file_counts_as_populated(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        os.remove(t.cg + rel + '/cgroup.events')
        os.mkdir(t.cg + rel + '/cgroup.events')
        t.reap(T0)
        t.reap(T0 + 5 * MIN)
        self.assertTrue(t.killed(rel))


class Bound(unittest.TestCase):
    def test_past_95_min_is_killed_at_the_next_pass(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        t.mark('abc', rel)
        t.reap(T0)
        t.reap(T0 + 95 * MIN)
        self.assertFalse(t.killed(rel))          # control: at 95 min, kept
        rc, log = t.reap(T0 + 96 * MIN)
        self.assertTrue(t.killed(rel), log)

    def test_older_than_sets_the_bound_for_one_pass(self):
        """`--older-than 60`: a granted scope first seen more than 60 s before is killed, one first seen 31 s before is
        kept (D2d's drill on every timing the timer allows: Drill)."""
        t = Tree(self)
        old = t.cgroup('user@1001.service/app.slice/dvt-old.scope')
        t.mark('old', old)
        t.reap(T0)
        new = t.cgroup('user@1001.service/app.slice/dvt-new.scope')
        t.mark('new', new)
        t.reap(T0 + 90)
        rc, log = t.reap(T0 + 2 * MIN + 1, '--older-than', '60')
        self.assertEqual(rc, 0, log)
        self.assertTrue(t.killed(old), log)
        self.assertFalse(t.killed(new), log)

    def test_older_than_takes_whole_seconds_only(self):
        t = Tree(self)
        for bad in (['--older-than'], ['--older-than', 'x'], ['--older-than', '-1'], ['--older-than', '1;id'],
                    ['--bogus']):
            rc, log = t.reap(T0, *bad)
            self.assertEqual(rc, 2, bad)


class Limits(unittest.TestCase):
    def check(self, cpu, mem, killed):
        t = Tree(self)
        rel = t.cgroup(SCOPE, cpu=cpu, mem=mem)
        t.mark('abc', rel)
        rc, log = t.reap(T0)
        self.assertEqual(t.killed(rel), killed, log)

    def test_equal_to_the_slot_is_kept(self):
        self.check(SLOT_CPU, SLOT_MEM, False)

    def test_below_the_slot_is_kept(self):
        self.check('400000 100000\n', '%d\n' % (4096 * MIB), False)

    def test_cpu_above_the_slot_is_killed(self):
        self.check('800001 100000\n', SLOT_MEM, True)

    def test_memory_above_the_slot_is_killed(self):
        self.check(SLOT_CPU, '%d\n' % (12288 * MIB + 1), True)

    def test_cpu_unset_is_killed(self):
        self.check('max 100000\n', SLOT_MEM, True)

    def test_memory_unset_is_killed(self):
        self.check(SLOT_CPU, 'max\n', True)

    def test_an_unreadable_limit_is_logged_and_kept(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE, cpu=None, mem=None)
        os.mkdir(t.cg + rel + '/cpu.max')                    # a read fails, also as root
        with open(t.cg + rel + '/memory.max', 'w') as f:
            f.write('not a number\n')
        t.mark('abc', rel)
        rc, log = t.reap(T0)
        self.assertFalse(t.killed(rel), log)
        self.assertIn('cpu.max', log)
        self.assertIn('memory.max', log)


class Names(unittest.TestCase):
    def test_a_dir_not_named_dvt_is_untouched(self):
        t = Tree(self)
        rels = [t.cgroup(n, cpu='max 100000\n') for n in ('user@1001.service/app.slice/x.scope', 'dvtx-a.scope',
                                                           'user@1001.service/app.slice', 'xdvt-a.scope', 'DVT-a.scope')]
        t.reap(T0)
        t.reap(T0 + 200 * MIN)
        for rel in rels:
            self.assertFalse(t.killed(rel), rel)

    def test_a_name_with_a_space_or_a_command_is_skipped_with_no_shell(self):
        t = Tree(self)
        here = os.getcwd()
        os.chdir(t.root)
        self.addCleanup(os.chdir, here)
        rels = [t.cgroup(n) for n in ('dvt-a b.scope', 'dvt-$(touch x).scope', 'dvt-`touch x`', 'dvt-a;touch x',
                                      'dvt-A.scope', 'dvt-' + 'a' * 65 + '.scope', 'dvt-.scope', 'dvt-a.scope.x')]
        t.reap(T0)
        rc, log = t.reap(T0 + 200 * MIN)
        self.assertEqual(rc, 0, log)
        for rel in rels:
            self.assertFalse(t.killed(rel), rel)
        self.assertFalse(os.path.lexists(os.path.join(t.root, 'x')))
        self.assertEqual(log.count('SKIP'), len(rels), log)
        self.assertNotIn('sh:', log)
        self.assertNotIn('not found', log)

    def test_the_longest_run_id_is_acted_on(self):
        t = Tree(self)
        rel = t.cgroup('dvt-' + 'a' * 64 + '.scope')
        t.reap(T0)
        t.reap(T0 + 5 * MIN)
        self.assertTrue(t.killed(rel))


class Markers(unittest.TestCase):
    def spares(self, t, rel):
        t.reap(T0)
        rc, log = t.reap(T0 + 5 * MIN)
        return not t.killed(rel), log

    def test_control_a_right_marker_spares(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        t.mark('abc', rel)
        self.assertTrue(self.spares(t, rel)[0])

    def test_a_marker_naming_a_path_outside_the_slice_spares_nothing_and_nothing_outside_is_written(self):
        for form in ('%s %d\n', '/sys/fs/cgroup%s %d\n'):
            t = Tree(self)
            rel = t.cgroup(SCOPE)
            out = t.cgroup('/system.slice/x.service')
            t.mark('abc', raw=(form % (out, t.ino(out))).encode())
            before = t.snapshot()
            spared, log = self.spares(t, rel)
            self.assertFalse(spared, (form, log))
            self.assertEqual(t.snapshot(), before)

    def test_another_path_with_the_dir_s_inode_spares_nothing(self):
        for path in ('/system.slice/x.service', '/sys/fs/cgroup%s', '%s/', '%s/.', '/user.slice/../user.slice/user-1001.slice/%s'):
            t = Tree(self)
            rel = t.cgroup(SCOPE)
            t.mark('abc', raw=('%s %d\n' % (path.replace('%s', rel) if '%s' in path else path, t.ino(rel))).encode())
            self.assertFalse(self.spares(t, rel)[0], path)

    def test_a_malformed_marker_spares_nothing(self):
        for raw in (b'garbage', b'', b'%s\n', b'x' * 300):
            t = Tree(self)
            rel = t.cgroup(SCOPE)
            t.mark('abc', raw=raw.replace(b'%s', rel.encode()))
            self.assertFalse(self.spares(t, rel)[0], raw)

    def test_an_over_long_marker_spares_nothing(self):
        """At most 256 bytes are read: a RIGHT marker (its dir's path and inode) of 257 bytes or more spares nothing.
        Control: the same form at 256 bytes spares."""
        for size, spared in ((256, True), (257, False), (300, False)):
            t = Tree(self)
            pad = ''
            for _ in range(5):      # the pad that makes the line SIZE bytes (the inode's digits may differ per dir)
                rel = t.cgroup('user@1001.service/p%s.slice/dvt-abc.scope' % pad)
                line = ('%s %d\n' % (rel, t.ino(rel))).encode()
                if len(line) == size:
                    break
                pad += 'p' * (size - len(line))
            self.assertEqual(len(line), size)
            t.mark('abc', raw=line)
            got, log = self.spares(t, rel)
            self.assertEqual(got, spared, (size, log))

    def test_the_right_path_with_another_inode_spares_nothing(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        t.mark('abc', rel, ino=t.ino(rel) + 1)
        self.assertFalse(self.spares(t, rel)[0])

    def test_another_dir_s_marker_spares_nothing(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        other = t.cgroup('user@1001.service/app.slice/dvt-abc')     # the plain mkdir of the same run-id
        t.mark('abc', other)
        spared, log = self.spares(t, rel)
        self.assertFalse(spared)
        self.assertFalse(t.killed(other))

    def test_a_symlink_marker_spares_nothing(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        right = t.mark('elsewhere', rel)
        os.symlink(right, os.path.join(t.markers, 'abc'))
        self.assertFalse(self.spares(t, rel)[0])

    def test_a_fifo_marker_spares_nothing_and_the_pass_does_not_wait(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        os.mkfifo(os.path.join(t.markers, 'abc'))
        t0 = time.monotonic()
        spared, log = self.spares(t, rel)
        self.assertFalse(spared, log)
        self.assertLess(time.monotonic() - t0, 5)

    def test_a_fifo_that_holds_a_right_line_spares_nothing(self):
        """Not a regular file: a FIFO whose writer has put the dir's right line in it spares nothing."""
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        p = os.path.join(t.markers, 'abc')
        os.mkfifo(p)
        r = os.open(p, os.O_RDONLY | os.O_NONBLOCK)
        w = os.open(p, os.O_WRONLY)
        self.addCleanup(os.close, r)
        self.addCleanup(os.close, w)
        os.write(w, ('%s %d\n' % (rel, t.ino(rel))).encode())
        spared, log = self.spares(t, rel)
        self.assertFalse(spared, log)

    def test_an_eio_on_one_marker_stops_its_no_marker_kill(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        other = t.cgroup('user@1001.service/app.slice/dvt-def.scope')
        t.mark('abc', rel)
        real = t.m.open_marker

        def fails(dfd, name):
            if name == 'abc':
                raise OSError(errno.EIO, 'Input/output error')
            return real(dfd, name)
        with mock.patch.object(t.m, 'open_marker', fails):
            spared, log = self.spares(t, rel)
        self.assertTrue(spared, log)
        self.assertIn('abc', log)
        self.assertTrue(t.killed(other), log)     # control: the next dir, no marker, no error -> killed

    def test_an_eio_does_not_stop_the_bound(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)

        def fails(dfd, name):
            raise OSError(errno.EIO, 'Input/output error')
        with mock.patch.object(t.m, 'open_marker', fails):
            t.reap(T0)
            t.reap(T0 + 96 * MIN)
        self.assertTrue(t.killed(rel))


class MarkerDir(unittest.TestCase):
    def check(self, t):
        fresh = t.cgroup(SCOPE)
        t.reap(T0)
        rc, log = t.reap(T0 + 5 * MIN)
        self.assertFalse(t.killed(fresh), log)
        self.assertIn(t.markers, log)
        old = t.cgroup('user@1001.service/app.slice/dvt-old.scope')
        t.reap(T0 + 6 * MIN)
        t.reap(T0 + 102 * MIN)
        self.assertTrue(t.killed(old))      # the bound still holds
        return log

    def test_a_missing_marker_dir_kills_nothing_by_the_no_marker_rule(self):
        t = Tree(self)
        os.rmdir(t.markers)
        self.check(t)

    def test_a_marker_dir_that_is_not_a_dir_kills_nothing_by_the_no_marker_rule(self):
        t = Tree(self)
        os.rmdir(t.markers)
        with open(t.markers, 'w') as f:
            f.write('x')
        self.check(t)

    def test_an_unreadable_marker_dir_kills_nothing_by_the_no_marker_rule(self):
        t = Tree(self)

        def refused():
            raise PermissionError(errno.EACCES, 'Permission denied')
        with mock.patch.object(t.m, 'open_markers', refused):
            self.check(t)

    def test_control_the_dir_present_and_no_marker_kills_at_5_min(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        t.reap(T0)
        t.reap(T0 + 5 * MIN)
        self.assertTrue(t.killed(rel))


class State(unittest.TestCase):
    def test_the_first_sight_folder_is_root_s_0700(self):
        t = Tree(self)
        t.cgroup(SCOPE)
        t.reap(T0)
        st = os.lstat(t.state)
        self.assertEqual(st.st_mode & 0o7777, 0o700)
        self.assertEqual(st.st_uid, os.geteuid())

    def test_a_dir_first_seen_late_gets_its_own_clock(self):
        t = Tree(self)
        t.reap(T0)
        rel = t.cgroup(SCOPE)
        t.reap(T0 + 10 * MIN)
        t.reap(T0 + 14 * MIN)
        self.assertFalse(t.killed(rel))
        t.reap(T0 + 15 * MIN)
        self.assertTrue(t.killed(rel))

    def test_a_kill_writes_only_the_walked_dir_s_cgroup_kill(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        before = t.snapshot()
        t.reap(T0)
        t.reap(T0 + 5 * MIN)
        self.assertTrue(t.killed(rel))
        self.assertEqual(t.snapshot(), before)


class Conf(unittest.TestCase):
    def refused(self, conf=None, mode=0o644):
        t = Tree(self, conf=conf or dvtlib.CONF)
        os.chmod(t.conf, mode)
        rel = t.cgroup(SCOPE, cpu='max 100000\n')
        rc, log = t.reap(T0)
        self.assertFalse(t.killed(rel))
        return rc, log

    def test_control_the_conf_passes(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE, cpu='max 100000\n')
        self.assertEqual(t.reap(T0)[0], 0)
        self.assertTrue(t.killed(rel))

    def test_a_conf_writable_by_others_is_refused(self):
        for mode in (0o664, 0o646):
            rc, log = self.refused(mode=mode)
            self.assertEqual(rc, 1, log)
            self.assertIn('REFUSE', log)

    def test_a_missing_or_bad_key_is_refused(self):
        for conf in (dvtlib.CONF.replace('MAX_MIN=95\n', ''), dvtlib.CONF + 'MAX_MIN=95\n',
                     dvtlib.CONF.replace('SLOT_CPUS=8', 'SLOT_CPUS=0'), dvtlib.CONF.replace('DVTEST_UID=1001', 'DVTEST_UID=x'),
                     dvtlib.CONF.replace('DVTEST_USER=dvtest', 'DVTEST_USER=a b'), dvtlib.CONF + 'junk\n'):
            rc, log = self.refused(conf)
            self.assertEqual(rc, 1, (conf, log))


class Swap:
    """Replaces the dir at A by the dir at B (A moved aside) on the reaper's first open of a cgroup.events, and puts
    both back on its next open of A's own path, a cgroup.kill or a cgroup.threads: the replacement during the
    judgement that a path-based reader would judge B by and then kill A for."""

    def __init__(self, test, t, a, b):
        self.t, self.a, self.b, self.state = t, t.cg + a, t.cg + b, 0
        real_os, swap = os, self

        class Os:
            def __getattr__(self, k):
                return getattr(real_os, k)

            def open(self, path, *a, **kw):
                swap.hook(path)
                return real_os.open(path, *a, **kw)
        for name, value in (('os', Os()), ('open', self.builtin_open)):
            p = mock.patch.object(t.m, name, value, create=True)
            p.start()
            test.addCleanup(p.stop)
        test.addCleanup(self.back)

    def builtin_open(self, path, *a, **kw):
        self.hook(path)
        return open(path, *a, **kw)

    def hook(self, path):
        p = path if isinstance(path, str) else ''
        if self.state == 0 and p.endswith('cgroup.events'):
            os.rename(self.a, self.a + '.away')
            os.rename(self.b, self.a)
            self.state = 1
        elif self.state == 1 and (p == self.a or p.endswith(('cgroup.kill', 'cgroup.threads'))):
            self.back()

    def back(self):
        if self.state == 1:
            os.rename(self.a, self.b)
            os.rename(self.a + '.away', self.a)
            self.state = 2


class Pinned(unittest.TestCase):
    """Each dir is opened ONCE, relative to its parent's fd (O_DIRECTORY|O_NOFOLLOW at every component from the cgroup
    root down); its inode, cgroup.events, cpu.max, memory.max and cgroup.type are read through that fd, and it is killed
    through that fd: a dir replaced while it is judged is judged and killed as the one that was opened."""

    def test_a_dir_replaced_during_its_judgement_is_not_killed_for_the_stand_in_s_limits(self):
        t = Tree(self)
        a = t.cgroup(SCOPE)                                                    # within the slot
        b = t.cgroup('user@1001.service/other', cpu='max 100000\n')            # unset: a kill verdict if read
        s = Swap(self, t, a, b)
        rc, log = t.reap(T0)
        s.back()
        self.assertEqual(rc, 0, log)
        self.assertFalse(t.killed(a), log)
        self.assertFalse(t.killed(b), log)

    def test_control_the_swap_hook_lets_a_kill_through(self):
        t = Tree(self)
        a = t.cgroup(SCOPE, cpu='max 100000\n')
        b = t.cgroup('user@1001.service/other')
        s = Swap(self, t, a, b)
        rc, log = t.reap(T0)
        s.back()
        self.assertTrue(t.killed(a), log)

    def test_a_symlinked_slice_is_not_walked(self):
        t = Tree(self)
        top = t.cg + t.slice
        os.rename(top, t.cg + '/elsewhere')
        os.symlink(t.cg + '/elsewhere', top)
        rel = '/elsewhere/dvt-x'
        t.cgroup(rel, cpu='max 100000\n')
        rc, log = t.reap(T0)
        self.assertFalse(t.killed(rel), log)
        self.assertIn('user-1001.slice', log)

    def test_a_symlinked_component_below_the_slice_is_not_followed(self):
        t = Tree(self)
        rel = t.cgroup('/outside/dvt-y', cpu='max 100000\n')
        os.makedirs(t.cg + t.slice + '/user@1001.service')
        os.symlink(t.cg + '/outside', t.cg + t.slice + '/user@1001.service/app.slice')
        t.reap(T0)
        self.assertFalse(t.killed(rel))


class Lock(unittest.TestCase):
    """THE LOCK (review r4, Codex P2-2): D2d's drill (`--older-than 60`, by hand) and the timer's pass may overlap. A
    pass holds an exclusive flock of STATE/lock (root's 0700 STATE) for the whole pass; a second pass waits for it,
    at most LOCK_WAIT_S (30 s), then runs: so the drill always applies its own bound, and two passes never write the
    cursor, the round or a first sight at once. Not got in LOCK_WAIT_S: that pass does nothing (logged), exit 3."""

    def overlap(self):
        """the timer's pass A paused while it writes its cursor (after its first dir), then the drill B; A goes on once
        B waits for the lock (or, with no lock, once B is done) -> (results {A, B: rc or exception}, logs, the old
        and the new scope)"""
        t = Tree(self)
        old = t.cgroup('user@1001.service/app.slice/dvt-old.scope')
        t.mark('old', old)
        t.reap(T0)
        new = t.cgroup('user@1001.service/app.slice/dvt-new.scope')
        t.mark('new', new)
        t.reap(T0 + 90)
        a_paused, go_a, b_waits, b_done = (threading.Event() for _ in range(4))
        logs, res = {'A': [], 'B': []}, {}
        real_dump = json.dump

        def dump(value, f, *a, **kw):
            real_dump(value, f, *a, **kw)
            if threading.current_thread().name == 'A' and f.name.endswith('.new-cursor') and not a_paused.is_set():
                f.flush()
                a_paused.set()                    # A holds its pass, its .new-cursor written and not yet renamed
                self.assertTrue(go_a.wait(60), 'A was never let go')

        def log(*words):
            who = threading.current_thread().name
            logs.setdefault(who, []).append(' '.join(str(w) for w in words))
            if who == 'B' and words and words[0] == 'WAIT':
                b_waits.set()

        def run(who, args, done=None):
            try:
                res[who] = t.m.main(args)
            except BaseException as e:            # noqa: B036 (the cell reports what a pass raised)
                res[who] = e
            finally:
                if done:
                    done.set()
        with mock.patch.object(t.m.time, 'time', return_value=T0 + 2 * MIN + 1), \
                mock.patch.object(t.m.time, 'monotonic', return_value=T0 + 2 * MIN + 1), \
                mock.patch.object(t.m.json, 'dump', dump), mock.patch.object(t.m, 'log', log):
            a = threading.Thread(target=run, args=('A', []), name='A')
            a.start()
            self.assertTrue(a_paused.wait(60), 'A never wrote its cursor')
            b = threading.Thread(target=run, args=('B', ['--older-than', '60'], b_done), name='B')
            b.start()
            while not (b_waits.is_set() or b_done.is_set()):
                b_waits.wait(0.05)               # a state: B waits for the lock, or (no lock) B is done
            go_a.set()
            a.join(60)
            b.join(60)
        self.assertFalse(a.is_alive() or b.is_alive(), 'a pass did not end')
        return t, res, logs, old, new

    def test_the_drill_waits_for_the_timer_s_pass_then_applies_its_own_bound(self):
        t, res, logs, old, new = self.overlap()
        self.assertEqual(res, {'A': 0, 'B': 0}, logs)
        self.assertTrue(any(l.startswith('WAIT') for l in logs['B']), logs)      # B waited: the passes overlapped
        self.assertTrue(t.killed(old), logs)                                    # the drill's --older-than 60
        self.assertFalse(t.killed(new), logs)
        self.assertTrue(any(l.startswith('KILL') and old in l for l in logs['B']), logs)
        self.assertFalse(any(l.startswith('KILL') for l in logs['A']), logs)   # the timer's 95 min kills nothing

    def test_a_pass_that_cannot_get_the_lock_in_its_wait_does_nothing(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        t.reap(T0)
        fd = os.open(os.path.join(t.state, 'lock'), os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)        # another pass holds it
        with mock.patch.object(t.m, 'LOCK_WAIT_S', 0, create=True):
            rc, log = t.reap(T0 + 5 * MIN)
        self.assertEqual(rc, 3, log)
        self.assertIn('another pass holds', log)
        self.assertFalse(t.killed(rel), log)
        fcntl.flock(fd, fcntl.LOCK_UN)                          # control: released, the next pass kills it
        with mock.patch.object(t.m, 'LOCK_WAIT_S', 0, create=True):
            rc, log = t.reap(T0 + 5 * MIN)
        self.assertEqual(rc, 0, log)
        self.assertTrue(t.killed(rel), log)

    def test_the_lock_is_root_s_0600_in_the_state_folder_and_a_symlink_there_is_refused(self):
        t = Tree(self)
        t.reap(T0)
        st = os.lstat(os.path.join(t.state, 'lock'))
        self.assertEqual((st.st_uid, st.st_mode & 0o7777), (os.geteuid(), 0o600))
        os.unlink(os.path.join(t.state, 'lock'))
        victim = os.path.join(t.root, 'victim')
        os.symlink(victim, os.path.join(t.state, 'lock'))
        rc, log = t.reap(T0 + MIN)
        self.assertEqual(rc, 1, log)
        self.assertIn('REFUSE', log)
        self.assertFalse(os.path.lexists(victim))


class Drill(unittest.TestCase):
    """D2d's drill as the reaper's header states it (review r5, Codex P2): a claim older than the drill's wait is
    killed by `--older-than 60`, and one made less than its fresh bound before is kept, ON EVERY TIMING THE TIMER
    ALLOWS. An age counts from the reaper's first sight of the dir, and the timer's pass (dvt-reaper.timer: its
    OnUnitActiveSec and AccuracySec, then up to PASS_S of walk) may first see a dir that long after it is made; the
    drill may wait up to LOCK_WAIT_S for a timer pass that holds the lock. Control: the drill's wait before r5 (a
    claim older than 2 min) keeps a scope first seen 64 s after it was made."""
    SCOPE = 'user@1001.service/app.slice/dvt-%s.scope'

    @staticmethod
    def seconds(text):
        n, unit = re.fullmatch(r'([0-9]+)(min|s)', text).groups()
        return int(n) * (60 if unit == 'min' else 1)

    def stated(self):
        """-> (the drill's wait for the old claim, its bound for the fresh one), seconds, as the header states them"""
        with open(dvtlib.REAPER) as f:
            head = f.read()
        old = re.search(r'kills a claim older than ([0-9]+) min', head)
        fresh = re.search(r'keeps one made less than ([0-9]+) s before', head)
        self.assertTrue(old and fresh, "the reaper's header does not state the drill's two ages")
        return int(old.group(1)) * MIN, int(fresh.group(1))

    def unit(self, name, key):
        """KEY's value in linux-docker/config/NAME, seconds"""
        with open(os.path.join(os.path.dirname(dvtlib.REAPER), '..', 'config', name)) as f:
            return self.seconds(re.search(r'(?m)^%s=(\S+)$' % key, f.read()).group(1))

    def late(self, m):
        """the latest first sight of a dir after it is made: the timer's interval and accuracy, then a pass's walk"""
        timer = 'dvt-reaper.timer'
        return self.unit(timer, 'OnUnitActiveSec') + self.unit(timer, 'AccuracySec') + m.PASS_S

    def drill(self, wait, fresh_age, first_sight, lock_wait, early=0):
        """the old claim made at T0 and first seen FIRST_SIGHT later (each timer pass after it keeps that sight), the
        fresh one made FRESH_AGE before the operator's line at T0 + WAIT and first seen EARLY before it was made (a
        pass that started before it and saw it as it walked), the drill's pass after LOCK_WAIT -> (the tree, its log,
        the old and the fresh scope)"""
        t = Tree(self)
        old = t.cgroup(self.SCOPE % 'old')
        t.mark('old', old)
        at, line = T0 + first_sight, T0 + wait
        while at < line - fresh_age - early:
            self.assertEqual(t.reap(at)[0], 0)
            at += MIN
        new = t.cgroup(self.SCOPE % 'new')
        t.mark('new', new)
        self.assertEqual(t.reap(line - fresh_age - early)[0], 0)
        rc, log = t.reap(line + lock_wait, '--older-than', '60')
        self.assertEqual(rc, 0, log)
        return t, log, old, new

    def test_the_drill_s_wait_kills_a_claim_first_seen_late_and_keeps_the_fresh_one(self):
        wait, fresh = self.stated()
        m = dvtlib.load()
        for lock_wait in (0, m.LOCK_WAIT_S):
            with self.subTest(lock_wait=lock_wait):
                t, log, old, new = self.drill(wait, fresh - 1, self.late(m), lock_wait)
                self.assertTrue(t.killed(old), log)
                self.assertFalse(t.killed(new), log)

    def test_a_fresh_claim_first_seen_pass_s_before_it_was_made_is_kept(self):
        """review r6, Opus P3-2: a first sight is stamped with the START of the pass that makes it, so a claim made
        while a pass walks is first seen up to PASS_S before it was made; made less than the fresh bound before the
        line, it is still kept, at each lock wait. The drill can wait only for the pass that saw the claim (the
        timer's next pass starts its interval after that one, past the line: asserted), and that pass ends at most
        TimeoutStartSec after it started: the drill's wait ends there"""
        wait, fresh = self.stated()
        m = dvtlib.load()
        run = self.unit('dvt-reaper.service', 'TimeoutStartSec')
        every = self.unit('dvt-reaper.timer', 'OnUnitActiveSec')
        for lock_wait in (0, m.LOCK_WAIT_S):
            for age in (0, fresh - 1):
                with self.subTest(lock_wait=lock_wait, age=age):
                    sight, line = T0 + wait - age - m.PASS_S, T0 + wait
                    self.assertGreater(sight + every, line)
                    t, log, old, new = self.drill(wait, age, self.late(m), min(lock_wait, max(0, sight + run - line)),
                                                  early=m.PASS_S)
                    self.assertTrue(t.killed(old), log)
                    self.assertFalse(t.killed(new), log)

    def test_control_the_wait_before_r5_keeps_a_claim_first_seen_64_s_late(self):
        t, log, old, new = self.drill(2 * MIN + 1, 10, 64, 0)
        self.assertFalse(t.killed(old), log)
        self.assertFalse(t.killed(new), log)


class Bounded(unittest.TestCase):
    """A pass examines at most MAX_DIRS dirs (any dir it walks), in one stable order (sorted names, parents first), and
    the next pass goes on after the last one it examined; at the end of the tree the walk starts again. Each first sight
    is saved as it is made (one file per dir, one rename), so a pass cut part way keeps the sights it made."""

    def test_a_pass_examines_at_most_max_dirs_and_the_next_pass_goes_on(self):
        t = Tree(self)
        rels = [t.cgroup('user@1001.service/app.slice/dvt-r%d.scope' % i) for i in range(7)]
        with mock.patch.object(t.m, 'MAX_DIRS', 4, create=True):
            for m in (0, 1, 2):                  # 4 dirs: user@, app.slice, r0, r1; then r2..r5; then r6, the end
                t.reap(T0 + m * MIN)
            rc, log = t.reap(T0 + 5 * MIN)       # user@, app.slice, r0, r1 again: r0 and r1 are 5 min old
            self.assertEqual([t.killed(r) for r in rels], [True, True] + [False] * 5, log)
            rc, log = t.reap(T0 + 6 * MIN)       # r2..r5: first seen at +1 min
            self.assertEqual([t.killed(r) for r in rels], [True] * 6 + [False], log)
            t.reap(T0 + 7 * MIN)                 # r6: first seen at +2 min, the end of the walk
            self.assertTrue(t.killed(rels[6]))

    def test_first_sights_survive_a_pass_cut_part_way(self):
        t = Tree(self)
        rels = [t.cgroup('user@1001.service/app.slice/dvt-r%d.scope' % i) for i in range(4)]
        real, calls = t.m.populated, []

        def cut(*a):
            calls.append(a)
            if len(calls) == 3:
                raise SystemExit('the pass is stopped (TimeoutStartSec)')
            return real(*a)
        with mock.patch.object(t.m, 'populated', cut):
            with self.assertRaises(SystemExit):
                t.reap(T0)
        # r0..r2 were seen before the cut (r2's sight, then the cut); r3 never. The cursor is after r1 (the last dir
        # examined to its end): this pass goes on at r2, then r3 (its first sight), the end of the round
        rc, log = t.reap(T0 + 5 * MIN)
        self.assertEqual([t.killed(r) for r in rels], [False, False, True, False], log)
        rc, log = t.reap(T0 + 5 * MIN)    # the next round: r0 and r1 by their sights before the cut
        self.assertEqual([t.killed(r) for r in rels], [True, True, True, False], log)

    def test_a_pass_cut_every_time_still_reaches_a_far_scope(self):
        """TimeoutStartSec stops EVERY pass at its third dvt dir: the cursor is saved after each dir it examined, so each
        pass goes on after the last one, and the far scope (the 12th) is reached and killed (no marker)"""
        t = Tree(self)
        rels = [t.cgroup('user@1001.service/app.slice/dvt-r%02d.scope' % i) for i in range(12)]
        real, calls = t.m.populated, []

        def cut(*a):
            calls.append(a)
            if len(calls) == 3:
                raise SystemExit('the pass is stopped (TimeoutStartSec)')
            return real(*a)
        with mock.patch.object(t.m, 'populated', cut):
            for i in range(20):
                del calls[:]
                try:
                    t.reap(T0 + i * MIN)
                except SystemExit:
                    pass
                if t.killed(rels[11]):
                    break
        self.assertTrue(t.killed(rels[11]), 'the 12th scope was never reached in 20 cut passes')

    def test_control_a_cut_before_any_dir_is_examined_moves_nothing(self):
        """the cut at the first dvt dir of every pass: no dir is examined to its end, so no pass goes on (the cell
        above is red for the right reason: progress comes from examined dirs only)"""
        t = Tree(self)
        rels = [t.cgroup('user@1001.service/app.slice/dvt-r%02d.scope' % i) for i in range(3)]

        def cut(*a):
            raise SystemExit('the pass is stopped (TimeoutStartSec)')
        with mock.patch.object(t.m, 'populated', cut):
            for i in range(10):
                try:
                    t.reap(T0 + i * MIN)
                except SystemExit:
                    pass
        self.assertEqual([t.killed(r) for r in rels], [False] * 3)

    def big_dir(self, t):
        for i in range(300):
            os.makedirs(t.cg + t.slice + '/user@1001.service/app.slice/x%03d' % i)

    def test_the_listing_of_a_dir_counts_against_the_pass_s_time(self):
        """a dir of 300 children, a clock that moves 1 s at each read, PASS_S 20: the pass reads at most a few dozen of
        its entries (the listing is in the budget, not before it), then ends, logged"""
        t = Tree(self)
        self.big_dir(t)
        real, pulled = os.scandir, [0]

        class Counted:
            def __init__(self, it):
                self.it = it

            def __iter__(self):
                return self

            def __next__(self):
                e = next(self.it)
                pulled[0] += 1
                return e

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.it.close()

            def close(self):
                self.it.close()
        clock = iter(range(T0, T0 + 100000))
        err = io.StringIO()
        with mock.patch.object(t.m.os, 'scandir', lambda *a: Counted(real(*a))), \
                mock.patch.object(t.m, 'PASS_S', 20, create=True), \
                mock.patch.object(t.m.time, 'monotonic', lambda: next(clock)), contextlib.redirect_stderr(err):
            rc = t.m.main([])
        self.assertEqual(rc, 0, err.getvalue())
        self.assertLess(pulled[0], 60, err.getvalue())
        self.assertIn('time', err.getvalue())

    def test_control_the_same_dir_with_a_still_clock_is_listed_whole(self):
        t = Tree(self)
        self.big_dir(t)
        rc, log = t.reap(T0)
        self.assertEqual(rc, 0, log)
        self.assertNotIn('PASS', log)

    def test_a_dir_that_cannot_be_opened_does_not_end_the_round_before_the_names_after_the_cap(self):
        """MAX_DIRS 4 (a pass keeps 5 names of a dir) and dvt-r2.scope gone at each open: a pass that reaches the end
        of its kept names without 4 dirs examined ends there, and the next goes on after its cursor, so r6 is reached
        (the round does not end with r6 never listed)"""
        t = Tree(self)
        rels = [t.cgroup('user@1001.service/app.slice/dvt-r%d.scope' % i) for i in range(7)]
        real = os.open

        def gone(path, *a, **k):
            if path == 'dvt-r2.scope':
                raise FileNotFoundError(errno.ENOENT, 'gone')
            return real(path, *a, **k)
        with mock.patch.object(t.m, 'MAX_DIRS', 4, create=True), mock.patch.object(t.m.os, 'open', gone):
            for i in range(12):
                t.reap(T0 + i * MIN)
        self.assertTrue(t.killed(rels[6]), 'r6 was never reached')
        self.assertFalse(t.killed(rels[2]))


class Clock(unittest.TestCase):
    """Ages are elapsed time: the monotonic clock, within one boot (the kernel's boot id): a wall-clock step moves no
    age, and a new boot starts every first sight again."""

    def test_a_wall_clock_step_of_2_h_kills_nothing(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        t.mark('abc', rel)
        t.reap(T0, wall=T0)
        rc, log = t.reap(T0 + MIN, wall=T0 + 2 * 3600)
        self.assertFalse(t.killed(rel), log)
        rc, log = t.reap(T0 + 96 * MIN, wall=T0 + 2 * 3600 + 2 * MIN)     # control: 96 min elapsed -> killed
        self.assertTrue(t.killed(rel), log)

    def test_a_new_boot_starts_every_first_sight_again(self):
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        t.reap(T0)
        t.boot_id('boot-b')
        rc, log = t.reap(T0 + 5 * MIN)
        self.assertFalse(t.killed(rel), log)
        rc, log = t.reap(T0 + 10 * MIN)       # control: 5 min after its sight in this boot -> killed
        self.assertTrue(t.killed(rel), log)


class Threaded(unittest.TestCase):
    """cgroup.kill is refused on a threaded cgroup (EOPNOTSUPP): a threaded dvt-* dir is killed through the cgroup.kill
    of its nearest dvt-* ancestor that takes one (a domain: every thread of a process is in one threaded domain, so the
    ancestor's kill ends every process with a thread there, and none outside it), never by signals to threads; with no
    such ancestor inside dvtest's slice it is logged and left (no signal, no write)."""

    def tree(self, threaded_parent=False, domain='dvt-run.scope'):
        t = Tree(self)
        top = 'user@1001.service/app.slice/' + domain
        dom = t.cgroup(top, ctype='domain threaded\n')
        mid = top
        if threaded_parent:
            mid = top + '/dvt-mid'
            t.cgroup(mid, ctype='threaded\n', kill=None)
        rel = t.cgroup(mid + '/dvt-thr', cpu='max 100000\n', ctype='threaded\n', threads='4242\n4243\n', kill=None)
        sib = t.cgroup(mid + '/sib', ctype='threaded\n', threads='5151\n', kill=None)
        sent = []
        for name in ('pidfd_send_signal', 'pthread_kill'):
            if hasattr(signal, name):
                pp = mock.patch.object(signal, name, lambda *a: sent.append(a))
                pp.start()
                self.addCleanup(pp.stop)
        pk = mock.patch.object(t.m.os, 'kill', lambda *a: sent.append(a))
        pk.start()
        self.addCleanup(pk.stop)

        def pidfd_open(*a):                  # a thread's pidfd: the way to a thread signal (it is gone: ESRCH)
            sent.append(a)
            raise ProcessLookupError(errno.ESRCH, 'no such process')
        pp = mock.patch.object(t.m.os, 'pidfd_open', pidfd_open, create=True)
        pp.start()
        self.addCleanup(pp.stop)
        t.mark('run', dom)                   # the run's own scope is granted: only the threaded child is over the slot
        return t, dom, rel, sib, sent

    def test_a_threaded_dvt_dir_is_killed_by_its_nearest_domain_dvt_ancestor(self):
        t, dom, rel, sib, sent = self.tree()
        rc, log = t.reap(T0)
        self.assertTrue(t.killed(dom), log)
        self.assertEqual(sent, [], log)
        self.assertIn('KILL', log)
        self.assertIn('dvt-thr', log)

    def test_a_threaded_ancestor_is_passed_over_for_the_domain_above_it(self):
        t, dom, rel, sib, sent = self.tree(threaded_parent=True)
        rc, log = t.reap(T0)
        self.assertTrue(t.killed(dom), log)
        self.assertFalse(os.path.exists(t.cg + rel + '/cgroup.kill'))
        self.assertEqual(sent, [], log)

    def test_the_nearest_dvt_domain_is_killed_not_the_outer_one(self):
        t = Tree(self)
        out = t.cgroup('user@1001.service/app.slice/dvt-run.scope', ctype='domain\n')
        inner = t.cgroup('user@1001.service/app.slice/dvt-run.scope/dvt-inner', ctype='domain threaded\n')
        t.cgroup('user@1001.service/app.slice/dvt-run.scope/dvt-inner/dvt-thr', cpu='max 100000\n', ctype='threaded\n',
                 kill=None)
        t.mark('run', out)
        rc, log = t.reap(T0)
        self.assertTrue(t.killed(inner), log)
        self.assertFalse(t.killed(out), log)

    def test_with_no_dvt_domain_ancestor_it_is_logged_and_left(self):
        t, dom, rel, sib, sent = self.tree(domain='plain.scope')
        before = t.snapshot()
        rc, log = t.reap(T0)
        self.assertFalse(t.killed(dom), log)
        self.assertEqual(sent, [], log)
        self.assertIn('LEAVE', log)
        self.assertNotIn('KILL', log)

    def test_control_a_domain_dvt_dir_is_killed_by_its_own_cgroup_kill(self):
        t = Tree(self)
        dom = t.cgroup('user@1001.service/app.slice/dvt-run.scope', ctype='domain\n')
        rel = t.cgroup('user@1001.service/app.slice/dvt-run.scope/dvt-own', cpu='max 100000\n', ctype='domain\n')
        t.mark('run', dom)
        rc, log = t.reap(T0)
        self.assertTrue(t.killed(rel), log)
        self.assertFalse(t.killed(dom), log)


class BrokerBound(unittest.TestCase):
    """The broker refuses a claim from a scope older than 120 s (the fork); the no-marker rule kills only a dir its
    first sight is UNCLAIMED_MIN minutes old, and a first sight is at most PASS_S before the dir was made (review r6,
    Opus P3-2: it is stamped with its pass's start): so a dir killed for no marker is older than UNCLAIMED_MIN minutes
    less PASS_S, more than 120 s, and no claim can be granted to it between the marker read and the kill. The bound
    holds only while UNCLAIMED_MIN x 60 > 120: CONF refuses less; the smallest it takes, less PASS_S, is above 120."""

    def test_unclaimed_min_must_be_above_the_broker_s_120_s(self):
        cases = (('1', False), ('2', False), ('3', True), ('5', True))
        for v, ok in cases:
            t = Tree(self, conf=dvtlib.CONF.replace('UNCLAIMED_MIN=5', 'UNCLAIMED_MIN=' + v))
            rc, log = t.reap(T0)
            self.assertEqual(rc, 0 if ok else 1, (v, log))
        m = dvtlib.load()
        self.assertGreater(min(int(v) for v, ok in cases if ok) * MIN - m.PASS_S, m.BROKER_CLAIM_MAX_S)


class OperatorLine(unittest.TestCase):
    """D2d's drill, as the operator types it: the installed file is 0644 with no #! line, so it runs through python3."""
    LINE = 'sudo /usr/bin/python3 -I /usr/local/sbin/dvt-reaper --older-than 60'

    def test_the_header_names_the_operator_line(self):
        with open(dvtlib.REAPER) as f:
            self.assertIn(self.LINE, f.read())

    def test_python3_dash_I_on_the_installed_form_reaches_the_arguments(self):
        """a copy (0644, no #!) with its host paths in a temporary folder, run as the line runs it (no sudo)"""
        import subprocess
        t = Tree(self)
        rel = t.cgroup(SCOPE)
        t.mark('abc', rel)
        with open(dvtlib.REAPER) as f:
            text = f.read()
        for k in ('CGROOT', 'MARKERS', 'STATE', 'CONF', 'BOOT_ID'):
            text, n = re.subn(r"^%s = '[^']*'$" % k, '%s = %r' % (k, getattr(t, {'CGROOT': 'cg', 'MARKERS': 'markers',
                              'STATE': 'state', 'CONF': 'conf', 'BOOT_ID': 'boot'}[k])), text, flags=re.M)
            self.assertEqual(n, 1, k)
        copy = os.path.join(t.root, 'dvt-reaper')
        with open(copy, 'w') as f:
            f.write(text)
        os.chmod(copy, 0o644)
        for argv, rc in ((['--older-than', '60'], 0), (['--older-than', 'x'], 2)):
            p = subprocess.run([dvtlib.python(), '-I', copy] + argv, capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, cwd=t.root)
            self.assertEqual(p.returncode, rc, (argv, p.stderr))


if __name__ == '__main__':
    unittest.main()
