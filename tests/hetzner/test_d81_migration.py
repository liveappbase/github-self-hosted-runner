"""THE ORDER of the D81 docker change and of its way back (the D81 docker plan, C and section 5), run on the real
scripts. pool-image.sh runscaler, the one door for the binary, refuses a unit a person disabled (CI off), and its stage
refuses a render that is not config.toml's; 03 real installs a render that changes the sets only with the unit
inactive and disabled. Neither guard is weakened. So the order is:
- forward: (1) `pool-image.sh runscaler` to the pinned runscaler (the fork, in ADVERTISING) while the unit is enabled
  and runs today's host config (the same sets: the stage's compare holds); (2) `disable --now` (C3); (3) the root
  change installs the new host config (C4); (4) pool.env, then `03 real` (C5: the sets change while the unit is
  stopped and disabled); (5) `enable --now` (C6).
- D4's go-live: `disable --now`; `runner-start delete` of the probe set, twice; root-live.sh (C1's render) gives the
  Docker set its live name and label; `03 real`; budget-check; `enable --now`.
- the way back, from C or from D4: (1) `disable --now`, then `runner-start delete` of each set config.toml names and
  today's does not (the sets after minus the sets before: the Docker set and liveapp-linux-d81-small), twice; (2) the
  root undo puts today's host config back; (3) pool.env as it was, then `03 real` on the pinned runscaler (today's sets
  need no ADVERTISING); (4) `enable --now`; (5) `pool-image.sh runscaler <the way-back version>` (the same sets again:
  its stage holds). No set is left registered that today's config does not name (each start registers its config's
  sets; a delete removes one).
The root steps run C1's REAL render (d81-root: root-change.sh, root-live.sh, root-undo.sh) as root in a RootWorld
whose host config is the Pool's, so the undo's guard is the one the operator runs (review r4, Codex P1).
Each step's pair of binary and config is one runner-start starts, and the unit starts only at a person's enable.
THE RELEASE IS A5's (review r2, Codex P1-1): 03's PINNED is the fork's tag, N.N.N-liveapp.N, and WAYBACK is v0.22.0,
the pin before (a5); the binaries are the cells' substitutes (their sha256 pinned as every pool cell pins them), and
Pins checks that the shipped 03 (a later release: it pins v0.23.0-liveapp.4) names A5's release, v0.23.0-liveapp.3, as its
way back, with its real pins. The way back ends with the budget check of the
restored host config, which has no HOST_RESERVE_MIB: `budget-check --reserve 16384` (review r2, Codex P2-10).
Controls: the plan's first order (the binary step after the disable, or after the host config changed) is refused,
nothing changed; the undo refuses a host config edited after the go-live; a pin A5 has not filled refuses 03 real; the budget check of the restored config without --reserve
is RED. Container cells (support.Pool; a fake clock)."""
import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from tests.hetzner import dvtlib
from tests.hetzner.support import REPO, Pool, healthz, needs_container, ref
from tests.hetzner.test_d81_root import RootWorld
from tests.hetzner.test_dind_render import CONF
from tests.hetzner.test_extra_sets import advertising, host, sets
from tests.hetzner.test_the_runscaler_step import WBDL, V2, rb, step, wb_download

PROBE = 'liveapp-linux-d81-docker-probe'
LIVE = ('liveapp-linux-d81-docker', 'liveapp-linux-docker')     # D4's go-live: the Docker set's name and label
# the D81's lanes (the T2 plan, steps 8c and 15): today the gate and the pool (as the small lane's set); the cutover
# (C1's approved one, d81-root's LANES) adds the small lane, moves the pool to an extra set, and adds the Docker probe
TODAY = dict(MAIN_SET='liveapp-linux-d81-gate', MAIN_LABEL='liveapp-linux-gate', SMALL_SET='liveapp-linux-d81-pool',
             SMALL_LABEL='liveapp-linux')
