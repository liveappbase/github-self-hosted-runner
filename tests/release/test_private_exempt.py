"""tools/release-check --private-exempt FILE: the one exemption from the private list, red on planted inputs.

A merge made on GitHub's web page writes the merging account's email as the commit's author. Published history is not
rewritten, and the value stays on the private list, so every other place is still checked. FILE names full shas; for
those commits only, a private-list hit on line 1 of the commit's metadata (the author) is not RED. The committer line,
the message, every file version, the tag and every other commit are checked as before. A sha that is not on a
remote-tracking ref (not published) is not exempt. A usage error names a line number, never the line's text.

release-check runs from this repository against a temporary repository (with a bare "origin" it pushes to). That repo
is RED from other rules (no LICENSE, no shim), so each cell compares against a control run without the flag."""
import os
import re
import shutil
import subprocess
import unittest

from tests.studio.support_emudhra import REPO, ZSH, run, tmpdir, write

RC = os.path.join(REPO, 'tools', 'release-check')
VALUE = 'home-secret.example'
PRIV = 'x@' + VALUE
GIT_ENV = {'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_CONFIG_NOSYSTEM': '1'}
COUNT = re.compile(r'^release-check: RED, (\d+) finding')


class Repo:
    def __init__(self, tc):
        self.tc = tc
        self.d = tmpdir(tc)
        self.w = os.path.join(self.d, 'w')
        self.env = dict(GIT_ENV, HOME=self.d)
        self.git('init', '-q', '--bare', os.path.join(self.d, 'origin.git'), cwd=self.d)
        self.git('init', '-q', '-b', 'main', self.w, cwd=self.d)
        self.git('remote', 'add', 'origin', os.path.join(self.d, 'origin.git'))
        self.plist = os.path.join(self.d, 'private.txt')
        write(self.plist, VALUE + '\n')
        self.n = 0

    def git(self, *argv, cwd=None, env=None):
        r = run(['/usr/bin/git'] + list(argv), env=dict(self.env, **(env or {})), cwd=cwd or self.w)
        self.tc.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def commit(self, subject='c', author='t@t', name='t', committer='t@t', text=None, sign=False):
        self.n += 1
        write(os.path.join(self.w, 'f%d.txt' % self.n), text if text is not None else 'plain %d\n' % self.n)
        self.git('add', '-A')
        env = {'GIT_AUTHOR_NAME': name, 'GIT_AUTHOR_EMAIL': author, 'GIT_COMMITTER_NAME': 't',
               'GIT_COMMITTER_EMAIL': committer}
        self.git('commit', '-q', '-m', subject, *(['-S'] if sign else []), env=env)
        return self.git('rev-parse', 'HEAD').strip()

    def push(self, ref='HEAD:refs/heads/main'):
        self.git('push', '-q', 'origin', ref)

    def exempt(self, text):
        p = os.path.join(self.d, 'exempt.txt')
        write(p, text)
        return p

    def check(self, *extra, plist=True):
        argv = [ZSH, '-f', RC] + (['--private-list', self.plist] if plist else []) + list(extra)
        return run(argv, env=self.env, cwd=self.w)


def reds(r):
    return [l for l in r.stdout.splitlines() if l.startswith('RED ')]


def private_reds(r, sha):
    pre = 'RED home-private: commit %s (message, author, committer) line ' % sha[:12]
    return sorted(int(l[len(pre):].split(':')[0]) for l in reds(r) if l.startswith(pre))


def count(r):
    for l in r.stdout.splitlines():
        m = COUNT.match(l)
        if m:
            return int(m.group(1))
    return 0


def exemption_lines(r, sha):
    return [l for l in r.stdout.splitlines()
            if l == 'release-check: private-list exemption: commit %s line 1 (author)' % sha[:12]]


