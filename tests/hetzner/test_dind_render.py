"""THE DOCKER SET and THE SLOTS of 03-runscaler.sh, and runner-start's guard of them (the D81 docker plan, A2).

- A Docker set is an extra set the host config (root's) marks EXTRA<n>_DOCKER=yes (only that exact value). Its job gets
  a daemon of its own (the fork's daemon-mode = "dind"): 03 renders, in that set's [scaleset.docker] only,
  daemon-mode = "dind", dind-image (the host config's EXTRA<n>_DIND_DIGEST, a digest: `docker:29-dind` floats),
  dind-cpu, dind-memory, dind-pids-limit (pool.env's EXTRA<n>_DIND_*, each > 0: 0 is unlimited), and
  dind-no-new-privileges = true; with EXTRA<n>_DIND_CAPS a list of capabilities (CAP:CAP...), also dind-capabilities
  and dind-seccomp-profile: 02-d1.sh's profile as RS_USER's own copy, ~/build/config/<PROFILE> (the fork, which runs
  as RS_USER, opens it; RUN_USER's ~/.config/docker copy is not RS_USER's to read), refused when it is not a regular
  file RS_USER can read whose sha256 is 02-d1.sh's PROFILE_SHA; EXTRA<n>_DIND_CAPS=privileged (only when B1 found no
  narrower list) renders neither, needs no profile, and the daemon is privileged. The global docker.dind stays false.
- pool.env's numbers are its own: an N_* variable 03 inherits is never read as one.
- `03 preview HOST_CONF POOL_ENV OUT` (C2): the render of the named host config and pool.env (each RS_USER's or root's,
  writable by its owner only; the host config's RS_USER is the caller) into OUT (a new .toml file outside
  ~/.config/runner), for the runscaler this release pins; it installs nothing, starts nothing, asks D1 and GitHub
  nothing, and writes OUT only when the render is whole.
- runner-start refuses daemon-mode, or any dind-* key, on a set the host config does not mark (the gate set among
  them), any daemon-mode but the exact "dind", a dind-* number missing or not above 0, a dind-image that is not a
  digest, a dind set without capabilities that the host config does not mark privileged, another seccomp profile,
  dind-no-new-privileges other than true, shared-volume and cache-volumes (everywhere, the dind set too), and priority
  (a macOS-host key: refused on a Linux host).
- [slots] (the host config's DVITEST=on|off; absent: no [slots], the render as today): socket /run/ci-slots/broker.sock,
  dvitest, off-file /home/<RS_USER>/.config/runner/dvitest-off, lease-max-min 90, slot-cpus and slot-memory-mib = the
  LARGEST slot of any set (a Docker set's runner plus its daemon). runner-start refuses any other value or key there.
- A render with a Docker set or [slots] needs a runscaler in 03's ADVERTISING list (the fork release that has them).
Container cells (support.Pool)."""
import hashlib
import os
import re
import unittest

from tests.hetzner.support import REPO, Pool, digest, needs_container, ref
from tests.hetzner.test_extra_sets import advertising, host, sets

V0 = digest(10)
DIND = 'sha256:' + 'e' * 64
CONF = ('EXTRA1_SET=linux-ci-docker\nEXTRA1_LABEL=linux-ci-docker\nEXTRA1_DOCKER=yes\nEXTRA1_DIND_DIGEST=%s\n'
        'EXTRA1_DIND_CAPS=SYS_ADMIN:NET_ADMIN:SYS_CHROOT\n' % DIND)
NUMS = dict(CONCURRENT=5, EXTRA1_MAX=1, EXTRA1_CPU=2, EXTRA1_MEMORY=2048, EXTRA1_DIND_CPU=6, EXTRA1_DIND_MEMORY=10240,
            EXTRA1_DIND_PIDS=16384)
PROFILE = '/home/root/build/config/seccomp-dind-v29.9.0.json'    # the dind daemon's; RS_USER=root in the sandbox
USERNS_MIN = 'seccomp-userns-min-v29.9.0.json'                   # 02-d1.sh's: D1's own daemon, never the dind one
# night 3 (2026-12-19, the D81's D1, docker:29.9.0-dind): the narrowest list that passed (Docker's 14 defaults + 2)
MEASURED = ('CHOWN DAC_OVERRIDE FSETID FOWNER MKNOD NET_RAW SETGID SETUID SETFCAP SETPCAP NET_BIND_SERVICE SYS_CHROOT '
            'KILL AUDIT_WRITE SYS_ADMIN NET_ADMIN').split()
LD = os.path.join(REPO, 'linux-docker')
BLOCK = ('\n[scaleset.docker]\ncpu = 2\nmemory = 2048\ndaemon-mode = "dind"\ndind-image = "docker@%s"\ndind-cpu = 6\n'
         'dind-memory = 10240\ndind-pids-limit = 16384\ndind-capabilities = ["SYS_ADMIN", "NET_ADMIN", "SYS_CHROOT"]\n'
         'dind-seccomp-profile = "%s"\ndind-no-new-privileges = true\n' % (DIND, PROFILE))