CUTOVER = dict(SMALL_SET='liveapp-linux-d81-small', SMALL_LABEL='test-lane-small')    # the label: a stand-in
# the D81's cutover (C, 2026-12-18) marked the Docker set privileged: A5's v0.23.0-liveapp.3 starts no capability-list
# daemon (03's NARROW_DIND)
NEW_HOST = (CONF.replace('linux-ci-docker', PROBE).replace('EXTRA1_DIND_CAPS=SYS_ADMIN:NET_ADMIN:SYS_CHROOT', 'EXTRA1_DIND_CAPS=privileged') + 'EXTRA2_SET=liveapp-linux-d81-pool\nEXTRA2_LABEL=liveapp-linux\n'
            'DVITEST=on\nHOST_RESERVE_MIB=16384\nDVTEST_USER=dvtest\n')
NUMS = dict(CONCURRENT=4, MAX=4, CPU=8, MEMORY=12288, SMALL_MAX=4, SMALL_CPU=2, SMALL_MEMORY=2048,     # split X (3.2)
            EXTRA1_MAX=4, EXTRA1_CPU=2, EXTRA1_MEMORY=2048, EXTRA1_DIND_CPU=6, EXTRA1_DIND_MEMORY=10240,
            EXTRA1_DIND_PIDS=16384, EXTRA2_MAX=4, EXTRA2_CPU=4, EXTRA2_MEMORY=4096)
TAG = '0.23.0-liveapp.3'        # A5's fork release (the D81 docker plan)
WAYBACK = '0.22.0'              # the pin before A5: the D81 runs it today, and the way back ends on it
REAL_LIVEAPP3 = ('17474de96336bfbfd4339acec61065ed3ffb7a530e52ec40ac84ab695282fad1',  # A5's release: its tarball's
                 'a15f9007503cf5a70f9f6132398a137c906ecbb19440070df8a975a6e1d52109')  # and its runner's sha256
FORK_URL = 'https://github.com/liveappbase/runscaler/releases/download/v%s/runner-linux-amd64.tar.gz'
UP_URL = 'https://github.com/ysya/runscaler/releases/download/v%s/runner-linux-amd64.tar.gz'
S03 = os.path.join(REPO, 'linux-docker', 'setup', '03-runscaler.sh')
BUDGET = os.path.join(REPO, 'linux-docker', 'bin', 'budget-check')
D81ROOT = os.path.join(REPO, 'linux-docker', 'setup', 'd81-root')


def keys(text, **kv):
    """the host config TEXT with each KEY's one line set to its value"""
    for k, v in kv.items():
        if len(re.findall(r'(?m)^%s=' % k, text)) != 1:
            raise AssertionError('host.conf: no single %s= line' % k)
        text = re.sub(r'(?m)^%s=.*$' % k, '%s=%s' % (k, v), text)
    return text


def a5(p, pinned=TAG, wayback=WAYBACK):
    """A5's edit, in the Pool's ~/build copy of 03: PINNED the fork's tag, WAYBACK the pin before; PINS follow"""
    path = os.path.join(p.build, 'setup', '03-runscaler.sh')
    with open(path) as f:
        text = f.read()
    for k, v in (('PINNED', pinned), ('WAYBACK', wayback)):
        lines = re.findall(r'^%s=.*$' % k, text, re.M)
        if len(lines) != 1:
            raise AssertionError('03: %d %s= lines, want 1' % (len(lines), k))
        text = text.replace(lines[0] + '\n', '%s=%s\n' % (k, v))
    with open(path, 'w') as f:
        f.write(text)
    p.rewrite_pins()


