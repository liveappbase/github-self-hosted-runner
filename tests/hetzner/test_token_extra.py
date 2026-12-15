"""linux-docker/bin/runner-token with THE EXTRA SETS (the D81 docker plan, A1): its COMMON START accepts config.toml
only when its sets are exactly the host config's MAIN_SET, SMALL_SET and every EXTRA<n>_SET, in any order. A rotate on
a three-set host installs the token; a set config.toml names and the host config does not, or the reverse, refuses
with nothing changed. Container cells (tokenlib.Host)."""
import os
import unittest

from tests.hetzner.support import REPO, needs_container
from tests.hetzner.tokenlib import NEW, Host


def extra(h, conf='EXTRA1_SET=linux-ci-pool\nEXTRA1_LABEL=linux-ci-pool\n'):
    """h's host config gets CONF, pool.env one extra set's numbers, and 03 real renders the three sets (the unit
    stopped and disabled first: a render that changes the sets installs only then)"""
    h.write(h.path('host.conf'), h.read(h.path('host.conf')) + conf, 0o644)
    h.pool_env(CONCURRENT=6, EXTRA1_MAX=2, EXTRA1_CPU=3, EXTRA1_MEMORY=3072)
    unit = h.unit_now()
    h.set_unit(active=False, enabled=False)
    b = os.path.join(h.HOME, 'bin')
    os.rename(os.path.join(b, 'runner'), os.path.join(b, 'runner.tap'))     # 03 runs the pinned runscaler, not the tap
    os.rename(os.path.join(b, 'runner.pool'), os.path.join(b, 'runner'))
    try:
        r = h.s03('real')
    finally:
        os.rename(os.path.join(b, 'runner'), os.path.join(b, 'runner.pool'))
        os.rename(os.path.join(b, 'runner.tap'), os.path.join(b, 'runner'))
    if r.returncode != 0:
        raise AssertionError('03 real of three sets failed: ' + r.stdout[-3000:] + r.stderr)
    h.set_unit(active=unit['active'], enabled=unit['enabled'])


READER = ('while IFS= read -r l || [ -n "$l" ]; do\n'
          '  if [[ $l =~ ^EXTRA[1-9]_SET=([A-Za-z0-9][A-Za-z0-9._:/-]*)$ ]]; then EXTRA_SETS+=" ${BASH_REMATCH[1]}"; fi\n'
          'done < "$HOST_CONF"\n')


class OneReader(unittest.TestCase):
    def test_runner_token_and_pool_image_sh_read_the_extra_sets_alike(self):
        """ONE way to read the extra sets: runner-token's set check and pool-image.sh's SETS (the sets pool-ready
        and THE RUNS RULE wait for) both take every EXTRA<n>_SET line of the host config."""
        for rel, use in (('bin/runner-token', '"${MAIN_SET}" "${SMALL_SET}" $EXTRA_SETS'),
                         ('setup/pool-image.sh', 'SETS="${MAIN_SET} ${SMALL_SET}${EXTRA_SETS}"')):
            with open(os.path.join(REPO, 'linux-docker', rel)) as f:
                text = f.read()
            self.assertEqual(text.count(READER), 1, rel)
            self.assertEqual(text.count(use), 1, rel)
            self.assertLess(text.index(READER), text.index(use), rel)


@needs_container
class ExtraSets(unittest.TestCase):
    def test_a_rotate_on_a_host_with_an_extra_set_installs(self):
        h = Host(self)
        extra(h)
        self.assertIn('name = "linux-ci-pool"', h.config())
        r = h.rotate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(h.bytes(h.live), NEW.encode())

    def test_a_set_the_host_config_does_not_name_refuses(self):
        h = Host(self)
        extra(h)
        conf = h.read(h.path('host.conf'))
        h.write(h.path('host.conf'), conf.replace('EXTRA1_SET=linux-ci-pool\nEXTRA1_LABEL=linux-ci-pool\n', ''), 0o644)
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("config.toml's sets", r.stdout)
        self.assertNotEqual(h.bytes(h.live), NEW.encode())

    def test_an_extra_set_config_toml_does_not_name_refuses(self):
        h = Host(self)
        conf = h.read(h.path('host.conf'))
        h.write(h.path('host.conf'), conf + 'EXTRA1_SET=linux-ci-pool\nEXTRA1_LABEL=linux-ci-pool\n', 0o644)
        r = h.rotate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('EXTRA', r.stdout)
        self.assertNotEqual(h.bytes(h.live), NEW.encode())


if __name__ == '__main__':
    unittest.main()
