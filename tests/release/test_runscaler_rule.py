"""tools/release-check's runscaler rule, red on planted inputs.

The Studio runs our own MIT copy of runscaler (liveappbase/runscaler, a release with immutable assets). The manifest
row whose MEMBER is `runner` is checked two ways: its tarball digest is the release's own SHA256SUMS line for the
tarball's name (one line), and the sha256 of the `runner` member inside the digest-checked tarball is release-check's
pinned RUNSCALER_SHA. The binary is hashed, never run. Upstream's v0.22.1 row fails it: that release has no
SHA256SUMS, and its binary is not the pinned one.

release-check runs on a temporary repository that holds only its own copy and setup/downloads.manifest, so the rule's
findings are read alone (the repository is RED from other rules: no LICENSE, no shim). The tarball and the SHA256SUMS
are planted with --runscaler-tarball and --runscaler-sums: nothing is downloaded. The copy's RUNSCALER_SHA is set to
the planted `runner` member's sha256, unless a cell plants another. In the copy, the runscaler tarball's extraction runs
through a stub that logs each call, then runs /usr/bin/tar: a cell sees whether the tarball was unpacked."""
import hashlib
import io
import os
import re
import subprocess
import tarfile
import unittest

from tests.studio.support_emudhra import REPO, ZSH, tmpdir, write

GIT_ENV = {'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t',
           'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'}
NAME = 'runner-darwin-arm64.tar.gz'
URL = 'https://github.com/example-org/runscaler/releases/download/v0.0.0-x.1/' + NAME
UPSTREAM = 'https://github.com/ysya/runscaler/releases/download/v0.22.1/' + NAME
MEMBER = b'planted runscaler binary\n'
TAR_X = '/usr/bin/tar -xzf $work/runscaler.tgz'   # the runscaler tarball's extraction in release-check