SLOTS = ('\n[slots]\nsocket = "/run/ci-slots/broker.sock"\ndvitest = "%s"\noff-file = "/home/root/.config/runner/dvitest-off"\n'
         'lease-max-min = 90\nslot-cpus = %d\nslot-memory-mib = %d\n')


def narrow(p, *shas):
    """03's NARROW_DIND line (in ~/build) names SHAS"""
    path = os.path.join(p.build, 'setup', '03-runscaler.sh')
    with open(path) as f:
        text = f.read()
    lines = re.findall(r'^NARROW_DIND=.*$', text, re.M)
    if len(lines) != 1:
        raise AssertionError('03: %d NARROW_DIND= lines, want 1' % len(lines))
    with open(path, 'w') as f:
        f.write(text.replace(lines[0] + '\n', 'NARROW_DIND="%s"\n' % ' '.join(shas)))
    p.rewrite_pins()


def pinned(p):
    """03's ADVERTISING and NARROW_DIND name the sandbox's pinned runscaler"""
    with open(os.path.join(p.build, 'setup', '03-runscaler.sh')) as f:
        sha = re.search(r'^BIN_SHA=([0-9a-f]{64})$', f.read(), re.M).group(1)
    advertising(p, sha)
    narrow(p, sha)


def docker_host(test, conf=CONF, nums=None, advertise=True):
    p = Pool(test)
    p.image_ref(V0)
    host(p, conf)
    n = dict(NUMS)
    n.update(nums or {})
    p.pool_env(**n)
    if advertise:
        pinned(p)
    return p


def start(p, text):
    """runner-start validate of TEXT (a config of the sandbox's ~/.config/runner) -> CompletedProcess"""
    f = p.rpath('cell.toml')
    p.write(f, text, 0o600)
    return p.run(['bash', os.path.join(p.build, 'bin', 'runner-start'), 'validate'],
                 env=dict(p.env(), RUNNER_START_CONFIG=f))


def data(path, key):
    """the one KEY=value line of a file, as data"""
    with open(path) as f:
        got = re.findall(r'^%s=(.*)$' % key, f.read(), re.M)
    if len(got) != 1:
        raise AssertionError('%s: %d %s= lines, want 1' % (path, len(got), key))
    return got[0]


class DindProfile(unittest.TestCase):
    """the dind daemon's own seccomp profile (night 3): 02-d1.sh's userns-min plus ONE rule, the key calls -> ENOSYS
    (38): inner runc then skips its session keyring (it does on ENOSYS, not on EPERM); no key call is allowed
    (request_key would make the kernel run a host helper). 03 and runner-start each pin its sha256, and agree."""

    def load(self, name):
        with open(os.path.join(LD, 'config', name), 'rb') as f:
            raw = f.read()
        import json
        return raw, json.loads(raw)

    def test_it_is_userns_min_plus_the_key_calls_as_enosys_and_nothing_else(self):
        _, base = self.load(USERNS_MIN)
        _, dind = self.load(os.path.basename(PROFILE))
        rule = {'names': ['keyctl', 'add_key', 'request_key'], 'action': 'SCMP_ACT_ERRNO', 'errnoRet': 38}
        self.assertEqual(dind['syscalls'][:-1], base['syscalls'])
        self.assertEqual(dind['syscalls'][-1], rule)
        self.assertEqual({k: v for k, v in dind.items() if k != 'syscalls'},
                         {k: v for k, v in base.items() if k != 'syscalls'})
        self.assertFalse([r for r in dind['syscalls'] if r.get('action') == 'SCMP_ACT_ALLOW'
                          and set(r['names']) & set(rule['names'])])

    def test_03_and_runner_start_name_it_and_pin_its_sha256(self):
        raw, _ = self.load(os.path.basename(PROFILE))
        s03, rs = os.path.join(LD, 'setup', '03-runscaler.sh'), os.path.join(LD, 'bin', 'runner-start')
        self.assertEqual(data(s03, 'DIND_PROFILE'), os.path.basename(PROFILE))
        self.assertEqual(data(rs, 'DIND_PROFILE'), os.path.basename(PROFILE))
        self.assertEqual(data(s03, 'DIND_PROFILE_SHA'), hashlib.sha256(raw).hexdigest())
        self.assertEqual(data(rs, 'DIND_PROFILE_SHA'), hashlib.sha256(raw).hexdigest())
        self.assertNotEqual(data(os.path.join(LD, 'setup', '02-d1.sh'), 'PROFILE'), os.path.basename(PROFILE))

    def test_the_documented_capability_list_is_the_measured_one(self):
        """review r1 (plan), Opus P2-1: host.conf.example's example and the README's list are night 3's, in full (the
        fork gives the daemon only the listed capabilities: R1's three alone did not start it)"""
        ex = data(os.path.join(LD, 'host.conf.example'), '#EXTRA1_DIND_CAPS')
        with open(os.path.join(LD, 'README.md')) as f:
            readme = re.findall(r'`EXTRA<n>_DIND_CAPS=([A-Z_:]+)`', f.read())
        self.assertEqual(len(readme), 1, readme)
        for got in (ex, readme[0]):
            self.assertEqual(sorted(got.split(':')), sorted(MEASURED))
            self.assertEqual(len(got.split(':')), len(MEASURED))
        with open(os.path.join(LD, 'host.conf.example')) as f:
            self.assertIn('only these', f.read())


