"""03-runscaler.sh's EXTRA SETS (the D81 docker plan, A1; T2 Phase 2, generalized): sets beyond MAIN_SET and SMALL_SET.

- host.conf (root) names each extra set: EXTRA<n>_SET and EXTRA<n>_LABEL (n = 1..9, both or neither); pool.env holds
  its numbers: EXTRA<n>_MAX, EXTRA<n>_CPU, EXTRA<n>_MEMORY. A set in one file and not in the other is refused. They
  render between the main set and the small lane (the small lane stays the LAST set, whose [scaleset.docker] the
  render ends in), each with its label, max-runners, and its own cpu and memory.
- pool.env's SMALL_MAX (optional; absent: 1, as today) is the small lane's max-runners.
- `concurrent` is its own key: it may not be above the sum of every set's max-runners, and it may be below it only when
  the runscaler the render is for (the stage's VERSION, else ~/bin/runner, else the pinned one) is in 03's
  ADVERTISING list (a release that advertises only the slots a set can get: the D81 docker plan 3.1). Today's rule,
  CONCURRENT = MAX + 1, is that sum for two sets.
- A host.conf and pool.env without the new keys render BYTE FOR BYTE as today (fixtures/render-two-sets.toml, the
  render of 1a1fdc8; its header names 03's PINNED).
- image_of (03's and pool-image.sh's, one function) reads ONE image for ALL sets: as many runner-image lines as sets,
  all equal.
Pool cells run in a container (support.Pool)."""
import os
import re
import unittest

from tests.hetzner.support import REPO, Pool, digest, needs_container, ref, runscaler_pins

FIX = os.path.join(REPO, 'tests', 'hetzner', 'fixtures', 'render-two-sets.toml')


def golden():
    """FIX, its header's @PINNED@ the version 03 pins (a pin edit is no test edit)"""
    with open(FIX) as f:
        return f.read().replace('@PINNED@', runscaler_pins()['PINNED'])
S03 = os.path.join(REPO, 'linux-docker', 'setup', '03-runscaler.sh')
V0, V2 = digest(10), digest(12)
POOL = '\n[[scaleset]]\nurl = "https://github.com/your-org"\nname = "%s"\ntoken = "env:RUNNER_TOKEN_OWNER"\n' \
       'runner-group = "linux-ci"\nlabels = ["self-hosted", "%s"]\nmax-runners = %d\nrunner-image = "%s"\n\n' \
       '[scaleset.docker]\ncpu = %d\nmemory = %d\n'


def host(p, text):
    """host.conf += TEXT (root's, 0644)"""
    with open(p.path('host.conf')) as f:
        conf = f.read()
    p.write(p.path('host.conf'), conf + text, 0o644)


def sets(text):
    return re.findall(r'^name = "(.*)"$', text, re.M)


def advertising(p, *shas):
    """03's ADVERTISING line (in ~/build) names SHAS"""
    path = os.path.join(p.build, 'setup', '03-runscaler.sh')
    with open(path) as f:
        text = f.read()
    lines = re.findall(r'^ADVERTISING=.*$', text, re.M)
    if len(lines) != 1:
        raise AssertionError('03: %d ADVERTISING= lines, want 1' % len(lines))
    with open(path, 'w') as f:
        f.write(text.replace(lines[0] + '\n', 'ADVERTISING="%s"\n' % ' '.join(shas)))
    p.rewrite_pins()


class Text(unittest.TestCase):
    def test_the_advertising_list_is_one_line_of_sha256s(self):
        with open(S03) as f:
            text = f.read()
        lines = re.findall(r'^ADVERTISING="([0-9a-f ]*)"$', text, re.M)
        self.assertEqual(len(lines), 1, lines)
        for h in lines[0].split():
            self.assertRegex(h, r'^[0-9a-f]{64}$')


@needs_container
class TwoSets(unittest.TestCase):
    def test_two_sets_render_byte_for_byte_as_today(self):
        p = Pool(self)
        p.image_ref(V0)
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertEqual(p.config(), golden())

    def test_small_max_absent_is_1_and_set_is_its_max_runners(self):
        p = Pool(self)
        p.image_ref(V0)
        p.pool_env(CONCURRENT=7, SMALL_MAX=4)
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertEqual(re.findall(r'^max-runners = (\d+)$', p.config(), re.M), ['3', '4'])

    def test_concurrent_above_the_sum_of_max_is_refused(self):
        p = Pool(self)
        p.image_ref(V0)
        p.pool_env(CONCURRENT=5)
        r = p.s03('real')
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
        self.assertIn('CONCURRENT=5 is above the sum of the sets\' max-runners (4)', r.stdout)
        self.assertIsNone(p.config())

    def test_concurrent_below_the_sum_is_refused_unless_the_runscaler_advertises(self):
        p = Pool(self)
        p.image_ref(V0)
        p.pool_env(CONCURRENT=3)
        r = p.s03('real')
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
        self.assertIn('CONCURRENT=3 is below the sum of the sets\' max-runners (4)', r.stdout)
        self.assertIsNone(p.config())

    def test_control_concurrent_below_the_sum_with_an_advertising_runscaler(self):
        p = Pool(self)
        p.image_ref(V0)
        with open(os.path.join(p.build, 'setup', '03-runscaler.sh')) as f:
            pin = re.search(r'^BIN_SHA=([0-9a-f]{64})$', f.read(), re.M).group(1)
        advertising(p, pin)
        p.pool_env(CONCURRENT=3)
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertIn('concurrent = 3\n', p.config())


