"""Helpers for the cells of linux-docker/sbin/dvt-reaper (test_dvt_reaper.py, test_dvt_check.py): the reaper loaded
as a module with its host paths pointed into a temporary folder (a fake cgroup tree, marker folder, state folder,
config and systemctl), so no cell reads or writes the real /sys/fs/cgroup, /run or /etc. Portable: macOS and Linux,
root or not."""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import shutil
import sys
import tempfile
from unittest import mock

from tests.hetzner.support import REPO

REAPER = os.path.join(REPO, 'linux-docker', 'sbin', 'dvt-reaper')
GOLDEN = os.path.join(REPO, 'tests', 'hetzner', 'fixtures', 'marker.golden')
UID = 1001
MIB = 1024 * 1024
SLOT_CPU = '800000 100000\n'                 # 8 cpus: the D81's slot (PLAN 3.2)
SLOT_MEM = '%d\n' % (12288 * MIB)            # 12288 MiB
CONF = ('DVTEST_USER=dvtest\nDVTEST_UID=%d\nMAX_MIN=95\nUNCLAIMED_MIN=5\nSLOT_CPUS=8\nSLOT_MEMORY_MIB=12288\n' % UID)


def load(path=REAPER, name='dvt_reaper'):
    """The script at PATH (the reaper) as a module; no bytecode cache is written beside it."""
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    m = importlib.util.module_from_spec(spec)
    was, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(m)
    finally:
        sys.dont_write_bytecode = was
    return m


class Tree:
    """A temporary folder: cg/ (the cgroup root), granted/ (the markers, 0700), state/ (the reaper's), the config."""

    def __init__(self, test, conf=CONF):
        self.test = test
        self.root = os.path.realpath(tempfile.mkdtemp(prefix='dvt-'))
        test.addCleanup(shutil.rmtree, self.root, True)
        self.cg = os.path.join(self.root, 'cg')
        self.markers = os.path.join(self.root, 'granted')
        self.state = os.path.join(self.root, 'state', 'dvt-reaper')
        self.conf = os.path.join(self.root, 'dvt-reaper.conf')
        self.boot = os.path.join(self.root, 'boot_id')
        self.slice = '/user.slice/user-%d.slice' % UID
        os.makedirs(self.cg + self.slice)
        os.makedirs(self.markers, 0o700)
        os.makedirs(os.path.dirname(self.state))
        with open(self.conf, 'w') as f:
            f.write(conf)
        os.chmod(self.conf, 0o644)
        self.boot_id('boot-a')
        self.m = load()
        for name, value in (('CGROOT', self.cg), ('MARKERS', self.markers), ('STATE', self.state),
                            ('CONF', self.conf), ('BOOT_ID', self.boot)):
            p = mock.patch.object(self.m, name, value, create=True)
            p.start()
            test.addCleanup(p.stop)

    def boot_id(self, text):
        """the kernel's boot id, as the reaper reads it (a new one: a reboot)"""
        with open(self.boot, 'w') as f:
            f.write(text + '\n')

    def cgroup(self, rel, populated=True, cpu=SLOT_CPU, mem=SLOT_MEM, kill='', ctype=None, threads=None):
        """A cgroup folder at REL (under the slice unless it starts with /): its cgroup.events, cpu.max, memory.max,
        cgroup.kill (empty), cgroup.type and cgroup.threads (None: no such file). -> its path from the cgroup root, as
        /proc/PID/cgroup names it."""
        if not rel.startswith('/'):
            rel = self.slice + '/' + rel
        d = self.cg + rel
        os.makedirs(d, exist_ok=True)
        for name, text in (('cgroup.events', 'populated %d\nfrozen 0\n' % (1 if populated else 0)),
                           ('cpu.max', cpu), ('memory.max', mem), ('cgroup.kill', kill), ('cgroup.type', ctype),
                           ('cgroup.threads', threads)):
            if text is not None:
                with open(os.path.join(d, name), 'w') as f:
                    f.write(text)
        return rel

    def ino(self, rel):
        return os.lstat(self.cg + rel).st_ino

    def mark(self, run_id, rel=None, ino=None, raw=None):
        """The grant marker granted/RUN_ID: RAW bytes, or the golden form `REL INODE\\n` (INODE: REL's own)."""
        if raw is None:
            raw = ('%s %d\n' % (rel, self.ino(rel) if ino is None else ino)).encode()
        p = os.path.join(self.markers, run_id)
        with open(p, 'wb') as f:
            f.write(raw)
        return p

    def killed(self, rel):
        with open(self.cg + rel + '/cgroup.kill') as f:
            return f.read() == '1'

    def reap(self, now, *args, wall=None):
        """One pass at clock NOW (seconds; the monotonic clock, and the wall clock too unless WALL) -> (rc, its
        log)."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch.object(self.m.time, 'time', return_value=now if wall is None else wall), \
                mock.patch.object(self.m.time, 'monotonic', return_value=now):
            rc = self.m.main(list(args))
        return rc, err.getvalue()

    def snapshot(self):
        """Every file under the cgroup root with its bytes, but the slice's."""
        out = {}
        for dp, dns, fns in os.walk(self.cg):
            if (dp + '/').startswith(self.cg + self.slice + '/'):
                continue
            for n in fns:
                with open(os.path.join(dp, n), 'rb') as f:
                    out[os.path.join(dp, n)] = f.read()
        return out


def python():
    return sys.executable