@needs_container
class Render(unittest.TestCase):
    def test_the_docker_set_renders_its_daemon_keys_and_no_other_set_does(self):
        p = docker_host(self)
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        text = p.config()
        self.assertEqual(text.count(BLOCK), 1, text)
        self.assertEqual(text.count('daemon-mode'), 1)
        self.assertEqual(len(re.findall(r'^dind-', text, re.M)), 7)
        self.assertIn('\n[docker]\nsocket = "/home/root/run/docker.sock"\ndind = false\n', text)
        self.assertEqual(text.count('dind = '), 1)
        self.assertLess(text.index('name = "linux-ci-docker"'), text.index(BLOCK))
        self.assertLess(text.index(BLOCK), text.index('name = "linux-ci-small"'))

    def test_a_privileged_daemon_has_no_capability_or_seccomp_key(self):
        p = docker_host(self, CONF.replace('EXTRA1_DIND_CAPS=SYS_ADMIN:NET_ADMIN:SYS_CHROOT', 'EXTRA1_DIND_CAPS=privileged'))
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        text = p.config()
        self.assertNotIn('dind-capabilities', text)
        self.assertNotIn('dind-seccomp-profile', text)
        self.assertIn('dind-no-new-privileges = true\n', text)
        self.assertIn('privileged', r.stdout)

    def test_d1_s_own_profile_is_still_userns_min(self):
        """the dind daemon's profile is its own (DindProfile); 02-d1.sh's, D1's daemon's, does not change"""
        with open(os.path.join(REPO, 'linux-docker', 'setup', '02-d1.sh')) as f:
            self.assertEqual(re.findall(r'^PROFILE=(.*)$', f.read(), re.M), [USERNS_MIN])

    def bad(self, cases):
        """Each (name, host config, pool.env over NUMS (None: no such line), the word the refusal names): exit 1,
        nothing installed. The control first: the Docker host as it is renders."""
        p = docker_host(self)
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        for name, conf, over, word in cases:
            with self.subTest(name):
                n = dict(NUMS)
                n.update(over)
                p = docker_host(self, conf)
                p.pool_env(**dict((k, v) for k, v in n.items() if v is not None))
                r = p.s03('real')
                self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
                self.assertIn(word, r.stdout)
                self.assertIsNone(p.config())

    def test_the_host_config_s_bad_docker_keys_are_refused(self):
        plain = dict(EXTRA1_DIND_CPU=None, EXTRA1_DIND_MEMORY=None, EXTRA1_DIND_PIDS=None)
        self.bad((
            ('Yes', CONF.replace('EXTRA1_DOCKER=yes', 'EXTRA1_DOCKER=Yes'), {}, 'EXTRA1_DOCKER=Yes'),
            ('true', CONF.replace('EXTRA1_DOCKER=yes', 'EXTRA1_DOCKER=true'), {}, 'EXTRA1_DOCKER=true'),
            ('dind', CONF.replace('EXTRA1_DOCKER=yes', 'EXTRA1_DOCKER=dind'), {}, 'EXTRA1_DOCKER=dind'),
            ('no digest', CONF.replace('EXTRA1_DIND_DIGEST=%s\n' % DIND, ''), {}, 'EXTRA1_DIND_DIGEST'),
            ('a tag', CONF.replace('EXTRA1_DIND_DIGEST=%s' % DIND, 'EXTRA1_DIND_DIGEST=docker:29-dind'), {},
             'EXTRA1_DIND_DIGEST'),
            ('short', CONF.replace('EXTRA1_DIND_DIGEST=%s' % DIND, 'EXTRA1_DIND_DIGEST=sha256:eeee'), {}, 'EXTRA1_DIND_DIGEST'),
            ('no caps', CONF.replace('EXTRA1_DIND_CAPS=SYS_ADMIN:NET_ADMIN:SYS_CHROOT\n', ''), {}, 'EXTRA1_DIND_CAPS'),
            ('lower caps', CONF.replace('SYS_ADMIN:NET_ADMIN', 'sys_admin:NET_ADMIN'), {}, 'EXTRA1_DIND_CAPS'),
            ('empty cap', CONF.replace('SYS_ADMIN:NET_ADMIN', 'SYS_ADMIN::NET_ADMIN'), {}, 'EXTRA1_DIND_CAPS'),
            ('a cap twice', CONF.replace('SYS_ADMIN:NET_ADMIN', 'SYS_ADMIN:SYS_ADMIN'), {}, 'EXTRA1_DIND_CAPS'),
            ('a digest on a plain set', CONF.replace('EXTRA1_DOCKER=yes\n', ''), plain, 'EXTRA1_DIND_DIGEST'),
            ('docker on no set', 'EXTRA2_DOCKER=yes\n' + CONF, {}, 'EXTRA2_DOCKER')))

    def test_pool_env_s_bad_docker_numbers_are_refused(self):
        self.bad((('no dind cpu', CONF, dict(EXTRA1_DIND_CPU=None), 'EXTRA1_DIND_CPU'),
                  ('no dind pids', CONF, dict(EXTRA1_DIND_PIDS=None), 'EXTRA1_DIND_PIDS'),
                  ('a daemon mode', CONF, dict(EXTRA1_DOCKER=1), 'got [EXTRA1_DOCKER=1]'),
                  ('dind cpu 0', CONF, dict(EXTRA1_DIND_CPU=0), 'got [EXTRA1_DIND_CPU=0]')))

    def test_a_capability_list_needs_a_runscaler_that_can_run_it(self):
        """review r1 code, Opus P2-1: v0.23.0-liveapp.3 (the way back, in ADVERTISING) starts a daemon only privileged;
        a capability-list set for it would fail every Docker job: refused unless 03's NARROW_DIND names the runscaler"""
        from tests.hetzner.test_render import way_back
        priv = CONF.replace('EXTRA1_DIND_CAPS=SYS_ADMIN:NET_ADMIN:SYS_CHROOT', 'EXTRA1_DIND_CAPS=privileged')
        for name, conf, want in (('the way back, a list', CONF, 1), ('the way back, privileged', priv, 0)):
            with self.subTest(name):
                p = docker_host(self, conf)
                os.makedirs(os.path.join(p.HOME, 'bin'), exist_ok=True)
                wb = way_back(self, p, install=True)
                with open(os.path.join(p.build, 'setup', '03-runscaler.sh')) as f:
                    advertising(p, re.search(r'^BIN_SHA=([0-9a-f]{64})$', f.read(), re.M).group(1), wb)
                r = p.s03('real')
                self.assertEqual(r.returncode, want, r.stdout[-3000:] + r.stderr)
                if want:
                    self.assertIn('NARROW_DIND', r.stdout)
                    self.assertIsNone(p.config())
        p = docker_host(self)                              # the pinned one, not in NARROW_DIND
        narrow(p)
        r = p.s03('real')
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
        self.assertIn('NARROW_DIND', r.stdout)
        p = docker_host(self)                              # a NARROW_DIND that is not sha256s: every mode refuses
        narrow(p, 'FILL-ME')
        r = p.s03('real')
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
        self.assertIn('NARROW_DIND="FILL-ME" is not sha256s', r.stdout)
        self.assertIsNone(p.config())
        p = docker_host(self)                              # control: the pinned one, in NARROW_DIND
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)

    def test_a_docker_set_needs_an_advertising_runscaler(self):
        p = docker_host(self, advertise=False)
        r = p.s03('real')
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
        self.assertIn('ADVERTISING', r.stdout)
        self.assertIsNone(p.config())