class PrivateExempt(unittest.TestCase):
    def ran(self, r):
        self.assertIn('release-check: checking HEAD', r.stdout, r.stdout + r.stderr)
        self.assertNotIn(VALUE, r.stdout + r.stderr)

    # E0 control and E1: the author line of a listed, published commit is not RED; generic rules still are.
    def test_author_line_of_listed_published_commit_is_exempt(self):
        g = Repo(self)
        g.commit()
        b = g.commit(author=PRIV, name='t 10.1.2.3')   # release-check: allow
        g.push()
        control = g.check()
        self.ran(control)
        self.assertEqual(private_reds(control, b), [1])          # E0: RED without the flag
        r = g.check('--private-exempt', g.exempt(b + '\n'))
        self.ran(r)
        self.assertEqual(private_reds(r, b), [])
        self.assertEqual(len(exemption_lines(r, b)), 1, r.stdout)
        self.assertIn('release-check: private-list exemption: 1 commit(s)', r.stdout)
        self.assertEqual(count(r), count(control) - 1)
        self.assertIn('RED home-generic: commit %s (message, author, committer) line 1: rfc1918-address' % b[:12],
                      r.stdout)

    # E2: the committer line stays RED; a listed commit with a clean author line is reported as stale.
    def test_committer_line_stays_red(self):
        g = Repo(self)
        b = g.commit(committer=PRIV)
        g.push()
        r = g.check('--private-exempt', g.exempt(b + '\n'))
        self.ran(r)
        self.assertEqual(private_reds(r, b), [2])
        self.assertEqual(exemption_lines(r, b), [])
        self.assertEqual(r.stdout.count('release-check: private-list exemption: commit %s: no private-list hit on '
                                        'its author line' % b[:12]), 1, r.stdout)

    # E3: the message (from line 3, the subject) stays RED.
    def test_message_stays_red(self):
        g = Repo(self)
        b = g.commit(subject='about ' + VALUE, author=PRIV)
        g.push()
        r = g.check('--private-exempt', g.exempt(b + '\n'))
        self.ran(r)
        self.assertEqual(private_reds(r, b), [3])
        self.assertEqual(len(exemption_lines(r, b)), 1)

    # E4: an older and a newer commit with the same author are RED; only the listed one is exempt.
    def test_only_the_listed_commit_is_exempt(self):
        g = Repo(self)
        a = g.commit(author=PRIV)
        b = g.commit(author=PRIV)
        c = g.commit(author=PRIV)
        g.push()
        r = g.check('--private-exempt', g.exempt(b + '\n'))
        self.ran(r)
        self.assertEqual((private_reds(r, a), private_reds(r, b), private_reds(r, c)), ([1], [], [1]))

    # E5: a file version that holds the value is RED, also when its commit is listed.
    def test_file_versions_stay_red(self):
        g = Repo(self)
        b = g.commit(author=PRIV, text='host %s\n' % VALUE)
        g.push()
        r = g.check('--private-exempt', g.exempt(b + '\n'))
        self.ran(r)
        self.assertEqual(private_reds(r, b), [])
        self.assertTrue([l for l in reds(r) if l.startswith('RED home-private: f1.txt@')], r.stdout)

    # E6: usage errors, each with its own text; none prints a line's text.
    def test_usage_errors(self):
        g = Repo(self)
        b = g.commit(author=PRIV)
        g.push()
        r = g.check('--private-exempt', g.exempt(b + '\n'), plist=False)      # fails in argument parsing
        self.assertEqual(r.returncode, 2)
        self.assertIn('--private-exempt needs --private-list', r.stderr)
        self.assertNotIn('release-check: checking', r.stdout)
        bad = {'short sha': 'abcdef012345','upper case': b.upper(), 'inline comment': b + ' # merge',
               'other text': 'not a sha', '64-hex': b + b[:24]}
        for what, line in bad.items():
            r = g.check('--private-exempt', g.exempt('# list\n%s\n%s\n' % (b, line)))
            self.assertEqual(r.returncode, 2, what)
            self.assertIn('release-check: usage: private-exempt file line 3: not a full 40-hex lower-case commit sha',
                          r.stderr, what)
            self.assertNotIn(line, r.stdout + r.stderr, what)
            self.assertNotIn('private-list exemption', r.stdout, what)   # the whole file is read before any output
        r = g.check('--private-exempt', g.exempt('# nothing\n\n'))
        self.assertEqual(r.returncode, 2)
        self.assertIn('private-exempt file has no sha', r.stderr)
        r = g.check('--private-exempt', os.path.join(g.d, 'absent.txt'))
        self.assertEqual(r.returncode, 2)
        self.assertIn('private-exempt file unreadable', r.stderr)
        r = g.check('--private-exempt', g.plist)                              # the list passed by mistake
        self.assertEqual(r.returncode, 2)
        self.assertNotIn(VALUE, r.stdout + r.stderr)
        r = g.check('--private-exempt', g.exempt(' %s\t\r\n' % b))           # control: a valid file runs
        self.assertNotEqual(r.returncode, 2, r.stderr)
        self.ran(r)
        self.assertEqual(private_reds(r, b), [])
        self.assertEqual(len(exemption_lines(r, b)), 1, r.stdout)

    # E7: a sha in a comment line is not an exemption.
    def test_commented_sha_is_not_exempt(self):
        g = Repo(self)
        a = g.commit()
        b = g.commit(author=PRIV)
        g.push()
        r = g.check('--private-exempt', g.exempt('# %s\n%s\n' % (b, a)))
        self.ran(r)
        self.assertEqual(private_reds(r, b), [1])

    # E8: a listed sha not reachable from the checked commit, or not in the repository, changes nothing.
    def test_unreachable_and_unknown_shas(self):
        g = Repo(self)
        g.commit()
        b = g.commit(author=PRIV)
        g.push()
        g.git('checkout', '-q', '-b', 'side')
        x = g.commit()
        g.push('side:refs/heads/side')
        g.git('checkout', '-q', 'main')
        control = g.check()
        unknown = '0123456789abcdef0123456789abcdef01234567'
        r = g.check('--private-exempt', g.exempt('%s\n%s\n' % (x, unknown)))
        self.ran(r)
        self.assertEqual(r.stdout.count('release-check: private-list exemption: %s is not reachable from HEAD' % x[:12]),
                         1, r.stdout)
        # a valid-looking line that is no commit is named by its line number, never by its text
        self.assertEqual(r.stdout.count('release-check: private-list exemption: line 2 is not a commit of this '
                                        'repository — not exempt'), 1, r.stdout)
        self.assertNotIn(unknown[:12], r.stdout + r.stderr)
        self.assertEqual(count(r), count(control))
        self.assertEqual(private_reds(r, b), [1])
        self.assertFalse([l for l in reds(r) if x[:12] in l], r.stdout)

    # E11: an annotated tag's object sha is not a commit: not exempt, and the commit it points to stays RED.
    def test_tag_object_sha_is_not_exempt(self):
        g = Repo(self)
        b = g.commit(author=PRIV)
        g.git('tag', '-a', 'v1', '-m', 'v1')
        g.push()
        t = g.git('rev-parse', 'v1').strip()
        self.assertNotEqual(t, b)
        r = g.check('--private-exempt', g.exempt(t + '\n'))
        self.ran(r)
        self.assertEqual(r.stdout.count('release-check: private-list exemption: line 1 is not a commit of this '
                                        'repository — not exempt'), 1, r.stdout)
        self.assertEqual(private_reds(r, b), [1])

    # E12: a file with no final newline: its last line is read like any other.
    def test_no_final_newline(self):
        g = Repo(self)
        a = g.commit()
        b = g.commit(author=PRIV)
        g.push()
        r = g.check('--private-exempt', g.exempt(b))
        self.ran(r)
        self.assertEqual(private_reds(r, b), [])
        self.assertEqual(len(exemption_lines(r, b)), 1, r.stdout)
        r = g.check('--private-exempt', g.exempt('%s\nnot a sha' % a))
        self.assertEqual(r.returncode, 2)
        self.assertIn('private-exempt file line 2: not a full 40-hex', r.stderr)

    # E9: a listed commit that is on no remote-tracking ref (not published) is not exempt.
    def test_unpublished_commit_is_not_exempt(self):
        g = Repo(self)
        g.commit()
        g.push()                       # an older commit is published, the listed one is not
        b = g.commit(author=PRIV)
        p = g.exempt(b + '\n')
        r = g.check('--private-exempt', p)
        self.ran(r)
        self.assertEqual(private_reds(r, b), [1])
        self.assertEqual(r.stdout.count('release-check: private-list exemption: %s is not on any remote-tracking ref '
                                        '— not exempt' % b[:12]), 1, r.stdout)
        g.push()                       # control: once published, it is exempt
        r = g.check('--private-exempt', p)
        self.ran(r)
        self.assertEqual(private_reds(r, b), [])
        self.assertEqual(len(exemption_lines(r, b)), 1, r.stdout)

    # E10: a signed commit with log.showSignature on: the author is still line 1.
    def test_signed_commit_with_show_signature(self):
        keygen = shutil.which('ssh-keygen', path='/usr/bin:/bin')
        if not keygen:
            self.skipTest('ssh-keygen absent: the signed-commit cell cannot run here')
        g = Repo(self)
        key = os.path.join(g.d, 'key')
        subprocess.run([keygen, '-q', '-t', 'ed25519', '-N', '', '-C', 'test', '-f', key], check=True,
                       capture_output=True)
        for k, v in (('gpg.format', 'ssh'), ('user.signingkey', key), ('log.showSignature', 'true')):
            g.git('config', k, v)
        b = g.commit(author=PRIV, sign=True)
        g.push()
        first = g.git('log', '-1', '--format=%an <%ae>', b).splitlines()[0]
        self.assertNotEqual(first, 't <%s>' % PRIV)                          # control: the setting is active
        control = g.check()
        r = g.check('--private-exempt', g.exempt(b + '\n'))
        self.ran(r)
        self.assertEqual(private_reds(r, b), [])
        self.assertEqual(len(exemption_lines(r, b)), 1, r.stdout)
        self.assertNotIn('no private-list hit', r.stdout)
        self.assertEqual(count(r), count(control) - 1)


if __name__ == '__main__':
    unittest.main()
