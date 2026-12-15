"""linux-docker/bin/budget-check (the D81 docker plan, A6): RS_USER's read-only check of the slot budget, on a config
(03's render: `budget-check CONFIG`) or on the live host (`budget-check --live`: RS_USER's config.toml, the runscaler
~/bin/runner, the containers and dvitest's scopes).
- A set's slot is its resolved docker cpu and memory, plus dind-cpu and dind-memory on a Docker set; the largest slot
  is the largest cpu and the largest memory of any set. A set with no resolved cpu or memory is RED (never read as 0).
- RED: concurrent x the largest slot's cpu above nproc; concurrent x its memory + the host config's HOST_RESERVE_MIB
  above MemTotal; the sum of max-runners above concurrent while the runscaler (render: 03's BIN_SHA; live:
  ~/bin/runner's sha256) is not in 03's ADVERTISING; DVITEST=on with that runscaler not there either; a set with
  priority "high" and pool-size above 0.
- It prints the dvitest slot and the dvtest slice the root change makes (MemorySwapMax=0, MemoryMax = concurrent x
  the slot's memory, CPUQuota = nproc x 100%). Live, with DVITEST: RED when the slice's memory.swap.max, memory.max or
  cpu.max is not that, when a dvt-*.scope in it has cpu.max or memory.max missing, unreadable, max or above the slot,
  and when a CI container on D1 (runner or daemon, by label) has no cpu or memory limit or one above the slot.
- It runs as RS_USER only, and reads only.
Each RED cell has its control (the split X budget of PLAN 3.2, green). Portable: the script loaded as a module with
its host paths pointed into a temporary folder; docker answered by a stand-in."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from tests.hetzner import dvtlib
from tests.hetzner.support import REPO

SCRIPT = os.path.join(REPO, 'linux-docker', 'bin', 'budget-check')
MIB = 1024 * 1024
BIN = b'a runscaler that advertises\n'
BIN_SHA = hashlib.sha256(BIN).hexdigest()
OLD_SHA = '4ae4b0f3' + '0' * 51 + '9082e'          # a pin not in ADVERTISING (v0.22.0's shape)
SMALL = 'test-lane-small'     # the small set's name in these cells: a stand-in (the public tree names no real one)
HOST = ('RUN_USER=ci-run\nRS_USER=ci-rs\nMAIN_SET=liveapp-linux-gate\nSMALL_SET=%s\n'
        'EXTRA1_SET=liveapp-linux-docker\nEXTRA1_DOCKER=yes\nEXTRA2_SET=liveapp-linux\n'
        'HOST_RESERVE_MIB=16384\nDVITEST=on\nDVTEST_USER=dvtest\n') % SMALL
SLICE = '[Slice]\nMemorySwapMax=0\nMemoryMax=49152M\nCPUQuota=3200%\n'
TOP = '''log-level = "info"
concurrent = %(concurrent)d
provider = "docker"

[docker]
socket = "/home/ci-run/run/docker.sock"
dind = false
network = "runners"
cpu = 8
memory = 12288
pids-limit = 8192

[slots]
socket = "/run/ci-slots/broker.sock"
dvitest = "on"
off-file = "/home/ci-rs/.config/runner/dvitest-off"
lease-max-min = 90
slot-cpus = 8
slot-memory-mib = 12288
'''
SET = '''
[[scaleset]]
name = "%s"
max-runners = %d
'''
DOCKER = '''
[scaleset.docker]
cpu = %d
memory = %d
'''
DIND = 'daemon-mode = "dind"\ndind-cpu = 6\ndind-memory = 10240\ndind-pids-limit = 16384\n'


def no_slots(cfg):
    """CFG without its [slots] table (a host config with no DVITEST line)"""
    a, b = cfg.split('\n[slots]\n')
    return a + '\n' + b.split('slot-memory-mib = 12288\n', 1)[1]


def split_x(concurrent=4, gate_max=4, docker_max=4, pool_max=4, small_max=4, extra=''):
    """PLAN 3.2's split X: gate 8/12288 (the top [docker]), Docker 2+6/2048+10240, pool 4/4096, small 2/2048"""
    return (TOP % dict(concurrent=concurrent) + SET % ('liveapp-linux-gate', gate_max) + extra
            + SET % ('liveapp-linux-docker', docker_max) + DOCKER % (2, 2048) + DIND
            + SET % ('liveapp-linux', pool_max) + DOCKER % (4, 4096)
            + SET % (SMALL, small_max) + DOCKER % (2, 2048))