@needs_container
class Slots(unittest.TestCase):
    def test_dvitest_on_renders_the_slots_at_the_largest_slot(self):
        """The largest slot: the Docker set's runner + daemon, 2 + 6 cpus and 2048 + 10240 MiB, above the main set's
        4 cpus and 4096 MiB."""
        p = docker_host(self, CONF + 'DVITEST=on\n')
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        text = p.config()
        self.assertEqual(text.count(SLOTS % ('on', 8, 12288)), 1, text)
        self.assertLess(text.index('\n[slots]\n'), text.index('\n[[scaleset]]\n'))

    def test_the_largest_slot_is_each_number_s_own_largest(self):
        p = docker_host(self, CONF + 'DVITEST=off\n', dict(CPU=9, MEMORY=1024))
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertIn(SLOTS % ('off', 9, 12288), p.config())

    def test_dvitest_on_with_no_docker_set(self):
        p = Pool(self)
        p.image_ref(V0)
        host(p, 'DVITEST=on\n')
        pinned(p)
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertIn(SLOTS % ('on', 4, 4096), p.config())

    def test_dvitest_other_values_are_refused(self):
        p = docker_host(self, CONF + 'DVITEST=off\n')
        self.assertEqual(p.s03('real').returncode, 0)            # the control
        for v in ('On', 'yes', '1'):
            with self.subTest(v):
                p = docker_host(self, CONF + 'DVITEST=%s\n' % v)
                r = p.s03('real')
                self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
                self.assertIn('DVITEST=%s' % v, r.stdout)

    def test_slots_need_an_advertising_runscaler(self):
        p = Pool(self)
        p.image_ref(V0)
        host(p, 'DVITEST=on\n')
        r = p.s03('real')
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
        self.assertIn('ADVERTISING', r.stdout)


