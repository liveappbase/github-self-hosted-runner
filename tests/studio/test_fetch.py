"""bin/fetch.sh on the manifest's runscaler row: a tarball of three members (runner, LICENSE, NOTICE, as our copy of
runscaler ships it) installs ONLY the `runner` member, at the row's DEST, and nothing else beside it.

A copy runs with curl a stub (it copies the planted tarball to its -o file and logs the URL) and DEST_ROOT in the
sandbox. The row is setup/downloads.manifest's own (KIND, URL, MEMBER; DEST moved under the sandbox), with the planted
tarball's digest. The control: the same tarball under a row whose MEMBER it does not hold is refused, and nothing is
installed.
"""
import hashlib
import io
import os
import tarfile
import unittest

from tests.studio.support import REPO, Sandbox

RUNNER = b'planted runscaler binary\n'


def tarball(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as t:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755 if name == 'runner' else 0o644
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def runscaler_row():
    with open(os.path.join(REPO, 'setup', 'downloads.manifest')) as f:
        rows = [l.split() for l in f if not l.startswith('#') and len(l.split()) == 5 and l.split()[3] == 'runner']
    if len(rows) != 1:
        raise AssertionError('setup/downloads.manifest has %d runscaler rows, want 1' % len(rows))
    return rows[0]


class TestFetchRunscaler(unittest.TestCase):
    def rig(self, member=None):
        sb = self.sb = Sandbox(self)
        root = sb.mkdir('ci')
        fake = sb.mkdir('fake')
        self.tgz = sb.path('planted.tgz')
        with open(self.tgz, 'wb') as f:
            f.write(tarball([('LICENSE', b'MIT licence text\n'), ('NOTICE', b'modified copy\n'), ('runner', RUNNER)]))
        with open(self.tgz, 'rb') as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        kind, url, _, m, dest = runscaler_row()
        self.assertEqual((kind, m, dest), ('file', 'runner', '/Users/ci/bin/runner'))
        self.url = url
        self.dest = os.path.join(root, 'bin', 'runner')
        man = sb.write(sb.path('manifest'), '%s %s %s %s %s\n' % (kind, url, digest, member or m, self.dest))
        sb.stub('curl', 'while (( $# > 1 )); do [[ $1 == -o ]] && { /bin/cp %s $2; exit $? }; shift; done; exit 22'
                % self.tgz, folder=fake)
        script = sb.copy_script('bin/fetch.sh', [('DEST_ROOT=/Users/ci ', 'DEST_ROOT=%s ' % root),
                                                 ('/usr/bin/curl', os.path.join(fake, 'curl'))])
        return sb.run(['/bin/zsh', '-f', script, man])

    def test_three_members_install_only_runner(self):
        r = self.rig()
        self.assertEqual((r.returncode, r.stderr), (0, ''), r.stdout)
        self.assertEqual(r.stdout, 'INSTALLED %s sha256 %s\n' % (self.dest, hashlib.sha256(RUNNER).hexdigest()))
        with open(self.dest, 'rb') as f:
            self.assertEqual(f.read(), RUNNER)
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.dest))), ['runner'])
        self.assertEqual(sorted(os.listdir(self.sb.path('ci'))), ['bin'])
        self.assertEqual(self.sb.calls('curl')[0][-1], self.url)

    def test_control_a_member_the_tarball_does_not_hold_is_refused(self):
        r = self.rig(member='runscaler')
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(r.stderr, 'REFUSE member runscaler not in %s\n' % self.url)
        self.assertFalse(os.path.exists(os.path.dirname(self.dest)))


if __name__ == '__main__':
    unittest.main()