class Rig:
    """TODAY (after A5): v0.22.0, the way back, runs today's host config (two sets); the pinned one, the fork's tag, is
    in ADVERTISING; its download and the way back's are in ~/build/dl."""

    def __init__(self, test, new=None):
        self.test = test
        self.p = p = Pool(test)
        today = (TODAY['MAIN_SET'], TODAY['SMALL_SET'])     # /healthz lists the D81's two sets of today
        p.curl.update(healthz={'scale_sets': [dict(x, name=n) for x, n in zip(healthz()['scale_sets'], today)]})
        a5(p)
        with open(os.path.join(p.build, 'setup', '03-runscaler.sh')) as f:
            self.fork = re.search(r'^BIN_SHA=([0-9a-f]{64})$', f.read(), re.M).group(1)
        advertising(p, self.fork)
        with open(p.path('host.conf')) as f:
            self.today = keys(f.read(), **TODAY)
        self.host(self.today)
        self.new = keys(self.today, **CUTOVER) + NEW_HOST if new is None else new
        p.production(V2)
        self.wb = wb_download(test, p)
        dl = os.path.join(p.build, 'dl')
        os.rename(os.path.join(dl, WBDL), os.path.join(dl, 'runner-v%s-linux-amd64.tar.gz' % WAYBACK))
        p.fake_clock()
        p.hooks()
        self.ok(step(p, WAYBACK))
        test.assertEqual((rb(p), p.exe()), (self.wb, self.wb))
        self.before = sets(p.config())          # today's sets: the way back deletes the sets after minus these
        self.registered = set(self.before)      # the sets GitHub holds: each start registers its config's; a delete
        self.scripts = self.world = None        # removes one
        self.deleted = []                       # the sets runner-start deleted, in order

    def ok(self, r):
        self.test.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr)
        return r

    def systemctl(self, *args):
        return self.ok(self.p.run(['systemctl', '--user'] + list(args)))

    def disable_now(self):
        """a person's `systemctl --user disable --now runscaler`"""
        self.systemctl('stop', 'runscaler')
        self.p.set_unit(enabled=False)

    def enable_now(self):
        """a person's `systemctl --user enable --now runscaler`: the start registers its config's sets"""
        self.p.set_unit(enabled=True)
        self.systemctl('start', 'runscaler')
        self.registered |= set(sets(self.p.config()))

    def delete(self, name):
        """the session's `runner-start delete NAME` (RS_USER; the installed runner-start), while config.toml names it"""
        self.test.assertIn(name, sets(self.p.config()))
        self.ok(self.p.run(['bash', os.path.join(self.p.HOME, 'bin', 'runner-start'), 'delete', name]))
        with open(self.p.path('logs', 'runner.log')) as f:      # runscaler ran it (its substitute's log)
            argv = [json.loads(l)['argv'] for l in f][-1]
        self.test.assertEqual(argv, ['scaleset', 'delete', name, '--config', self.p.rpath('config.toml')])
        self.deleted.append(name)
        self.registered.discard(name)

    def render(self, new, cfg):
        """C1: `d81-root NEW CFG OUT` (RS_USER = root, the Pool's) -> root-change.sh, root-live.sh and root-undo.sh,
        each run as the operator's line runs it: as root, here in a RootWorld whose host config is the Pool's"""
        self.scripts = render(self.p, new, cfg)
        self.world = RootWorld(self.test, users={'root': 0}, host_conf=self.p.path('host.conf'))

    def root(self, name, rc=0):
        """the operator's root line for root-NAME.sh"""
        r = self.world.run_script(self.scripts[name])
        self.test.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        return r

    def host_now(self):
        with open(self.p.path('host.conf')) as f:
            return f.read()

    def host(self, text):
        """the root change (or its undo): the host config, root's"""
        self.p.write(self.p.path('host.conf'), text, 0o644)

    def preview(self):
        """C1's `03 preview` of the new host config and pool.env (root's, 0644; RS_USER's, 0600)"""
        p = self.p
        new, nums, out = p.path('new-host.conf'), os.path.join(p.HOME, 'new-pool.env'), os.path.join(p.HOME, 'x.toml')
        p.write(new, self.new, 0o644)
        p.write(nums, ''.join('%s=%s\n' % kv for kv in NUMS.items()), 0o600)
        return p.s03('preview', new, nums, out), out

    def stamp(self):
        with open(os.path.join(self.p.HOME, '.local', 'state', 'runscaler-step')) as f:
            return f.read()

    def forward(self):
        p = self.p
        r, out = self.preview()                            # C1
        self.ok(r)
        with open(out) as f:
            self.test.assertTrue(f.readline().startswith('# runscaler v%s config' % TAG))
            self.test.assertIn('daemon-mode = "dind"', f.read())
        self.render(p.path('new-host.conf'), out)
        r = self.ok(step(p))                               # (1) the binary, on today's host config (C3a)
        self.test.assertIn('POOL RUNSCALER DONE: runscaler v%s runs' % TAG, r.stdout)
        self.test.assertEqual((rb(p), p.exe()), (self.fork, self.fork))
        self.test.assertRegex(self.stamp(), r'^%s %s [0-9-]+ [0-9:]+\n$' % (re.escape(TAG), self.fork))
        r = self.ok(step(p, TAG))                          # again, by its tag: DONE ALREADY reads the stamp back
        self.test.assertIn('DONE ALREADY', r.stdout)
        self.test.assertIn("names v%s's first start after the step" % TAG, r.stdout)
        self.disable_now()                                 # (2) C3
        self.root('change')                                # (3) C4
        self.test.assertEqual(self.host_now(), self.new)
        p.pool_env(**NUMS)                                 # (4) C5
        self.ok(p.s03('real'))
        self.test.assertIn('daemon-mode = "dind"', p.config())
        self.test.assertIn('\n[slots]\n', p.config())
        rc, out = check(p)                                 # C5's check, before C6
        self.test.assertEqual(rc, 0, out)
        self.test.assertIn('GREEN', out)
        self.enable_now()                                  # (5) C6
        self.test.assertEqual((rb(p), p.exe()), (self.fork, self.fork))

    def go_live(self):
        """D4: disable; the probe set deleted twice while config.toml names it; root-live.sh (C1's render); 03 real;
        budget-check; enable"""
        p = self.p
        self.disable_now()
        for _ in range(2):
            self.delete(PROBE)
        self.root('live')
        self.test.assertEqual(self.host_now(), keys(self.new, EXTRA1_SET=LIVE[0], EXTRA1_LABEL=LIVE[1]))
        self.ok(p.s03('real'))
        rc, out = budget(p)
        self.test.assertEqual(rc, 0, out)
        self.enable_now()

    def way_back(self):
        """the way back (PLAN 5) from C or D4: (1) disable; each set config.toml names and today's does not (the sets
        after minus the sets before) deleted twice while config.toml names it; (2) root-undo.sh; (3) pool.env as it
        was, 03 real, budget-check --reserve 16384; (4) enable; (5) the way-back runscaler -> the sets deleted"""
        p = self.p
        self.disable_now()                                 # (1)
        gone = [s for s in sets(p.config()) if s not in self.before]
        for name in gone:
            for _ in range(2):
                self.delete(name)
        self.root('undo')                                  # (2)
        self.test.assertEqual(self.host_now(), self.today)
        p.pool_env()                                       # (3)
        self.ok(p.s03('real'))
        self.test.assertEqual(sets(p.config()), self.before)
        self.test.assertEqual(rb(p), self.fork)
        rc, out = budget(p, '--reserve', '16384')
        self.test.assertEqual(rc, 0, out)
        self.test.assertIn('the reserve: 16384 MiB, from --reserve', out)
        self.enable_now()                                  # (4)
        r = self.ok(step(p, WAYBACK))                      # (5)
        self.test.assertIn('POOL RUNSCALER DONE: runscaler v0.22.0 runs', r.stdout)
        self.test.assertEqual((rb(p), p.exe()), (self.wb, self.wb))
        self.test.assertNotIn('dind', p.config().replace('dind = false', ''))
        self.test.assertEqual(p.images(), [ref(V2)] * 2)
        self.test.assertEqual(self.registered, set(self.before))     # no set left at GitHub that today's config lacks
        return gone