@needs_container
class Seccomp(unittest.TestCase):
    """the rendered dind-seccomp-profile is RS_USER's own copy, and 03 checks it before it renders"""

    def test_control_the_profile_is_rs_user_s_copy_and_the_dind_one(self):
        p = docker_host(self)
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertIn('dind-seccomp-profile = "%s"\n' % PROFILE, p.config())
        self.assertTrue(PROFILE.startswith(p.HOME + '/build/config/'))
        want = data(os.path.join(LD, 'setup', '03-runscaler.sh'), 'DIND_PROFILE_SHA')
        with open(PROFILE, 'rb') as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), want)

    def test_a_profile_that_is_missing_or_not_the_dind_one_is_refused(self):
        def userns_min(f):
            with open(os.path.join(LD, 'config', USERNS_MIN), 'rb') as src, open(f, 'wb') as dst:
                dst.write(src.read())
        for name, spoil, word in (('missing', os.remove, 'seccomp'),
                                  ('changed', lambda f: open(f, 'a').write(' '), 'sha256'),
                                  ('02-d1.sh\'s userns-min under its name', userns_min, 'sha256'),
                                  ('a folder', lambda f: (os.remove(f), os.mkdir(f)), 'seccomp'),
                                  ('a symlink to a good copy', lambda f: (os.rename(f, f + '.real'), os.symlink(f + '.real', f)),
                                   'seccomp'),
                                  ('writable by its group', lambda f: os.chmod(f, 0o664), 'seccomp')):
            with self.subTest(name):
                p = docker_host(self)
                spoil(os.path.join(p.build, 'config', os.path.basename(PROFILE)))
                r = p.s03('real')
                self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
                self.assertIn(word, r.stdout)
                self.assertIsNone(p.config())

    def test_a_privileged_daemon_needs_no_profile(self):
        p = docker_host(self, CONF.replace('EXTRA1_DIND_CAPS=SYS_ADMIN:NET_ADMIN:SYS_CHROOT', 'EXTRA1_DIND_CAPS=privileged'))
        os.remove(os.path.join(p.build, 'config', os.path.basename(PROFILE)))
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)


@needs_container
class Inherited(unittest.TestCase):
    """pool.env's numbers are its own: N_* in 03's environment is never read as one"""

    def test_an_inherited_n_variable_is_not_a_number(self):
        p = Pool(self)
        p.image_ref(V0)
        env = dict(p.env(), N_SMALL_MAX='3', N_EXTRA2_MAX='1', N_EXTRA2_CPU='1', N_EXTRA2_MEMORY='1')
        r = p.run(['bash', os.path.join(p.build, 'setup', '03-runscaler.sh'), 'real'], env=env)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertEqual(re.findall(r'^max-runners = (\d+)$', p.config(), re.M), ['3', '1'])
        r = p.run(['bash', os.path.join(p.build, 'setup', '03-runscaler.sh'), 'real'], env=dict(env, N_SMALL_MAX='1'))
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)      # control: the same run without the odd one