def tarball(members):
    """A gzip tarball of (name, bytes) members, in this order."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as t:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755 if name == 'runner' else 0o644
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def h(data):
    return hashlib.sha256(data).hexdigest()


class Rule(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir(self)
        self.repo = os.path.join(self.d, 'repo')
        self.tgz = tarball([('LICENSE', b'MIT\n'), ('NOTICE', b'modified\n'), ('runner', MEMBER)])

    def check(self, row=None, tgz=None, sums=None, pin=None, rows=None, paths=None,
              runner_start='RUNNER=/Users/ci/bin/runner\n'):
        """Run the copy on a manifest with ROWS (default: the one runscaler ROW, default: URL with the planted
        tarball's digest); tgz and sums are the planted files' bytes; pin is the copy's RUNSCALER_SHA. -> its RED
        runscaler lines, after the proof that it ran."""
        tgz = self.tgz if tgz is None else tgz
        row = row or 'file %s %s runner /Users/ci/bin/runner' % (URL, h(tgz))
        rows = [row] if rows is None else rows
        sums = ('%s  %s\n' % (h(tgz), NAME)) if sums is None else sums
        with open(os.path.join(REPO, 'tools', 'release-check')) as f:
            text = f.read()
        m = re.findall(r'^RUNSCALER_SHA=([0-9a-f]{64})(?=[ \n])', text, re.M)
        self.assertEqual(len(m), 1, 'release-check has no single RUNSCALER_SHA= line')
        text = text.replace('\nRUNSCALER_SHA=%s' % m[0], '\nRUNSCALER_SHA=%s' % (pin or h(MEMBER)))
        self.assertGreaterEqual(text.count(TAR_X), 1, 'release-check has no runscaler extraction: %r' % TAR_X)
        self.tarlog = os.path.join(self.d, 'tar.log')
        stub = write(os.path.join(self.d, 'tar-stub'), '#!/bin/zsh -f\nprint -r -- "$*" >> %s\nexec /usr/bin/tar "$@"\n'
                     % self.tarlog, 0o755)
        text = text.replace(TAR_X, stub + ' -xzf $work/runscaler.tgz')
        write(os.path.join(self.repo, 'tools', 'release-check'), text, 0o755)
        write(os.path.join(self.repo, 'setup', 'downloads.manifest'), '# planted\n' + ''.join(r + '\n' for r in rows))
        if runner_start is not None:   # the runscaler row's DEST is runner-start's RUNNER (data: read, never run)
            write(os.path.join(self.repo, 'bin', 'runner-start'), '#!/bin/zsh -f\n' + runner_start)
        t, s = os.path.join(self.d, 'rs.tgz'), os.path.join(self.d, 'SHA256SUMS')
        with open(t, 'wb') as f:
            f.write(tgz)
        write(s, sums)
        env = dict(GIT_ENV, HOME=self.d, PATH='/usr/bin:/bin', LC_ALL='C')
        for argv in (['init', '-q'], ['add', '-A'], ['commit', '-q', '-m', 'runscaler rule test']):
            r = subprocess.run(['/usr/bin/git'] + argv, env=env, cwd=self.repo, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        t, s = paths or (t, s)
        r = subprocess.run([ZSH, '-f', os.path.join(self.repo, 'tools', 'release-check'),
                            '--runscaler-tarball', t, '--runscaler-sums', s],
                           env=env, cwd=self.repo, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        self.assertIn('release-check: checking ', r.stdout, r.stderr)   # it ran
        return [l for l in r.stdout.splitlines() if l.startswith('RED runscaler')]

    def extractions(self):
        if not os.path.exists(self.tarlog):
            return 0
        with open(self.tarlog) as f:
            return len(f.read().splitlines())

    def one(self, reds, text):
        self.assertEqual(len(reds), 1, reds)
        self.assertIn(text, reds[0])

    # the control: every part matches
    def test_control_a_matching_release_is_not_red(self):
        self.assertEqual(self.check(), [])
        self.assertEqual(self.extractions(), 1)      # it reached the extraction (and the member's hash)

    def test_a_star_in_the_sums_line_is_read(self):
        self.assertEqual(self.check(sums='%s *%s\n' % (h(self.tgz), NAME)), [])

    # the red-first case of the plan: upstream's v0.22.1 row (no SHA256SUMS in its release, another binary)
    def test_the_upstream_v0221_row_is_red(self):
        upstream = tarball([('runner', b'upstream runscaler v0.22.1\n')])
        reds = self.check(row='file %s %s runner /Users/ci/bin/runner' % (UPSTREAM, h(upstream)), tgz=upstream,
                          sums='')
        self.assertEqual(len(reds), 2, reds)
        self.assertIn("the release's SHA256SUMS has 0 lines for %s, want 1" % NAME, reds[0])
        self.assertIn('RUNSCALER_SHA (%s…) is not the sha256 of the runner binary in the tarball (%s…)'
                      % (h(MEMBER)[:12], h(b'upstream runscaler v0.22.1\n')[:12]), reds[1])

    def test_another_binary_is_red(self):
        self.one(self.check(pin='0' * 64),
                 'RUNSCALER_SHA (000000000000…) is not the sha256 of the runner binary in the tarball (%s…)'
                 % h(MEMBER)[:12])

    def test_a_sums_line_with_another_digest_is_red(self):
        self.one(self.check(sums='%s  %s\n' % ('1' * 64, NAME)),
                 "the manifest's runscaler digest (%s…) is not the release's SHA256SUMS line for %s (111111111111…)"
                 % (h(self.tgz)[:12], NAME))

    def test_a_sums_line_for_another_name_is_red(self):
        self.one(self.check(sums='%s  runner-linux-amd64.tar.gz\n' % h(self.tgz)),
                 "the release's SHA256SUMS has 0 lines for %s, want 1" % NAME)

    def test_two_sums_lines_for_the_name_are_red(self):
        self.one(self.check(sums='%s  %s\n%s  %s\n' % (h(self.tgz), NAME, h(self.tgz), NAME)),
                 "the release's SHA256SUMS has 2 lines for %s, want 1" % NAME)

    def test_a_tarball_that_is_not_the_manifests_is_red_and_not_unpacked(self):
        other = tarball([('runner', b'another\n')])
        reds = self.check(row='file %s %s runner /Users/ci/bin/runner' % (URL, h(self.tgz)), tgz=other,
                          sums='%s  %s\n' % (h(self.tgz), NAME))
        self.one(reds, 'the runscaler tarball is not the manifest\'s (sha256 %s…): RUNSCALER_SHA not checked'
                 % h(other)[:12])
        self.assertEqual(self.extractions(), 0)      # code review r1 (Codex 8): never unpacked

    def test_a_tarball_without_the_member_is_red(self):
        self.one(self.check(tgz=tarball([('LICENSE', b'MIT\n'), ('NOTICE', b'x\n')])),
                 "the runscaler tarball holds no member 'runner': RUNSCALER_SHA not checked")

    def test_no_runscaler_row_is_red(self):
        self.one(self.check(rows=['file %s %s softnet /Users/ci/x' % (URL, h(self.tgz))]),
                 'setup/downloads.manifest has 0 runscaler lines (MEMBER runner), want 1')

    def test_two_runscaler_rows_are_red(self):
        row = 'file %s %s runner /Users/ci/bin/runner' % (URL, h(self.tgz))
        self.one(self.check(rows=[row, row]), 'setup/downloads.manifest has 2 runscaler lines (MEMBER runner), want 1')

    # code review r1 (Codex 1): the gate checks what install will RUN. The row's KIND is `file` (install puts the one
    # member at DEST) and its DEST is /Users/ci/bin/runner (what runner-start runs), and no other row writes there
    def test_a_runscaler_row_of_kind_dir_is_red(self):
        self.one(self.check(row='dir %s %s runner /Users/ci/bin/runner' % (URL, h(self.tgz))),
                 "the runscaler row's KIND is 'dir', want 'file' (install puts the one member at its DEST)")

    def test_a_runscaler_row_with_another_dest_is_red(self):
        self.one(self.check(row='file %s %s runner /Users/ci/bin/runner-next' % (URL, h(self.tgz))),
                 "the runscaler row's DEST is '/Users/ci/bin/runner-next', want /Users/ci/bin/runner (what "
                 "runner-start runs)")

    def test_a_second_row_with_the_runner_dest_is_red(self):
        row = 'file %s %s runner /Users/ci/bin/runner' % (URL, h(self.tgz))
        other = 'file %s %s softnet /Users/ci/bin/runner' % (URL.replace('runscaler', 'other'), '2' * 64)
        self.one(self.check(rows=[row, other]),
                 'setup/downloads.manifest has 1 other line whose DEST is /Users/ci/bin/runner (only the runscaler '
                 'row may write it)')

    def test_no_single_runner_line_in_runner_start_is_red(self):
        for text in (None, '', 'RUNNER=/Users/ci/bin/runner\nRUNNER=/Users/ci/bin/other\n'):
            with self.subTest(runner_start=text):
                self.one(self.check(runner_start=text),
                         "bin/runner-start has no single RUNNER= line: the runscaler row's DEST is not checked")

    def test_control_the_real_manifests_other_rows_are_not_red(self):
        # the real manifest, its runscaler row's URL and digest swapped for the planted release (KIND and DEST kept)
        with open(os.path.join(REPO, 'setup', 'downloads.manifest')) as f:
            lines = f.read().splitlines()
        rows, n = [], 0
        for l in lines:
            w = l.split()
            if len(w) == 5 and w[3] == 'runner':
                n += 1
                self.assertEqual((w[0], w[4]), ('file', '/Users/ci/bin/runner'), l)
                l = ' '.join([w[0], URL, h(self.tgz), w[3], w[4]])
            rows.append(l)
        self.assertEqual(n, 1)
        self.assertGreater(len([l for l in rows if l and not l.startswith('#')]), 1)   # the other rows are there
        self.assertEqual(self.check(rows=rows), [])

    def test_unreadable_planted_files_are_red_never_green(self):
        t, s = os.path.join(self.d, 'absent.tgz'), os.path.join(self.d, 'absent')
        self.assertEqual(self.check(paths=(t, s)),
                         ['RED runscaler: cannot read --runscaler-sums %s: the runscaler digest not checked' % s,
                          'RED runscaler: cannot read --runscaler-tarball %s: RUNSCALER_SHA not checked' % t])

if __name__ == '__main__':
    unittest.main()