@needs_container
class Order(unittest.TestCase):
    def test_forward_then_the_way_back_in_this_order(self):
        """the way back from C: the probe set and the small lane's new set liveapp-linux-d81-small are deleted (review
        r4, Opus P3-2), each twice, and nothing is left registered that today's config does not name"""
        g = Rig(self)
        p = g.p
        g.forward()
        self.assertEqual(sets(p.config()), ['liveapp-linux-d81-gate', PROBE, 'liveapp-linux-d81-pool',
                                            'liveapp-linux-d81-small'])
        self.assertEqual(g.before, ['liveapp-linux-d81-gate', 'liveapp-linux-d81-pool'])
        self.assertEqual(g.way_back(), [PROBE, 'liveapp-linux-d81-small'])
        self.assertEqual(g.deleted, [PROBE, PROBE, 'liveapp-linux-d81-small', 'liveapp-linux-d81-small'])

    def test_forward_go_live_then_the_way_back_in_this_order(self):
        """review r4, Codex P1: D4's go-live (root-live.sh, C1's render: a new set name and label), then the way back
        THROUGH THE REAL UNDO, whose guard takes the go-live host config, to the enable and the way-back runscaler"""
        g = Rig(self)
        p = g.p
        g.forward()
        g.go_live()
        self.assertEqual(sets(p.config()), ['liveapp-linux-d81-gate', LIVE[0], 'liveapp-linux-d81-pool',
                                            'liveapp-linux-d81-small'])
        self.assertIn('labels = ["self-hosted", "%s"]' % LIVE[1], p.config())
        self.assertEqual(g.way_back(), [LIVE[0], 'liveapp-linux-d81-small'])
        self.assertEqual(g.deleted, [PROBE, PROBE, LIVE[0], LIVE[0], 'liveapp-linux-d81-small',
                                       'liveapp-linux-d81-small'])
        self.assertEqual(p.unit_now()['enabled'], True)

    def test_control_the_undo_refuses_a_host_config_edited_after_the_go_live(self):
        g = Rig(self)
        p = g.p
        g.forward()
        g.go_live()
        g.disable_now()
        edited = g.host_now().replace('EXTRA1_LABEL=%s\n' % LIVE[1], 'EXTRA1_LABEL=liveapp-linux-x\n')
        self.assertNotEqual(edited, g.host_now())
        g.host(edited)
        r = g.root('undo', rc=1)
        self.assertIn('REFUSE', r.stderr)
        self.assertEqual(g.host_now(), edited)

    def test_the_check_before_the_enable_refuses_a_gate_label_changed_to_its_set_name(self):
        """review r3, Codex P2-3: C5's `d81-root --check` runs before C6's enable, and a host config whose gate label
        is its set name (03 renders it, the sets agree) is RED there: the unit stays disabled; forward() is the control
        (GREEN, then the enable)"""
        g = Rig(self)
        g.new = keys(g.new, MAIN_LABEL=TODAY['MAIN_SET'])
        p = g.p
        g.ok(step(p))                                      # C3a
        g.disable_now()                                    # C3b
        g.host(g.new)                                      # C4
        p.pool_env(**NUMS)
        g.ok(p.s03('real'))                                # C5: 03 renders the label it is given
        self.assertIn('labels = ["self-hosted", "%s"]' % TODAY['MAIN_SET'], p.config())
        rc, out = check(p)
        self.assertEqual(rc, 1, out)
        self.assertIn('RED', out)
        self.assertIn('MAIN_LABEL=%s, want liveapp-linux-gate' % TODAY['MAIN_SET'], out)

    def test_control_the_plan_s_first_forward_order_is_refused(self):
        """the binary step after C3's disable (refused: CI off), or after C4's host config with the unit enabled
        (refused: the render is not config.toml's); ~/bin/runner and config.toml as they were"""
        g = Rig(self)
        p = g.p
        before = (rb(p), p.config())
        g.disable_now()
        g.host(g.new)
        p.pool_env(**NUMS)
        r = step(p)
        self.assertEqual(r.returncode, 1, r.stdout[-4000:] + r.stderr)
        self.assertIn('not enabled', r.stdout)
        g.enable_now()
        r = step(p)
        self.assertEqual(r.returncode, 1, r.stdout[-4000:] + r.stderr)
        self.assertIn('03 stage failed', r.stdout)
        self.assertEqual((rb(p), p.config()), before)

    def test_control_the_plan_s_first_way_back_order_is_refused(self):
        """the way-back binary step first, after the disable (refused: CI off), or with the unit enabled on the new
        host config (refused: the way-back runscaler is not in ADVERTISING, and the Docker set needs it)"""
        g = Rig(self)
        p = g.p
        g.forward()
        before = (rb(p), p.config())
        g.disable_now()
        r = step(p, WAYBACK)
        self.assertEqual(r.returncode, 1, r.stdout[-4000:] + r.stderr)
        self.assertIn('not enabled', r.stdout)
        g.enable_now()
        r = step(p, WAYBACK)
        self.assertEqual(r.returncode, 1, r.stdout[-4000:] + r.stderr)
        self.assertIn('ADVERTISING', r.stdout)
        self.assertEqual((rb(p), p.config()), before)

    def test_a_missing_download_names_its_own_release_s_url(self):
        """the fork's tag: liveappbase/runscaler's release; v0.22.0, the way back: ysya/runscaler's (pool-image.sh)"""
        g = Rig(self)
        p = g.p
        for v, url, dl in ((TAG, FORK_URL % TAG, 'runner-linux-amd64.tar.gz'),
                           (WAYBACK, UP_URL % WAYBACK, 'runner-v%s-linux-amd64.tar.gz' % WAYBACK)):
            with self.subTest(v):
                os.rename(os.path.join(p.build, 'dl', dl), os.path.join(p.build, 'dl', dl + '.away'))
                r = step(p, v)
                os.rename(os.path.join(p.build, 'dl', dl + '.away'), os.path.join(p.build, 'dl', dl))
                self.assertEqual(r.returncode, 1, r.stdout[-4000:] + r.stderr)
                self.assertIn('curl -fsSL -o ~/build/dl/%s %s ; nothing changed' % (dl, url), r.stdout)

    def test_control_the_restored_host_config_has_no_reserve_so_budget_check_without_it_is_red(self):
        g = Rig(self)
        p = g.p
        self.assertIsNone(re.search(r'(?m)^HOST_RESERVE_MIB=', g.today))
        rc, out = budget(p)
        self.assertEqual(rc, 1, out)
        self.assertIn('--reserve', out)