@needs_container
class Extra(unittest.TestCase):
    def three(self, p, **over):
        host(p, 'EXTRA1_SET=linux-ci-pool\nEXTRA1_LABEL=linux-ci-pool\n')
        n = dict(CONCURRENT=6, EXTRA1_MAX=2, EXTRA1_CPU=3, EXTRA1_MEMORY=3072)
        n.update(over)
        p.pool_env(**n)

    def test_an_extra_set_renders_with_its_label_max_cpu_and_memory(self):
        p = Pool(self)
        p.image_ref(V0)
        self.three(p)
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        today = golden()
        want = today.replace('concurrent = 4', 'concurrent = 6')
        cut = want.index('\n[[scaleset]]\nurl = "https://github.com/your-org"\nname = "linux-ci-small"')
        want = want[:cut] + POOL % ('linux-ci-pool', 'linux-ci-pool', 2, ref(V0), 3, 3072) + want[cut:]
        self.assertEqual(p.config(), want)

    def test_two_extra_sets(self):
        p = Pool(self)
        p.image_ref(V0)
        host(p, 'EXTRA1_SET=linux-ci-pool\nEXTRA1_LABEL=linux-ci-pool\nEXTRA2_SET=linux-ci-x\nEXTRA2_LABEL=linux-ci-x\n')
        p.pool_env(CONCURRENT=8, EXTRA1_MAX=2, EXTRA1_CPU=3, EXTRA1_MEMORY=3072, EXTRA2_MAX=2, EXTRA2_CPU=1,
                   EXTRA2_MEMORY=1024)
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertEqual(sets(p.config()), ['linux-ci-main', 'linux-ci-pool', 'linux-ci-x', 'linux-ci-small'])
        self.assertEqual(p.images(), [ref(V0)] * 4)

    def test_half_an_extra_set_is_refused(self):
        cases = (('EXTRA1_SET=linux-ci-pool\n', dict(EXTRA1_MAX=2, EXTRA1_CPU=3, EXTRA1_MEMORY=3072), 'EXTRA1_LABEL'),
                 ('EXTRA1_SET=linux-ci-pool\nEXTRA1_LABEL=linux-ci-pool\n', dict(EXTRA1_MAX=2, EXTRA1_CPU=3), 'EXTRA1_MEMORY'),
                 ('', dict(EXTRA1_MAX=2, EXTRA1_CPU=3, EXTRA1_MEMORY=3072), 'EXTRA1_SET'),
                 ('EXTRA1_SET=linux-ci-pool\nEXTRA1_LABEL=linux-ci-pool\n',
                  dict(EXTRA1_MAX=2, EXTRA1_CPU=3, EXTRA1_MEMORY=3072, EXTRA1_DIND_CPU=2), 'EXTRA1_DIND_CPU'),
                 ('EXTRA1_SET=linux-ci-main\nEXTRA1_LABEL=linux-ci-pool\n',
                  dict(EXTRA1_MAX=2, EXTRA1_CPU=3, EXTRA1_MEMORY=3072), 'twice'))
        for conf, nums, word in cases:
            with self.subTest(word):
                p = Pool(self)
                p.image_ref(V0)
                host(p, conf)
                n = dict(CONCURRENT=6)
                n.update(nums)
                p.pool_env(**n)
                r = p.s03('real')
                self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
                self.assertIn(word, r.stdout)
                self.assertIsNone(p.config())

    def test_real_with_no_digest_keeps_the_one_image_of_three_sets(self):
        p = Pool(self)
        p.image_ref(V0)
        self.three(p)
        self.assertEqual(p.s03('real').returncode, 0)
        p.image_ref(V2)
        p.pool_env(CONCURRENT=6, EXTRA1_MAX=2, EXTRA1_CPU=3, EXTRA1_MEMORY=2048)
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertEqual(p.images(), [ref(V0)] * 3)

    def test_three_sets_of_which_one_names_another_image_refuse(self):
        p = Pool(self)
        p.image_ref(V0)
        self.three(p)
        self.assertEqual(p.s03('real').returncode, 0)
        text = p.config()
        p.write(p.rpath('config.toml'), text.replace(ref(V0), ref(V2), 1), 0o600)
        r = p.s03('real')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('config.toml does not name ONE runner image', r.stdout)


if __name__ == '__main__':
    unittest.main()
