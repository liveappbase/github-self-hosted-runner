"""A5's pin edit is a pin edit only (the D81 docker plan, A5; review r3, Codex P1-2): A5 moves 03's PINNED to the fork's
release (N.N.N-liveapp.N, downloaded from liveappbase/runscaler) and today's pin to WAYBACK (v0.22.0, from
ysya/runscaler). Its commit changes 03's pin block, pool-image.sh's PINS line (03's new sha256) and the text that names
the two versions (03's header and linux-docker/README.md); no test of the pin. (A5's own commit also edited
test_gh_deploy's README cell, for the way back to the release before that it added.) a5_tree makes that edit in a
copy of this tree, as mechanically as the plan states it (after A5: the next pin edit of the same kind, the fork's
next tag), and the cell runs the one-door suite (test_one_door.py) there: it must pass, with the README's download
from the fork's release for the new pin and the exact upstream digests kept for the way back.
Controls, each RED in the same copy: the README's pinned download left on upstream's release, and a way-back digest
that is not v0.22.0's. Container cells (test_one_door's Pool cells need a container): one module of the container
suite, run alone (a Pool cell needs /home/root to itself)."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from tests.hetzner.support import REPO, needs_container, rs_url
from tests.hetzner.test_one_door import UPSTREAM

TAG = '0.23.0-liveapp.3'                                 # A5's fork release (the D81 docker plan)
FORK_TGZ = hashlib.sha256(b'the fork release tarball (A5 fills the real one)').hexdigest()
FORK_BIN = hashlib.sha256(b'the fork release runner (A5 fills the real one)').hexdigest()
PINS = ('PINNED', 'TGZ_SHA', 'BIN_SHA', 'WAYBACK', 'WAYBACK_TGZ_SHA', 'WAYBACK_BIN_SHA', 'ADVERTISING')


def next_tag(pinned):
    """the fork release a pin edit moves to: A5's TAG, or (after A5) the fork's next one"""
    m = re.fullmatch(r'([0-9]+\.[0-9]+\.[0-9]+)-liveapp\.([0-9]+)', pinned)
    return '%s-liveapp.%d' % (m.group(1), int(m.group(2)) + 1) if m else TAG


def sub_once(text, old, new, where):
    if text.count(old) != 1:
        raise AssertionError('%s: %r is there %d times, want 1' % (where, old, text.count(old)))
    return text.replace(old, new)


def swap(text, pinned, wayback, new):
    """the text that names the pin PINNED and the way back WAYBACK, moved by the edit: the pin is NEW, the way back
    PINNED; the pin's download comes from NEW's own release"""
    text = text.replace(rs_url(pinned), rs_url(new))
    text = text.replace('v' + pinned, '\0PIN').replace('v' + wayback, 'v' + pinned).replace('\0PIN', 'v' + new)
    return text.replace('runscaler %s' % wayback, 'runscaler %s' % pinned)


def a5_tree(root, readme=True, wayback_bin=None):
    """A5's edit (before A5; after it, the next pin edit of the same kind) in the tree ROOT: 03's pin block (PINNED the
    fork's tag and its two digests, WAYBACK the pin before with its own two digests, ADVERTISING the fork's runner),
    the header's and the README's version text (README False: left as it is), then pool-image.sh's PINS line for 03.
    WAYBACK_BIN: another way-back runner digest (a control). Returns 03's pins before the edit, and NEW: the tag."""
    s03 = os.path.join(root, 'linux-docker', 'setup', '03-runscaler.sh')
    with open(s03) as f:
        text = f.read()
    pins = dict(re.findall(r'(?m)^(%s)=(.*)$' % '|'.join(PINS), text))
    new = next_tag(pins['PINNED'])
    edit = dict(PINNED=new, TGZ_SHA=FORK_TGZ, BIN_SHA=FORK_BIN, WAYBACK=pins['PINNED'],
                WAYBACK_TGZ_SHA=pins['TGZ_SHA'], WAYBACK_BIN_SHA=wayback_bin or pins['BIN_SHA'],
                ADVERTISING='"%s"' % FORK_BIN)
    if new != TAG:      # after A5: the fork's next runner, the one before still advertising
        edit.update(TGZ_SHA=hashlib.sha256(FORK_TGZ.encode()).hexdigest(),
                    BIN_SHA=hashlib.sha256(FORK_BIN.encode()).hexdigest())
        edit['ADVERTISING'] = '"%s %s"' % (edit['BIN_SHA'], pins['BIN_SHA'])
    for k, v in edit.items():
        text = sub_once(text, '\n%s=%s\n' % (k, pins[k]), '\n%s=%s\n' % (k, v), '03')
    head, sep, body = text.partition('\nset -')       # the header: the comment block before the code
    text = swap(head, pins['PINNED'], pins['WAYBACK'], new) + sep + body
    with open(s03, 'w') as f:
        f.write(text)
    if readme:
        path = os.path.join(root, 'linux-docker', 'README.md')
        with open(path) as f:
            doc = f.read()
        with open(path, 'w') as f:
            f.write(swap(doc, pins['PINNED'], pins['WAYBACK'], new))
    pimg = os.path.join(root, 'linux-docker', 'setup', 'pool-image.sh')
    with open(pimg) as f:
        p = f.read()
    with open(s03, 'rb') as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    p = re.sub(r'(?m)^PINS="\$S03=[0-9a-f]{64}$', 'PINS="$S03=%s' % digest, p)
    with open(pimg, 'w') as f:
        f.write(p)
    return dict(pins, NEW=new)