@needs_container
class Preview(unittest.TestCase):
    """`03 preview HOST_CONF POOL_ENV OUT`: the config a new host config and pool.env render, for budget-check (C2)
    before the root change installs the host config"""

    def setup(self, docker=True):
        p = Pool(self)
        p.image_ref(V0)
        pinned(p)
        new = p.path('new-host.conf')
        with open(p.path('host.conf')) as f:
            p.write(new, f.read() + (CONF if docker else '') + 'DVITEST=on\n', 0o644)
        nums = os.path.join(p.HOME, 'new-pool.env')
        n = dict(CONCURRENT=4, CPU=4, MEMORY=4096, MAX=3, SMALL_CPU=2, SMALL_MEMORY=2048)
        if docker:
            n.update(NUMS)
        p.write(nums, ''.join('%s=%s\n' % kv for kv in n.items()), 0o600)
        return p, new, nums, os.path.join(p.HOME, 'preview.toml')

    def preview(self, p, *args):
        return p.s03('preview', *args)

    def nothing_installed(self, p):
        self.assertIsNone(p.config())
        for f in ('bin/runner-start', 'bin/runner', 'bin/pool-ready', '.config/systemd/user/runscaler.service'):
            self.assertFalse(os.path.lexists(os.path.join(p.HOME, f)), f)

    def test_it_renders_the_new_host_config_and_installs_nothing(self):
        p, new, nums, out = self.setup()
        r = self.preview(p, new, nums, out)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        with open(out) as f:
            text = f.read()
        self.assertEqual(text.count(BLOCK), 1, text)
        self.assertEqual(text.count(SLOTS % ('on', 8, 12288)), 1, text)
        self.assertEqual(sets(text), ['linux-ci-main', 'linux-ci-docker', 'linux-ci-small'])
        self.nothing_installed(p)
        self.assertNotIn('version', ' '.join(' '.join(c) for c in p.calls('docker')))

    def test_a_dind_profile_that_is_not_its_pinned_bytes_writes_no_out(self):
        """preview runs no runner-start: 03's own sha256 check is the one that refuses here (C2 before the root change)"""
        for name, raw in (('one byte', None), ('userns-min', USERNS_MIN)):
            with self.subTest(name):
                p, new, nums, out = self.setup()
                f = os.path.join(p.build, 'config', os.path.basename(PROFILE))
                if raw is None:
                    with open(f, 'a') as h:
                        h.write(' ')
                else:
                    with open(os.path.join(LD, 'config', raw), 'rb') as src, open(f, 'wb') as dst:
                        dst.write(src.read())
                r = self.preview(p, new, nums, out)
                self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
                self.assertIn('DIND_PROFILE_SHA', r.stdout)
                self.assertFalse(os.path.lexists(out))
                self.nothing_installed(p)
        p, new, nums, out = self.setup()                  # control: the pinned bytes render
        r = self.preview(p, new, nums, out)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)

    def test_it_refuses_what_a_render_refuses_and_writes_no_out(self):
        p, new, nums, out = self.setup()
        with open(new) as f:
            p.write(new, f.read().replace('EXTRA1_DOCKER=yes', 'EXTRA1_DOCKER=Yes'), 0o644)
        r = self.preview(p, new, nums, out)
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
        self.assertFalse(os.path.lexists(out))
        self.nothing_installed(p)

    def test_a_host_config_of_another_rs_user_or_writable_by_others_is_refused(self):
        # no Docker set here: the render would need no file of the other user's, so only the RS_USER check refuses it
        for name, edit, mode, word in (
                ('another RS_USER', lambda t: t.replace('\nRS_USER=root\n', '\nRS_USER=ci-rs\n'), 0o644, 'RS_USER'),
                ('group-writable', lambda t: t, 0o664, 'writable by its owner only')):
            with self.subTest(name):
                p, new, nums, out = self.setup(docker=False)
                with open(new) as f:
                    p.write(new, edit(f.read()), mode)
                os.chmod(new, mode)
                r = self.preview(p, new, nums, out)
                self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
                self.assertIn(word, r.stderr)
                self.assertFalse(os.path.lexists(out))
        p, new, nums, out = self.setup(docker=False)          # control: the same host config, ours and 0644, renders
        r = self.preview(p, new, nums, out)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)

    def test_its_arguments(self):
        p, new, nums, out = self.setup()
        for args in ((new, nums), (new, nums, p.rpath('config.toml')), (new, nums, p.rpath('x.toml')),
                     (new, nums, out[:-5] + '.txt')):
            with self.subTest(args):
                r = self.preview(p, *args)
                self.assertEqual(r.returncode, 2, r.stdout[-3000:] + r.stderr)

    def test_an_out_whose_folder_is_the_runner_config_folder_by_another_name_is_refused(self):
        """review r2, Codex P2-8: the OUT folder is compared RESOLVED (realpath): R/./, R/../runner/, a symlinked
        folder that leads into R, and a folder below R are all R's tree; nothing is written there"""
        p, new, nums, out = self.setup()
        R = p.R
        os.makedirs(os.path.join(R, 'sub'))
        os.symlink(R, os.path.join(p.HOME, 'alias'))
        os.makedirs(os.path.join(p.HOME, 'outer'))
        os.symlink(os.path.join(R, 'sub'), os.path.join(p.HOME, 'outer', 'in'))
        before = sorted(os.listdir(R))
        for o in (R + '/./x.toml', R + '/../runner/x.toml', os.path.join(p.HOME, 'alias', 'x.toml'),
                  os.path.join(R, 'sub', 'x.toml'), os.path.join(p.HOME, 'outer', 'in', 'x.toml')):
            with self.subTest(o):
                r = self.preview(p, new, nums, o)
                self.assertEqual(r.returncode, 2, r.stdout[-3000:] + r.stderr)
                self.assertEqual(sorted(os.listdir(R)), before)
                self.assertEqual(os.listdir(os.path.join(R, 'sub')), [])
        r = self.preview(p, new, nums, os.path.join(p.HOME, 'outer', 'x.toml'))    # control: a folder outside R
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(p.HOME, 'outer', 'x.toml')))