def render(p, new, cfg):
    """C1's `d81-root NEW CFG OUT` on the Pool: its host config; RS_USER = RUN_USER = root (Pool's), so euid and
    uid_of answer RS_USER's uid, and DVTEST_USER has none yet -> {change, live, undo: the script's text}"""
    m = dvtlib.load(D81ROOT, 'd81_root_render')
    out = tempfile.mkdtemp(dir=p.root)
    log = io.StringIO()
    with mock.patch.object(m, 'HOST_CONF', p.path('host.conf')), mock.patch.object(m, 'euid', lambda: 1400), \
            mock.patch.object(m, 'uid_of', lambda u: 1400 if u == 'root' else None), \
            mock.patch.object(m, 'nproc', lambda: 32), contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        rc = m.main([new, cfg, out])
    if rc != 0:
        raise AssertionError('d81-root: ' + log.getvalue())
    texts = {}
    for n in ('change', 'live', 'undo'):
        with open(os.path.join(out, 'root-%s.sh' % n), 'rb') as f:
            texts[n] = f.read().decode('utf-8', 'surrogateescape')
    return texts


def check(p):
    """`d81-root --check config.toml` (C5) on the Pool: its host config; RS_USER = root (Pool's), so euid and uid_of
    answer RS_USER's uid"""
    m = dvtlib.load(D81ROOT, 'd81_root_migration')
    out = io.StringIO()
    with mock.patch.object(m, 'HOST_CONF', p.path('host.conf')), mock.patch.object(m, 'euid', lambda: 1400), \
            mock.patch.object(m, 'uid_of', lambda u: 1400), contextlib.redirect_stdout(out), \
            contextlib.redirect_stderr(out):
        rc = m.main(['--check', p.rpath('config.toml')])
    return rc, out.getvalue()