def copy_tree(test):
    """this tree's files (no .git, no caches) in a fresh folder"""
    root = os.path.realpath(tempfile.mkdtemp(prefix='a5-tree-'))
    test.addCleanup(shutil.rmtree, root, True)
    dst = os.path.join(root, 'tree')
    shutil.copytree(REPO, dst, symlinks=True, ignore=shutil.ignore_patterns('.git', '__pycache__'))
    return dst


def one_door(tree, *k):
    """the one-door suite (test_one_door.py) of TREE, in its own process; K: unittest -k patterns"""
    cmd = [sys.executable, '-I', '-B', '-m', 'unittest', 'discover', '-s', 'tests/hetzner', '-t', '.', '-p',
           'test_one_door.py']
    for x in k:
        cmd += ['-k', x]
    return subprocess.run(cmd, cwd=tree, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))


@needs_container
class A5Edit(unittest.TestCase):
    def test_the_one_door_suite_passes_on_a5_s_pin_edit(self):
        tree = copy_tree(self)
        before = a5_tree(tree)
        with open(os.path.join(tree, 'linux-docker', 'setup', '03-runscaler.sh')) as f:
            text = f.read()
        self.assertIn('\nPINNED=%s\n' % before['NEW'], text)
        self.assertIn('\nWAYBACK=%s\n' % before['PINNED'], text)
        if '-liveapp.' not in before['PINNED']:       # the way back is an upstream release: the suite knows its pins
            self.assertIn(before['PINNED'], UPSTREAM)
        with open(os.path.join(tree, 'linux-docker', 'README.md')) as f:
            self.assertIn(rs_url(before['NEW']), f.read())
        r = one_door(tree)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-6000:])
        self.assertRegex(r.stderr, r'\nOK\b')

    def test_control_the_readme_s_pinned_download_left_as_it_was_is_red(self):
        tree = copy_tree(self)
        before = a5_tree(tree, readme=False)
        r = one_door(tree, 'test_the_readme_downloads_the_pinned_runscaler')
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr[-3000:])
        self.assertIn(rs_url(before['NEW']), r.stderr)

    def test_control_a_way_back_digest_that_is_not_the_upstream_one_is_red(self):
        tree = copy_tree(self)
        with open(os.path.join(tree, 'linux-docker', 'setup', '03-runscaler.sh')) as f:
            if '-liveapp.' in re.search(r'(?m)^PINNED=(.*)$', f.read()).group(1):
                self.skipTest('after A5 the next edit\'s way back is a fork release; test_one_door checks the '
                              'upstream pins of the tree itself')
        before = a5_tree(tree, wayback_bin='0' * 64)
        r = one_door(tree, 'test_03_names_the_pinned_and_the_way_back_runscaler_in_one_block')
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr[-3000:])
        self.assertIn(UPSTREAM[before['PINNED']][1], r.stderr)


if __name__ == '__main__':
    unittest.main()