class Host:
    """A temporary host: the host config, 03 (BIN_SHA and ADVERTISING as data), /proc/meminfo, the cgroup tree,
    RS_USER's home (config.toml, bin/runner). nproc 32, MemTotal 124071 MiB (the D81)."""

    def __init__(self, test, host=HOST, config=None, advertising=BIN_SHA, pin=BIN_SHA, nproc=32, mem_mib=124071):
        self.test = test
        self.root = os.path.realpath(tempfile.mkdtemp(prefix='budget-'))
        test.addCleanup(shutil.rmtree, self.root, True)
        self.home = self.p('home')
        self.cg = self.p('cg')
        self.write('etc/host.conf', host)
        self.write('setup/03-runscaler.sh', 'BIN_SHA=%s\nWAYBACK_BIN_SHA=%s\nADVERTISING="%s"\n'
                   % (pin, OLD_SHA, advertising))
        self.write('proc/meminfo', 'MemTotal:       %d kB\nMemFree:        1 kB\n' % (mem_mib * 1024))
        self.write('home/ci-rs/.config/runner/config.toml', split_x() if config is None else config)
        self.write('home/ci-rs/bin/runner', BIN.decode())
        self.slice = '/user.slice/user-1500.slice'
        self.cgfile(self.slice, 'memory.swap.max', '0\n')
        self.cgfile(self.slice, 'memory.max', '%d\n' % (4 * 12288 * MIB))
        self.cgfile(self.slice, 'cpu.max', '3200000 100000\n')
        self.write('etc/systemd/user-1500.slice.d/50-dvtest.conf', SLICE)
        self.containers = {}     # id -> dict(labels, name, nc, mem, pid, running, gone); its cgroup: container()
        self.docker_calls = []
        self.ps_ok = None        # D1 lost: only this many docker ps calls answer, later ones fail (rc 1)
        self.inspect_down = False   # D1 lost at the inspect: rc 1, no output
        self.inspects_ok = None     # D1 lost later: only this many docker inspect calls answer, later ones rc 1, no output
        self.m = dvtlib.load(SCRIPT, 'budget_check')
        for name, value in (('HOST_CONF', self.p('etc/host.conf')), ('S03', self.p('setup/03-runscaler.sh')),
                            ('PROCFS', self.p('proc')), ('CGROOT', self.cg), ('HOMES', self.home),
                            ('DROPIN', self.p('etc/systemd/user-%d.slice.d/50-dvtest.conf'))):
            p = mock.patch.object(self.m, name, value, create=True)
            p.start()
            test.addCleanup(p.stop)
        for name, value in (('nproc', lambda: nproc), ('uid_of', {'ci-rs': 1400, 'dvtest': 1500}.__getitem__),
                            ('euid', lambda: 1400), ('docker', self.fake_docker)):
            p = mock.patch.object(self.m, name, value)
            p.start()
            test.addCleanup(p.stop)

    def p(self, *a):
        return os.path.join(self.root, *a)

    def write(self, rel, text):
        os.makedirs(os.path.dirname(self.p(rel)), exist_ok=True)
        with open(self.p(rel), 'w') as f:
            f.write(text)

    def cgfile(self, rel, name, text):
        d = self.cg + rel
        os.makedirs(d, exist_ok=True)
        if text is None:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(os.path.join(d, name))
            return
        with open(os.path.join(d, name), 'w') as f:
            f.write(text)

    def scope(self, name='dvt-r1.scope', cpu='800000 100000\n', mem='%d\n' % (12288 * MIB)):
        rel = self.slice + '/user@1500.service/app.slice/' + name
        self.cgfile(rel, 'cgroup.events', 'populated 1\nfrozen 0\n')
        self.cgfile(rel, 'cpu.max', cpu)
        self.cgfile(rel, 'memory.max', mem)
        return rel

    def fake_docker(self, args):
        """docker -H D1 ARGS -> (rc, stdout): ps -q --filter label=K=V; inspect IDS (docker's JSON; an id that is gone:
        rc 1, the others' JSON), or inspect --format ... IDS (the text of the earlier reader)"""
        self.docker_calls.append(args)
        if args[:2] == ['-H', 'unix:///home/ci-run/run/docker.sock'] and args[2:5] == ['ps', '-q', '--filter']:
            if self.ps_ok is not None:
                if self.ps_ok <= 0:
                    return 1, ''
                self.ps_ok -= 1
            k, _, v = args[5][len('label='):].partition('=')
            out = ''.join(i + '\n' for i, c in sorted(self.containers.items())
                          if c['labels'].get(k) == v and c['gone'] != 'yes')
            for c in self.containers.values():
                if c['gone'] == 'after ps':
                    c['gone'] = 'yes'
            return 0, out
        if args[:2] == ['-H', 'unix:///home/ci-run/run/docker.sock'] and args[2] == 'inspect':
            if args[3] == '--format':
                return 0, ''.join('%s %d %d %d\n' % (c['name'], c['nc'], c['mem'], c['pid'] if c['running'] else 0)
                                  for c in (self.containers[i] for i in args[5:]))
            ids = args[3:]
            if self.inspect_down:
                return 1, ''
            if self.inspects_ok is not None:
                if self.inspects_ok <= 0:
                    return 1, ''
                self.inspects_ok -= 1
            found = [self.containers[i] for i in ids if self.containers[i]['gone'] not in ('yes', 'to inspect')]
            out = json.dumps([
                {'Id': c['id'], 'Name': c['name'], 'Config': {'Labels': c['labels']},
                 'HostConfig': {'NanoCpus': c['nc'], 'Memory': c['mem']},
                 'State': {'Running': c['running'], 'Pid': c['pid'] if c['running'] else 0}} for c in found])
            for c in found:        # a job that ends once inspected: exited (running False), or removed too
                if c.get('exits') == 'exited':
                    c['running'], c['exits'] = False, None
                elif c.get('exits') == 'removed':
                    c['gone'], c['exits'] = 'yes', None
            return (0 if len(found) == len(ids) else 1), out
        return 1, ''

    def container(self, cid, labels, name, nc, mem, cpu_max=None, mem_max=None, pid=None, leaf=None, running=True,
                  gone=None, instance=None, exits=None):
        """a CI container on D1: LABELS (K=V strings; INSTANCE adds runscaler.dind-instance), docker's request
        (nanocpus, memory) and the kernel's limits of its own cgroup docker-<cid>.scope (cpu.max, memory.max; default:
        what docker asked; '': no such file). LEAF: its pid's cgroup is that child of the container's (a dind daemon's
        `init`), whose limits are max. RUNNING False: exited (pid 0). GONE 'after ps': removed once listed; 'to
        inspect': listed, and inspect never finds it. EXITS (a CI job that ends during the census): once inspected
        (Running), 'exited' (a later inspect: not running) or 'removed' (gone from a later inspect and list)."""
        pid = pid or 7000 + len(self.containers)
        lab = dict(x.split('=', 1) for x in labels)
        if instance:
            lab['runscaler.dind-instance'] = instance
        self.containers[cid] = dict(id=cid, labels=lab, name=name, nc=nc, mem=mem, pid=pid, running=running, gone=gone,
                                    exits=exits)
        rel = '/user.slice/user-1300.slice/user@1300.service/docker-%s.scope' % cid
        self.write('proc/%d/cgroup' % pid, '0::%s\n' % (rel + '/' + leaf if leaf else rel))
        cm = cpu_max if cpu_max is not None else ('%d 100000\n' % (nc // 10000) if nc else 'max 100000\n')
        mm = mem_max if mem_max is not None else ('%d\n' % mem if mem else 'max\n')
        self.cgfile(rel, 'cpu.max', cm or None)
        self.cgfile(rel, 'memory.max', mm or None)
        if leaf:
            self.cgfile(rel + '/' + leaf, 'cpu.max', 'max 100000\n')
            self.cgfile(rel + '/' + leaf, 'memory.max', 'max\n')
        return rel

    def run(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = self.m.main(list(argv))
        return rc, out.getvalue() + err.getvalue()

    def render(self, config, *host):
        self.write('staged.toml', config)
        return self.run(self.p('staged.toml'), *host)


class Render(unittest.TestCase):
    def green(self, h, *argv):
        rc, out = h.run(*argv) if argv else h.render(split_x())
        self.assertEqual(rc, 0, out)
        self.assertNotIn('RED', out)
        return out

    def red(self, rc_out, *words):
        rc, out = rc_out
        self.assertEqual(rc, 1, out)
        for w in words:
            self.assertIn(w, out)
        return out

    def test_control_split_x_is_green_and_prints_the_slot_and_the_slice(self):
        out = self.green(Host(self))
        self.assertIn('dvitest slot: 8 cpus, 12288 MiB', out)
        self.assertIn('MemorySwapMax=0 MemoryMax=49152M CPUQuota=3200%', out)
        self.assertIn('cpu: 4 x 8 = 32 <= 32', out)
        self.assertIn('memory: 4 x 12288 + 16384 = 65536 MiB <= 124071 MiB', out)

    def test_overbooked_cpu(self):
        self.red(Host(self, nproc=31).render(split_x()), 'RED cpu: 4 x 8 = 32 > 31')
        self.green(Host(self, nproc=32))

    def test_overbooked_memory(self):
        self.red(Host(self, mem_mib=65535).render(split_x()), 'RED memory: 4 x 12288 + 16384 = 65536 MiB > 65535 MiB')
        self.green(Host(self, mem_mib=65536))

    def test_a_docker_set_s_slot_is_runner_plus_daemon(self):
        """the Docker set's 2 + 6 cpus and 2048 + 10240 MiB: its slot is the largest when the gate's is smaller"""
        h = Host(self, nproc=31)
        cfg = split_x().replace('cpu = 8\nmemory = 12288\n', 'cpu = 4\nmemory = 4096\n', 1)
        self.red(h.render(cfg), 'RED cpu: 4 x 8 = 32 > 31')

    def test_a_set_with_no_cpu_or_memory_is_red_never_0(self):
        h = Host(self)
        no_top = split_x().replace('cpu = 8\nmemory = 12288\n', '', 1)
        self.red(h.render(no_top), "RED 'liveapp-linux-gate' has no docker.cpu", "'liveapp-linux-gate' has no docker.memory")
        h = Host(self, nproc=1)
        self.red(h.render(no_top), "has no docker.cpu")
        self.red(h.render(split_x().replace('cpu = 8\n', 'cpu = "8"\n', 1)), "RED 'liveapp-linux-gate' has no docker.cpu")

    def test_the_reserve_must_be_in_the_host_config(self):
        self.red(Host(self, host=HOST.replace('HOST_RESERVE_MIB=16384\n', '')).render(split_x()), 'HOST_RESERVE_MIB')
        self.red(Host(self, host=HOST.replace('HOST_RESERVE_MIB=16384', 'HOST_RESERVE_MIB=lots')).render(split_x()),
                 'HOST_RESERVE_MIB')

    def test_sum_of_max_above_concurrent_needs_an_advertising_pin(self):
        h = Host(self, pin=OLD_SHA)
        self.red(h.render(split_x()), 'RED max-runners add up to 16 > concurrent 4', OLD_SHA[:12])
        h = Host(self, pin=OLD_SHA, host=HOST.replace('DVITEST=on\n', ''))     # control: the sums equal
        rc, out = h.render(no_slots(split_x(gate_max=1, docker_max=1, pool_max=1, small_max=1)))
        self.assertEqual(rc, 0, out)

    def test_dvitest_on_needs_an_advertising_pin(self):
        cfg = split_x(gate_max=1, docker_max=1, pool_max=1, small_max=1)
        self.red(Host(self, pin=OLD_SHA).render(cfg), 'RED DVITEST=on', OLD_SHA[:12])
        rc, out = Host(self, pin=OLD_SHA, host=HOST.replace('DVITEST=on', 'DVITEST=off')).render(
            cfg.replace('dvitest = "on"', 'dvitest = "off"'))
        self.assertEqual(rc, 0, out)

    def test_it_runs_as_rs_user_only(self):
        h = Host(self)
        with mock.patch.object(h.m, 'euid', lambda: 0):
            self.red(h.render(split_x()), 'REFUSE', 'ci-rs')

    def test_usage(self):
        h = Host(self)
        for argv in ((), ('a', 'b', 'c'), ('--live', 'x'), ('--bogus',), ('a', '--live')):
            self.assertEqual(h.run(*argv)[0], 2, argv)


class Live(unittest.TestCase):
    def live(self, h):
        return h.run('--live')

    def test_control_the_live_host_is_green(self):
        h = Host(self)
        h.scope()
        h.container('a1', ['managed-by=runner'], '/runner-1', 8 * 10 ** 9, 12288 * MIB)
        h.container('b2', ['runscaler.dind-managed=true'], '/dind-1', 6 * 10 ** 9, 10240 * MIB)
        rc, out = self.live(h)
        self.assertEqual(rc, 0, out)
        self.assertIn('2 CI containers', out)
        self.assertIn('1 dvitest scope', out)
        self.assertEqual(sorted(c[5] for c in h.docker_calls if c[2] == 'ps'),
                         ['label=managed-by=runner', 'label=runscaler.dind-managed=true'])

    def test_the_live_pin_is_the_installed_runscaler(self):
        h = Host(self)
        h.write('home/ci-rs/bin/runner', 'v0.22.0\n')
        rc, out = self.live(h)
        self.assertEqual(rc, 1, out)
        self.assertIn('RED max-runners add up to 16', out)

    def test_a_scope_above_the_slot_or_unlimited_is_red(self):
        for name, cpu, mem, word in (
                ('cpu above', '800001 100000\n', None, 'cpu.max'), ('cpu max', 'max 100000\n', None, 'cpu.max'),
                ('memory above', None, '%d\n' % (12288 * MIB + 1), 'memory.max'), ('memory max', None, 'max\n', 'memory.max'),
                ('cpu missing', '', None, 'cpu.max'), ('memory missing', None, '', 'memory.max')):
            with self.subTest(name):
                h = Host(self)
                rel = h.scope()
                if cpu is not None:
                    h.cgfile(rel, 'cpu.max', cpu or None)
                if mem is not None:
                    h.cgfile(rel, 'memory.max', mem or None)
                rc, out = self.live(h)
                self.assertEqual(rc, 1, out)
                self.assertIn('RED', out)
                self.assertIn(word, out)
                self.assertIn('dvt-r1.scope', out)

    def test_an_unreadable_scope_limit_is_red(self):
        h = Host(self)
        rel = h.scope()
        h.cgfile(rel, 'memory.max', None)
        os.mkdir(os.path.join(h.cg + rel, 'memory.max'))       # a read that fails: a folder
        rc, out = self.live(h)
        self.assertEqual(rc, 1, out)
        self.assertIn('memory.max', out)

    def test_the_slice_must_be_the_plan_s(self):
        for name, f, v in (('swap missing', 'memory.swap.max', None), ('swap max', 'memory.swap.max', 'max\n'),
                           ('memory other', 'memory.max', '%d\n' % (4 * 12288 * MIB + 1)),
                           ('cpu other', 'cpu.max', 'max 100000\n')):
            with self.subTest(name):
                h = Host(self)
                h.cgfile(h.slice, f, v)
                rc, out = self.live(h)
                self.assertEqual(rc, 1, out)
                self.assertIn('RED dvtest slice', out)
                self.assertIn(f, out)

    def test_a_container_with_no_limit_or_above_the_slot_is_red(self):
        for name, c in (('runner no cpu', (['managed-by=runner'], '/r', 0, 12288 * MIB)),
                        ('runner no memory', (['managed-by=runner'], '/r', 8 * 10 ** 9, 0)),
                        ('daemon above', (['runscaler.dind-managed=true'], '/d', 8 * 10 ** 9 + 1, MIB)),
                        ('daemon memory above', (['runscaler.dind-managed=true'], '/d', 10 ** 9, 12288 * MIB + 1))):
            with self.subTest(name):
                h = Host(self)
                h.container('c1', *c)
                rc, out = self.live(h)
                self.assertEqual(rc, 1, out)
                self.assertIn('RED container ' + c[1], out)

    def test_docker_that_does_not_answer_is_red(self):
        h = Host(self)
        h.fake_docker = None
        with mock.patch.object(h.m, 'docker', lambda args: (1, '')):
            rc, out = self.live(h)
        self.assertEqual(rc, 1, out)
        self.assertIn('RED D1', out)


class DindLimits(unittest.TestCase):
    """On a dind set, dind-cpu and dind-memory are whole numbers above 0 (the fork reads 0 as unlimited): absent, 0, a
    string or a float is RED naming the key, never a smaller slot; d81-root, which counts the same slots, refuses too."""

    def test_a_dind_limit_that_is_not_a_whole_number_above_0_is_red(self):
        for key in ('dind-cpu', 'dind-memory'):
            line = {'dind-cpu': 'dind-cpu = 6\n', 'dind-memory': 'dind-memory = 10240\n'}[key]
            for name, repl in (('absent', ''), ('0', key + ' = 0\n'), ('a string', key + ' = "6"\n'),
                               ('a float', key + ' = 6.5\n'), ('true', key + ' = true\n')):
                with self.subTest(key=key, value=name):
                    rc, out = Host(self).render(split_x().replace(line, repl))
                    self.assertEqual(rc, 1, out)
                    self.assertIn('RED', out)
                    self.assertIn(key, out)
                    self.assertNotIn('Traceback', out)
        rc, out = Host(self).render(split_x())                          # control: 6 -> the Docker set's slot is 8
        self.assertEqual(rc, 0, out)
        self.assertIn('dvitest slot: 8 cpus, 12288 MiB', out)


class TartPool(unittest.TestCase):
    """pool-size is the fork's key in [tart] and [scaleset.tart] (the set's over the top one): a high set whose resolved
    pool-size is above 0 is RED."""

    def test_a_high_set_with_a_tart_pool_size_is_red(self):
        for name, extra, top in (('the set\'s tart', 'priority = "high"\n\n[scaleset.tart]\npool-size = 1\n', ''),
                                 ('the top tart', 'priority = "high"\n', '\n[tart]\npool-size = 1\n')):
            with self.subTest(name):
                cfg = split_x(extra=extra).replace('\n[slots]\n', top + '\n[slots]\n', 1)
                self.assertIn('pool-size = 1', cfg)
                rc, out = Host(self).render(cfg)
                self.assertEqual(rc, 1, out)
                self.assertIn("RED 'liveapp-linux-gate': priority high with pool-size 1", out)
        for name, extra, top in (('the set\'s 0 over the top 1', 'priority = "high"\n\n[scaleset.tart]\npool-size = 0\n',
                                  '\n[tart]\npool-size = 1\n'),
                                 ('normal', 'priority = "normal"\n\n[scaleset.tart]\npool-size = 1\n', '')):
            with self.subTest('control ' + name):
                cfg = split_x(extra=extra).replace('\n[slots]\n', top + '\n[slots]\n', 1)
                rc, out = Host(self).render(cfg)
                self.assertEqual(rc, 0, out)


class SlotsAgree(unittest.TestCase):
    """The config agrees with the host config it is checked with: [slots] there exactly when the host config has a
    DVITEST line, its dvitest that value, slot-cpus and slot-memory-mib the largest slot; the sets the host config's
    (MAIN_SET, the EXTRA<n>_SET, SMALL_SET), daemon-mode "dind" on exactly those it marks EXTRA<n>_DOCKER=yes."""

    def test_control_split_x_agrees(self):
        rc, out = Host(self).render(split_x())
        self.assertEqual(rc, 0, out)
        self.assertIn('OK   [slots]', out)

    def test_each_disagreement_is_red(self):
        for name, host, cfg, word in (
                ('slot-cpus one less', HOST, split_x().replace('slot-cpus = 8', 'slot-cpus = 7'), 'slot-cpus'),
                ('slot-memory-mib one less', HOST, split_x().replace('slot-memory-mib = 12288', 'slot-memory-mib = 12287'),
                 'slot-memory-mib'),
                ('DVITEST and no [slots]', HOST, split_x().split('\n[slots]\n')[0] + '\n' + split_x().split(
                    'slot-memory-mib = 12288\n')[1], '[slots]'),
                ('[slots] and no DVITEST', HOST.replace('DVITEST=on\n', ''), split_x(), '[slots]'),
                ('dvitest on, DVITEST off', HOST.replace('DVITEST=on', 'DVITEST=off'), split_x(), 'dvitest'),
                ('a set the host config does not name', HOST.replace('EXTRA2_SET=liveapp-linux\n', ''), split_x(),
                 'liveapp-linux'),
                ('dind on a set not marked', HOST.replace('EXTRA1_DOCKER=yes\n', ''), split_x(), 'daemon-mode'),
                ('a marked set with no dind', HOST.replace('EXTRA2_SET=liveapp-linux\n',
                                                           'EXTRA2_SET=liveapp-linux\nEXTRA2_DOCKER=yes\n'), split_x(),
                 'daemon-mode')):
            with self.subTest(name):
                rc, out = Host(self, host=host).render(cfg)
                self.assertEqual(rc, 1, out)
                self.assertIn('RED', out)
                self.assertIn(word, out)


class NewHostConf(unittest.TestCase):
    """`budget-check CONFIG HOST_CONF`: a render-only check (C2, B4) judges the reserve, DVITEST and the sets from the
    host config the CONFIG was rendered from, not /etc's (which, before the change, is today's)."""

    def test_the_reserve_and_dvitest_are_the_named_host_config_s(self):
        h = Host(self, host=HOST.replace('HOST_RESERVE_MIB=16384\n', '').replace('DVITEST=on\n', ''))
        h.write('new.conf', HOST)
        rc, out = h.render(split_x(), h.p('new.conf'))
        self.assertEqual(rc, 0, out)
        self.assertIn('16384', out)
        rc, out = h.render(split_x())                                  # control: /etc's has no reserve
        self.assertEqual(rc, 1, out)

    def test_the_dvitest_rule_fires_from_the_named_host_config(self):
        cfg = split_x(gate_max=1, docker_max=1, pool_max=1, small_max=1)
        h = Host(self, pin=OLD_SHA, host=HOST.replace('DVITEST=on\n', ''))
        h.write('new.conf', HOST)
        rc, out = h.render(cfg, h.p('new.conf'))
        self.assertEqual(rc, 1, out)
        self.assertIn('RED DVITEST=on', out)

    def test_another_rs_user_in_the_named_host_config_is_refused(self):
        h = Host(self)
        h.write('new.conf', HOST.replace('RS_USER=ci-rs', 'RS_USER=ci-rx'))
        rc, out = h.render(split_x(), h.p('new.conf'))
        self.assertEqual(rc, 1, out)
        self.assertIn('REFUSE', out)


class LiveKernel(unittest.TestCase):
    """Live: each CI container's KERNEL limits (the cpu.max and memory.max of its own cgroup, which its pid's
    /proc/<pid>/cgroup is in or below: OwnCgroup), not only docker's request; a scope tree that cannot be walked is RED; dvtest's slice with no
    session (no cgroup: linger off) is judged by its installed drop-in, which must be the root change's text."""

    def live(self, h):
        return h.run('--live')

    def test_a_container_whose_kernel_limit_is_unset_unreadable_or_above_is_red(self):
        for name, kw in (('cpu.max max', dict(cpu_max='max 100000\n')), ('memory.max max', dict(mem_max='max\n')),
                         ('cpu.max above', dict(cpu_max='800001 100000\n')),
                         ('memory.max above', dict(mem_max='%d\n' % (12288 * MIB + 1))),
                         ('cpu.max missing', dict(cpu_max='')), ('no cgroup', dict(pid=99999))):
            with self.subTest(name):
                h = Host(self)
                h.container('c1', ['managed-by=runner'], '/r', 8 * 10 ** 9, 12288 * MIB, **kw)
                if name == 'no cgroup':
                    os.unlink(h.p('proc/99999/cgroup'))
                rc, out = self.live(h)
                self.assertEqual(rc, 1, out)
                self.assertIn('RED container /r', out)
        h = Host(self)                                                  # control: the kernel's equal docker's ask
        h.container('c1', ['managed-by=runner'], '/r', 8 * 10 ** 9, 12288 * MIB)
        rc, out = self.live(h)
        self.assertEqual(rc, 0, out)

    def test_a_scope_tree_that_cannot_be_walked_is_red(self):
        h = Host(self)
        h.scope()
        real = os.walk

        def broken(top, *a, **kw):
            err = kw.get('onerror')
            if err:
                err(PermissionError(13, 'Permission denied', top + '/user@1500.service'))
            return real(top, *a, **kw)
        with mock.patch.object(h.m.os, 'walk', broken):
            rc, out = self.live(h)
        self.assertEqual(rc, 1, out)
        self.assertIn('RED', out)
        self.assertIn('Permission denied', out)

    def test_a_slice_with_no_session_is_judged_by_its_drop_in(self):
        h = Host(self)
        for f in ('memory.swap.max', 'memory.max', 'cpu.max'):
            h.cgfile(h.slice, f, None)
        os.rmdir(h.cg + h.slice)
        rc, out = self.live(h)
        self.assertEqual(rc, 0, out)
        self.assertIn('no dvtest session', out)
        for name, text in (('another quota', SLICE.replace('3200%', '1600%')), ('none', None)):
            with self.subTest(name):
                h2 = Host(self)
                for f in ('memory.swap.max', 'memory.max', 'cpu.max'):
                    h2.cgfile(h2.slice, f, None)
                os.rmdir(h2.cg + h2.slice)
                if text is None:
                    os.unlink(h2.p('etc/systemd/user-1500.slice.d/50-dvtest.conf'))
                else:
                    h2.write('etc/systemd/user-1500.slice.d/50-dvtest.conf', text)
                rc, out = self.live(h2)
                self.assertEqual(rc, 1, out)
                self.assertIn('50-dvtest.conf', out)



class OwnCgroup(unittest.TestCase):
    """Live: a container's kernel limits are read at the CONTAINER's own cgroup (docker-<Id>.scope, its full id from
    docker inspect), never at its pid's leaf (the dind image moves the daemon's pid into <container>/init, which has no
    limits) and never above it (the user@ or slice level: D1's whole budget). A pid whose cgroup is not the container's
    or below it is RED (review r2, Opus P2-1)."""

    def daemon(self, h, **kw):
        h.container('d1', ['runscaler.dind-managed=true'], '/dind-1', 6 * 10 ** 9, 10240 * MIB, leaf='init', **kw)

    def test_a_daemon_moved_into_init_is_judged_at_its_container_s_cgroup(self):
        h = Host(self)
        self.daemon(h)
        rc, out = h.run('--live')
        self.assertEqual(rc, 0, out)
        self.assertIn('docker-d1.scope', out)

    def test_control_the_same_with_no_limit_on_the_container_is_red(self):
        h = Host(self)
        self.daemon(h, cpu_max='max 100000\n')
        rc, out = h.run('--live')
        self.assertEqual(rc, 1, out)
        self.assertIn('RED container /dind-1', out)

    def test_a_limit_only_above_the_container_is_red(self):
        h = Host(self)
        self.daemon(h, cpu_max='max 100000\n', mem_max='max\n')
        up = '/user.slice/user-1300.slice/user@1300.service'
        h.cgfile(up, 'cpu.max', '600000 100000\n')
        h.cgfile(up, 'memory.max', '%d\n' % (10240 * MIB))
        rc, out = h.run('--live')
        self.assertEqual(rc, 1, out)
        self.assertIn('RED container /dind-1', out)

    def test_a_pid_outside_the_container_s_cgroup_is_red(self):
        h = Host(self)
        h.container('r1', ['managed-by=runner'], '/r', 8 * 10 ** 9, 12288 * MIB)
        h.write('proc/%d/cgroup' % h.containers['r1']['pid'], '0::/user.slice/user-1300.slice/other.scope\n')
        h.cgfile('/user.slice/user-1300.slice/other.scope', 'cpu.max', '800000 100000\n')
        h.cgfile('/user.slice/user-1300.slice/other.scope', 'memory.max', '%d\n' % (12288 * MIB))
        rc, out = h.run('--live')
        self.assertEqual(rc, 1, out)
        self.assertIn('RED container /r', out)


class DindInstance(unittest.TestCase):
    """Live: the runner and the daemon of one DinD job (one runscaler.dind-instance) together fit one slot, by docker's
    request and by the kernel's limits; a container both label queries return is counted once (review r2, Codex
    P2-9)."""

    def job(self, h, runner, daemon, both=True):
        h.container('r1', ['managed-by=runner'] + (['runscaler.dind-managed=true'] if both else []), '/r1', *runner,
                    instance='i1')
        h.container('d1', ['runscaler.dind-managed=true'], '/d1', *daemon, instance='i1', leaf='init')

    def test_a_job_whose_runner_and_daemon_take_two_slots_is_red(self):
        h = Host(self)
        self.job(h, (8 * 10 ** 9, 12288 * MIB), (8 * 10 ** 9, 12288 * MIB))
        rc, out = h.run('--live')
        self.assertEqual(rc, 1, out)
        self.assertIn('RED dind instance i1', out)

    def test_the_memory_alone_over_one_slot_is_red(self):
        h = Host(self)
        self.job(h, (2 * 10 ** 9, 2048 * MIB), (6 * 10 ** 9, 10241 * MIB))
        rc, out = h.run('--live')
        self.assertEqual(rc, 1, out)
        self.assertIn('RED dind instance i1', out)

    def test_a_job_whose_kernel_limits_take_more_than_one_slot_is_red(self):
        """docker's requests fit one slot; the daemon's own cgroup allows 12288 MiB (each alone within the slot)"""
        h = Host(self)
        h.container('r1', ['managed-by=runner'], '/r1', 2 * 10 ** 9, 2048 * MIB, instance='i1')
        h.container('d1', ['runscaler.dind-managed=true'], '/d1', 6 * 10 ** 9, 10240 * MIB, instance='i1', leaf='init',
                    mem_max='%d\n' % (12288 * MIB))
        rc, out = h.run('--live')
        self.assertEqual(rc, 1, out)
        self.assertIn('RED dind instance i1: its cgroups', out)

    def test_control_a_job_of_one_slot_is_green_and_its_runner_counted_once(self):
        h = Host(self)
        self.job(h, (2 * 10 ** 9, 2048 * MIB), (6 * 10 ** 9, 10240 * MIB))
        rc, out = h.run('--live')
        self.assertEqual(rc, 0, out)
        self.assertIn('2 CI containers read', out)
        self.assertIn('dind instance i1: 8 cpus, 12288 MiB', out)


class Gone(unittest.TestCase):
    """Live: a container that exits or is removed between docker ps and docker inspect is not judged (logged), never a
    RED "no cgroup" (review r2, Opus P3-1); one still listed and not inspected is RED."""

    def test_an_exited_container_is_not_judged(self):
        h = Host(self)
        h.container('r1', ['managed-by=runner'], '/r', 8 * 10 ** 9, 12288 * MIB, running=False)
        rc, out = h.run('--live')
        self.assertEqual(rc, 0, out)
        self.assertIn('/r: not running', out)

    def test_a_removed_container_is_not_judged(self):
        h = Host(self)
        h.container('r1', ['managed-by=runner'], '/r', 8 * 10 ** 9, 12288 * MIB, gone='after ps')
        h.container('r2', ['managed-by=runner'], '/r2', 8 * 10 ** 9, 12288 * MIB)
        rc, out = h.run('--live')
        self.assertEqual(rc, 0, out)
        self.assertIn('r1: gone', out)

    def test_a_failed_inspect_then_a_failed_refresh_is_red_not_gone(self):
        """review r3, Codex P2-4: only a docker ps that ANSWERS can show that a container is gone; D1 lost after the
        list (the inspect fails with no output, then the refresh fails too) is RED, never 'gone'"""
        for name, kw in (('the inspect fails', dict(inspect_down=True)),
                         ('one inspect missing', dict(gone='to inspect'))):
            with self.subTest(name):
                h = Host(self)
                h.container('r1', ['managed-by=runner'], '/r', 8 * 10 ** 9, 12288 * MIB, gone=kw.get('gone'))
                h.inspect_down = kw.get('inspect_down', False)
                h.ps_ok = len(h.m.LABELS)          # the first list answers; the refresh does not
                rc, out = h.run('--live')
                self.assertEqual(rc, 1, out)
                self.assertIn('cannot read D1', out)
                self.assertNotIn('gone between', out)

    def test_control_a_failed_inspect_then_a_refresh_that_lists_none_is_gone(self):
        h = Host(self)
        h.container('r1', ['managed-by=runner'], '/r', 8 * 10 ** 9, 12288 * MIB, gone='after ps')
        h.inspect_down = True
        rc, out = h.run('--live')
        self.assertEqual(rc, 0, out)
        self.assertIn('r1: gone between', out)

    def test_control_one_inspect_cannot_answer_while_ps_lists_it_is_red(self):
        h = Host(self)
        h.container('r1', ['managed-by=runner'], '/r', 8 * 10 ** 9, 12288 * MIB, gone='to inspect')
        rc, out = h.run('--live')
        self.assertEqual(rc, 1, out)
        self.assertIn('RED', out)


class ExitsMidCensus(unittest.TestCase):
    """Live (review r4, Codex P2-3): a CI job may end after docker inspect said Running and before its /proc/<pid>/cgroup
    or its own cgroup's limits are read (C7 runs with CI on). When that read fails, a SUCCESSFUL refresh (docker inspect;
    when it does not find the container, a docker ps that answers) that shows the container exited or gone means "not
    judged". Still running with an unreadable read, or a refresh that fails, stays RED; and so does a limit that reads
    but is wrong (max, or above the slot), whatever the refresh says."""

    def ended(self, how, read, **h_kw):
        """a runner R1 that ends (HOW: exited or removed) once inspected, whose READ fails: 'proc' (its pid's cgroup
        file gone), 'limits' (its cgroup's cpu.max and memory.max gone); and a running control R2"""
        h = Host(self)
        rel = h.container('r1', ['managed-by=runner'], '/r1', 8 * 10 ** 9, 12288 * MIB, pid=7100, exits=how)
        h.container('r2', ['managed-by=runner'], '/r2', 8 * 10 ** 9, 12288 * MIB, pid=7200)
        if read == 'proc':
            os.unlink(h.p('proc/7100/cgroup'))
        else:
            h.cgfile(rel, 'cpu.max', None)
            h.cgfile(rel, 'memory.max', None)
        for k, v in h_kw.items():
            setattr(h, k, v)
        return h

    def test_a_job_that_exits_or_is_removed_after_the_inspect_is_not_judged(self):
        for how in ('exited', 'removed'):
            for read in ('proc', 'limits'):
                with self.subTest(how=how, read=read):
                    rc, out = self.ended(how, read).run('--live')
                    self.assertEqual(rc, 0, out)
                    self.assertIn('container /r1: %s since the inspect' % ('exited' if how == 'exited' else 'gone'),
                                  out)
                    self.assertIn('not judged', out)
                    self.assertIn('container /r2: its own cgroup', out)     # the other one is still judged
                    self.assertIn('2 CI containers read', out)

    def test_control_still_running_with_an_unreadable_read_is_red(self):
        for read in ('proc', 'limits'):
            with self.subTest(read=read):
                rc, out = self.ended(None, read).run('--live')
                self.assertEqual(rc, 1, out)
                self.assertIn('RED', out)
                self.assertNotIn('not judged', out)

    def test_a_failed_refresh_is_red(self):
        """the refresh inspect fails and the list then fails too, or still lists it: RED, never not judged"""
        for name, kw in (('inspect and list fail', dict(inspects_ok=1, ps_ok=len(LABELS_))),
                         ('inspect fails, still listed', dict(inspects_ok=1))):
            for read in ('proc', 'limits'):
                with self.subTest(name, read=read):
                    rc, out = self.ended(None, read, **kw).run('--live')
                    self.assertEqual(rc, 1, out)
                    self.assertIn('RED', out)
                    self.assertNotIn('not judged', out)

    def test_a_limit_that_reads_wrong_stays_red_when_the_job_then_exits(self):
        h = Host(self)
        h.container('r1', ['managed-by=runner'], '/r1', 8 * 10 ** 9, 12288 * MIB, mem_max='max\n', exits='exited')
        rc, out = h.run('--live')
        self.assertEqual(rc, 1, out)
        self.assertIn('memory.max max', out)
        self.assertNotIn('not judged', out)


LABELS_ = ('managed-by=runner', 'runscaler.dind-managed=true')     # budget-check's LABELS: two docker ps per list


class Reserve(unittest.TestCase):
    """`--reserve MIB` (the way back, step 3): the restored host config of before the change has no HOST_RESERVE_MIB;
    the operator's approved reserve is given on the line. A host config that has one must agree with it (review r2,
    Codex P2-10)."""
    OLD = HOST.replace('HOST_RESERVE_MIB=16384\n', '')

    def test_a_host_config_with_no_reserve_is_checked_with_the_given_one(self):
        h = Host(self, host=self.OLD)
        h.write('staged.toml', split_x())
        rc, out = h.run('--reserve', '16384', h.p('staged.toml'))
        self.assertEqual(rc, 0, out)
        self.assertIn('+ 16384 = 65536 MiB', out)
        rc, out = h.run('--reserve', '16384', '--live')
        self.assertEqual(rc, 0, out)

    def test_control_no_reserve_anywhere_is_red(self):
        h = Host(self, host=self.OLD)
        rc, out = h.render(split_x())
        self.assertEqual(rc, 1, out)
        self.assertIn('HOST_RESERVE_MIB', out)
        self.assertIn('--reserve', out)

    def test_a_given_reserve_that_is_not_the_host_config_s_is_red(self):
        h = Host(self)
        h.write('staged.toml', split_x())
        rc, out = h.run('--reserve', '8192', h.p('staged.toml'))
        self.assertEqual(rc, 1, out)
        self.assertIn('8192', out)

    def test_a_reserve_too_big_for_the_memory_is_red(self):
        h = Host(self, host=self.OLD)
        h.write('staged.toml', split_x())
        rc, out = h.run('--reserve', '80000', h.p('staged.toml'))
        self.assertEqual(rc, 1, out)
        self.assertIn('RED memory', out)

    def test_usage(self):
        h = Host(self)
        for argv in (('--reserve',), ('--reserve', 'x', 'a'), ('--reserve', '-1', 'a'), ('--reserve', '1'),
                     ('a', '--reserve', '1')):
            self.assertEqual(h.run(*argv)[0], 2, argv)

if __name__ == '__main__':
    unittest.main()


class Example(unittest.TestCase):
    """host.conf.example names every host-config key budget-check and d81-root read (Opus P3-8): a commented line
    KEY=... for an optional key."""

    def test_the_example_names_the_keys_of_the_slot_budget(self):
        with open(os.path.join(REPO, 'linux-docker', 'host.conf.example')) as f:
            text = f.read()
        for k in ('HOST_RESERVE_MIB', 'DVITEST', 'DVTEST_USER'):
            with self.subTest(k):
                self.assertRegex(text, r'(?m)^#?%s=\S+$' % k)