def budget(p, *flags):
    """budget-check FLAGS CONFIG on the Pool: its host config, its ~/build 03 and the D81's nproc 32 and MemTotal
    124071 MiB; RS_USER = root (Pool's), so euid and uid_of answer 0"""
    m = dvtlib.load(BUDGET, 'budget_check_migration')
    mem = os.path.join(p.root, 'proc-budget')
    os.makedirs(mem, exist_ok=True)
    with open(os.path.join(mem, 'meminfo'), 'w') as f:
        f.write('MemTotal:       %d kB\n' % (124071 * 1024))
    out = io.StringIO()
    with mock.patch.object(m, 'HOST_CONF', p.path('host.conf')), \
            mock.patch.object(m, 'S03', os.path.join(p.build, 'setup', '03-runscaler.sh')), \
            mock.patch.object(m, 'PROCFS', mem), mock.patch.object(m, 'nproc', lambda: 32), \
            mock.patch.object(m, 'euid', lambda: 0), mock.patch.object(m, 'uid_of', lambda u: 0), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        rc = m.main(list(flags) + [p.rpath('config.toml')])
    return rc, out.getvalue()


@needs_container
class Pins(unittest.TestCase):
    def test_the_way_back_is_v0_23_0_liveapp_3_s_real_pin_and_both_advertise(self):
        """after A5 the hosts run v0.23.0-liveapp.3 with the slot broker (the D81 since C, Hetzner since 2026-12-18): the
        release that pins .4 names .3 as WAYBACK with its real sha256s (0.22.0 has no broker: DVITEST=on is RED on it),
        and ADVERTISING names both (each tells GitHub only the slots a set can get)"""
        with open(S03) as f:
            text = f.read()
        pins = dict(re.findall(r'^(PINNED|TGZ_SHA|BIN_SHA|WAYBACK|WAYBACK_TGZ_SHA|WAYBACK_BIN_SHA)=(.*)$', text, re.M))
        self.assertEqual((pins['WAYBACK'], pins['WAYBACK_TGZ_SHA'], pins['WAYBACK_BIN_SHA']), (TAG,) + REAL_LIVEAPP3)
        self.assertNotEqual(pins['PINNED'], TAG)
        adv = re.findall(r'^ADVERTISING="([0-9a-f ]*)"$', text, re.M)
        self.assertEqual(len(adv), 1)
        self.assertEqual(sorted(adv[0].split()), sorted([pins['BIN_SHA'], REAL_LIVEAPP3[1]]))
        # only the pinned one starts a capability-list daemon: .3 starts it privileged only (03's NARROW_DIND)
        self.assertEqual(re.findall(r'^NARROW_DIND="([0-9a-f ]*)"$', text, re.M), [pins['BIN_SHA']])

    def test_a_pin_a5_has_not_filled_refuses_03_real_and_nothing_is_installed(self):
        for name, edit in (('TGZ_SHA empty', ('TGZ_SHA', '')), ('BIN_SHA a placeholder', ('BIN_SHA', 'FILL-AT-A5')),
                           ('WAYBACK_BIN_SHA short', ('WAYBACK_BIN_SHA', '4ae4b0f3')),
                           ('a tag with no number', ('PINNED', '0.23.0-liveapp')),
                           ('an rc tag', ('PINNED', '0.23.0-rc.1')),
                           ('ADVERTISING a word', ('ADVERTISING', '"FILL-AT-A5"'))):
            with self.subTest(name):
                p = Pool(self)
                a5(p)
                path = os.path.join(p.build, 'setup', '03-runscaler.sh')
                with open(path) as f:
                    text = f.read()
                k, v = edit
                text = re.sub(r'(?m)^%s=.*$' % k, '%s=%s' % (k, v), text, count=1)
                with open(path, 'w') as f:
                    f.write(text)
                p.rewrite_pins()
                p.image_ref(V2)
                r = p.s03('real')
                self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
                self.assertIn('fill the pin at A5', r.stdout)
                self.assertIsNone(p.config())
                self.assertFalse(os.path.lexists(os.path.join(p.HOME, 'bin', 'runner')))
        p = Pool(self)                                     # control: A5's edit, every pin filled
        a5(p)
        p.image_ref(V2)
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertIn('installed runscaler v%s' % TAG, r.stdout)


if __name__ == '__main__':
    unittest.main()