@needs_container
class Guard(unittest.TestCase):
    """runner-start validate of the Docker render (with DVITEST=on), changed one key at a time."""

    @classmethod
    def render(cls, test, conf=CONF + 'DVITEST=on\n'):
        p = docker_host(test, conf)
        r = p.s03('real')
        if r.returncode != 0:
            raise AssertionError(r.stdout[-3000:] + r.stderr)
        return p, p.config()

    def refused(self, p, text, why):
        r = start(p, text)
        self.assertEqual(r.returncode, 1, r.stdout[-2000:] + r.stderr)
        self.assertIn('REFUSE', r.stderr)
        self.assertIn(why, r.stderr)

    def test_control_the_render_passes(self):
        p, text = self.render(self)
        r = start(p, text)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr)

    def test_daemon_mode_on_the_gate_set_or_another_set_is_refused(self):
        p, text = self.render(self)
        main = re.sub(r'(?m)^(runner-image = .*\n)', r'\1\n[scaleset.docker]\ndaemon-mode = "dind"\n', text, count=1)
        self.refused(p, main, "'linux-ci-main': docker.daemon-mode")
        small = text + 'daemon-mode = "dind"\n'          # the render ends in the small lane's [scaleset.docker]
        self.refused(p, small, "'linux-ci-small': docker.daemon-mode")
        top = text.replace('\npids-limit = 8192\n', '\npids-limit = 8192\ndind-cpu = 2\n')
        self.refused(p, top, "'linux-ci-main': docker.dind-cpu")

    def test_daemon_mode_other_than_dind_is_refused(self):
        p, text = self.render(self)
        for v in ('host', 'Host', 'none', 'DinD', ' dind'):
            self.refused(p, text.replace('daemon-mode = "dind"', 'daemon-mode = "%s"' % v), 'daemon-mode')
        self.refused(p, text.replace('daemon-mode = "dind"', 'daemon-mode = "none"').replace('dind = false', 'dind = true'),
                     'dind')
        self.refused(p, text.replace('daemon-mode = "dind"\n', ''), 'daemon-mode')

    def test_the_daemon_numbers_must_be_written_and_above_0(self):
        p, text = self.render(self)
        for k, v in (('dind-cpu', '6'), ('dind-memory', '10240'), ('dind-pids-limit', '16384')):
            for bad in ('0', 'true', '-1', '"6"'):
                self.refused(p, text.replace('%s = %s\n' % (k, v), '%s = %s\n' % (k, bad)), k)
            self.refused(p, text.replace('%s = %s\n' % (k, v), ''), k)

    def test_dind_image_must_be_a_digest(self):
        p, text = self.render(self)
        for bad in ('docker:29-dind', 'docker', 'docker@sha256:%s' % 'abc', 'docker:29@%s' % DIND):
            self.refused(p, text.replace('docker@%s' % DIND, bad), 'dind-image')

    def test_no_capabilities_is_refused_unless_the_host_config_marks_privileged(self):
        p, text = self.render(self)
        priv = re.sub(r'(?m)^dind-(capabilities|seccomp-profile) = .*\n', '', text)
        self.refused(p, priv, 'dind-capabilities')
        self.refused(p, text.replace('["SYS_ADMIN", "NET_ADMIN", "SYS_CHROOT"]', '[]'), 'dind-capabilities')
        self.refused(p, text.replace('"SYS_CHROOT"]', '"sys_chroot"]'), 'dind-capabilities')
        self.refused(p, text.replace('dind-seccomp-profile = "%s"' % PROFILE,
                                     'dind-seccomp-profile = "%s"' % os.path.join(os.path.dirname(PROFILE), USERNS_MIN)),
                     'dind-seccomp-profile')
        self.refused(p, text.replace('dind-seccomp-profile = "%s"' % PROFILE, 'dind-seccomp-profile = "/tmp/x.json"'),
                     'dind-seccomp-profile')
        self.refused(p, re.sub(r'(?m)^dind-seccomp-profile = .*\n', '', text), 'dind-seccomp-profile')
        q, ptext = self.render(self, CONF.replace('SYS_ADMIN:NET_ADMIN:SYS_CHROOT', 'privileged') + 'DVITEST=on\n')
        r = start(q, ptext)                     # control: the host config marks it privileged
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr)
        self.refused(q, ptext.replace('dind-no-new-privileges = true\n', 'dind-no-new-privileges = true\n'
                                      'dind-capabilities = ["SYS_ADMIN"]\n'), 'dind-capabilities')

    def test_runner_start_checks_the_profile_s_bytes(self):
        """review r1 (plan), Opus P2-3: ~/build is replaced by every release install; a profile that changed under the
        same name after 03 rendered is refused at validate and run, before runscaler opens it"""
        p, text = self.render(self)
        r = start(p, text)                                          # control: the rendered file
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr)
        with open(PROFILE, 'rb') as f:
            raw = f.read()
        for name, spoil in (('one byte', raw[:-2] + b' ' + raw[-1:]), ('userns-min', None)):
            with self.subTest(name):
                if spoil is None:
                    with open(os.path.join(LD, 'config', USERNS_MIN), 'rb') as f:
                        spoil = f.read()
                with open(PROFILE, 'wb') as f:
                    f.write(spoil)
                self.refused(p, text, 'sha256')
        with open(PROFILE + '.real', 'wb') as f:                  # review r1 code, Opus P2-3: the right bytes,
            f.write(raw)                                            # through a symlink
        os.remove(PROFILE)
        os.symlink(PROFILE + '.real', PROFILE)
        self.refused(p, text, 'is not a regular file')
        os.remove(PROFILE)
        self.refused(p, text, 'is not a regular file')
        q, ptext = self.render(self, CONF.replace('SYS_ADMIN:NET_ADMIN:SYS_CHROOT', 'privileged') + 'DVITEST=on\n')
        os.remove(PROFILE)                                          # control: a privileged set reads no profile
        r = start(q, ptext)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr)

    def test_no_new_privileges_must_be_true(self):
        p, text = self.render(self)
        self.refused(p, text.replace('dind-no-new-privileges = true', 'dind-no-new-privileges = false'),
                     'dind-no-new-privileges')
        self.refused(p, text.replace('dind-no-new-privileges = true\n', ''), 'dind-no-new-privileges')

    def test_shared_and_cache_volumes_are_refused_on_the_dind_set(self):
        p, text = self.render(self)
        for line in ('shared-volume = "/s"', 'cache-volumes = ["a:/b"]'):
            self.refused(p, text.replace('dind-no-new-privileges = true\n', 'dind-no-new-privileges = true\n%s\n' % line),
                         'is not one the render writes')

    def test_priority_is_refused_on_a_linux_host(self):
        p, text = self.render(self)
        self.refused(p, text.replace('max-runners = 3\n', 'max-runners = 3\npriority = "high"\n', 1),
                     'priority is not one the render writes')
        self.refused(p, text.replace('provider = "docker"\n', 'provider = "docker"\npriority = "normal"\n'),
                     'priority is not one the render writes')
        self.refused(p, text.replace('max-runners = 3\n', 'max-runners = 3\npool-size = 1\n', 1),
                     'pool-size is not one the render writes')

    def test_the_slots_table_s_values(self):
        p, text = self.render(self)
        for old, new, why in (('socket = "/run/ci-slots/broker.sock"', 'socket = "/tmp/broker.sock"', 'slots.socket'),
                              ('dvitest = "on"', 'dvitest = "yes"', 'slots.dvitest'),
                              ('off-file = "/home/root/', 'off-file = "/home/ci-rs/', 'slots.off-file'),
                              ('lease-max-min = 90', 'lease-max-min = 60', 'slots.lease-max-min'),
                              ('slot-cpus = 8', 'slot-cpus = 0', 'slots.slot-cpus'),
                              ('slot-memory-mib = 12288', 'slot-memory-mib = true', 'slots.slot-memory-mib'),
                              ('lease-max-min = 90\n', '', 'slots.lease-max-min'),
                              ('lease-max-min = 90\n', 'lease-max-min = 90\ncap = 3\n', 'slots.cap is not one')):
            self.refused(p, text.replace(old, new), why)

    def test_the_slot_is_the_largest_slot_of_the_sets(self):
        """slot-cpus and slot-memory-mib are each the largest of any set's runner plus, on a Docker set, its daemon: one
        less, or one more, is refused (the render's 8 and 12288 pass: the control)"""
        p, text = self.render(self)
        for old, new in (('slot-cpus = 8', 'slot-cpus = 7'), ('slot-cpus = 8', 'slot-cpus = 9'),
                         ('slot-memory-mib = 12288', 'slot-memory-mib = 12287')):
            with self.subTest(new):
                self.refused(p, text.replace(old, new), 'the largest slot')

    def test_slots_are_there_exactly_when_the_host_config_has_dvitest_and_say_its_value(self):
        p, text = self.render(self)
        self.refused(p, text.replace('dvitest = "on"', 'dvitest = "off"'), 'DVITEST=on')
        no_slots = re.sub(r'\n\[slots\]\n(?:[a-z-]+ = .*\n)+', '\n', text)
        self.assertNotIn('[slots]', no_slots)
        self.refused(p, no_slots, 'DVITEST=on')
        q, plain = self.render(self, CONF)            # no DVITEST line: a [slots] table is refused, none passes
        r = start(q, plain)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr)
        self.refused(q, text, 'no DVITEST line')


if __name__ == '__main__':
    unittest.main()
