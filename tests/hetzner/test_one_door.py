"""ONE DOOR FOR THE BINARY (runscaler 0.12 bump, Hetzner slice H2a; the H2 plan's M-1, M-2, R-8, H2-7 and R-4's belt).

- THE RUNSCALERS (M-2; H3 D1): 03-runscaler.sh names, in ONE block, the two runscalers this release knows: PINNED
  (TGZ_SHA, the release tarball's sha256; BIN_SHA, its `runner`'s) and WAY-BACK (WAYBACK_TGZ_SHA, WAYBACK_BIN_SHA: the
  pins of the release before), each by its constant; each version a tag, and an upstream one (N.N.N) with its real
  sha256s (UPSTREAM). README Install step 4 downloads the pinned one from its own release (rs_url: our fork's for
  N.N.N-liveapp.N). The cells read the versions from 03, so A5's pin edit needs no test edit (test_one_door_a5.py).
- ONE DOOR (M-1, H2a's half; R-8): `03 real` installs ~/bin/runner only on a fresh host (none there), through
  ~/bin/runner.new and a rename once its sha256 is checked (no partial binary under the name); on a host with one it
  leaves it as it is (bytes, inode, mtime) and validates with it. `03 real` (bare, or from a person's `up`), `03 render`
  (the updater's D3) and a person's `up` REFUSE, before any change, an installed runscaler that is neither the pinned
  nor the way-back one, naming `pool-image.sh runscaler` (the one step that changes it). The way-back one stages and
  switches images as the pinned one does (an image switch runs on the pinned one, or after a way back on the way-back
  one).
- NO EXPOSURE BEFORE THE COMPARE (H2-7): a person's `up` runs `03 real DIGEST --image-only`, and 03 then refuses, after
  its validate and before it installs config.real.toml or config.toml, a render that differs from config.toml in more
  than the runner-image lines (runner-release.sh's rr_same_but_image: comments and the log-file key line aside): a
  drifted host value never reaches config.toml, not for a moment (no rename onto it at any point, its sha, mtime and
  inode as they were), and nothing restarts. A bare `03 real` (Install step 9, a pool.env change) keeps its rule: it
  installs what it renders.
- BACK'S PAIR GUARD (R-4's belt; H3 R-5): a person's `back` refuses, before any put, a kept config.toml.pre-image with
  no log-file key, under every runscaler (runner-start refuses that config under every binary since H3 D2, so it would
  refuse it at the restart, and CI would be down). With a kept config that has the key, it rolls back as before. Each cell that claims a pair starts, or not, runs the INSTALLED runner-start's guard on it
  (test_render.guard: the systemctl substitute runs no runner-start; H2a review r1, Opus F3).
- THE ONE DOOR, over the tree (R-8; slice H2b-1): the programs of linux-docker/ write ~/bin/runner only by 03's two
  renames of ~/bin/runner.new (a fresh host's, and the stage of `pool-image.sh runscaler`), and runner.new only by 03's
  one install of a checked `runner`: THE CENSUS walks every line that names the binary, and each is one of those three
  WRITES or a READ the cell lists by its text, so a line of another shape among the spellings it walks is red (review
  r1: Codex F2, Opus F2; review r2: a split path, a folder variable, python's join, the folder as a destination: Opus
  F3, Codex F1; review r1 of H2c: the folder as the working folder, pathlib's joins, `bin/.`: opus F2, opus2 F3; a
  planted line in a COPY of the tree, never run; the spellings it does not walk: THE CENSUS's comment), and a copy of
  another file into the bin folder stays apart (its control). THE STAGED SELECTOR (R-2): `runner-start validate --staged` validates with
  ~/bin/runner.new; `validate` takes no other argument; `run` (with any argument, or any env var) and `delete` exec
  ~/bin/runner (H3 D2: runner-start hashes no runner any more). A fresh host's 03 real that ends between the
  install into runner.new and its rename leaves neither name (H2a review r1, Opus F4: the trap's cleanup).
The Text cells run anywhere; the others run the real scripts (pin lines rewritten) in a container (support.Pool). The
pool's PINNED runscaler is Pool's substitute (03's BIN_SHA rewritten to it); the WAY-BACK one is test_render.way_back's
(the same program, other bytes; 03's WAYBACK_BIN_SHA rewritten to it). An UNKNOWN one is
the pinned substitute with a line more.
"""
import os
import re
import shutil
import tempfile
import unittest

from tests.hetzner.support import (REPO, RUNSCALERS, Pool, digest, needs_container, ref, rs_url, runscaler_pins,
                                   sha256_file)
from tests.hetzner.test_render import UPNEW, UPV, Before, assignment, guard, starts, way_back, without_log_file

S03 = os.path.join(REPO, 'linux-docker', 'setup', '03-runscaler.sh')
PIMG = os.path.join(REPO, 'linux-docker', 'setup', 'pool-image.sh')
README = os.path.join(REPO, 'linux-docker', 'README.md')
V2, X = digest(12), digest(20)
TAGRE = re.compile(r'[0-9]+\.[0-9]+\.[0-9]+(-liveapp\.[0-9]+)?')    # 03's TAGRE: upstream's tag, or our fork's
DOOR = '`pool-image.sh runscaler`'
# the upstream releases (ysya/runscaler) a release of this repo may pin, PINNED or WAYBACK, by their real sha256s: the
# tarball's and its `runner`'s (the H3 builder re-derived both from the release tarball)
UPSTREAM = {'0.22.0': ('b37e6d4c27d937b6e2c9f7fefb3f1f0cbf0391896dbc9f943e81698556316b27',
                       '4ae4b0f34d9736e8ae0f68afbb8a4f83e3350b1804ec63bb37490e3ed0c9082e'),
            '0.12.0': ('76a8130fd553cfff5437fe70dd6ec1badd723469ea13e1679958d0200b67794c',
                       '4b8b45ae91430bd20391837955d0e44a90127ae8383710930596c302b2ffae74')}


def readme():
    with open(README) as f:
        return f.read()


def step(text, n):
    """README Install step N's text."""
    ins = text.split('\n## Install\n', 1)[1].split('\n## ', 1)[0]
    return ins.split('\n%d. ' % n, 1)[1].split('\n%d. ' % (n + 1), 1)[0]


def binary(p):
    """~/bin/runner as a change would show it: (sha256, mtime in ns, inode)."""
    rb = os.path.join(p.HOME, 'bin', 'runner')
    s = os.stat(rb)
    return sha256_file(rb), s.st_mtime_ns, s.st_ino


def unknown(p):
    """~/bin/runner becomes a runscaler this release does not know (the pinned substitute with a line more)."""
    rb = os.path.join(p.HOME, 'bin', 'runner')
    with open(rb, 'ab') as f:
        f.write(b'# another runscaler\n')


def files(p):
    """The home's files as Pool.snapshot reads them, less pool-image.sh's lock (a run writes its pid into it)."""
    return {k: v for k, v in p.snapshot().items() if not k.endswith('/pool-image.lock')}


class Pins(unittest.TestCase):
    def test_03_names_the_pinned_and_the_way_back_runscaler_in_one_block(self):
        """M-2 (H3 D1): the six lines, each once, one after the other, in this order: the pinned runscaler (the
        tarball's and its runner's sha256) and the way-back one (the pins of the release before). Each version is a
        tag, each sha256 64 hex, the two versions and the two runners differ, and a version of upstream's (N.N.N) has
        its real sha256s, UPSTREAM's: after A5 the way back, v0.22.0, keeps exactly the pins it has today."""
        p = runscaler_pins()
        with open(S03) as f:
            text = f.read()
        block = ''.join('%s=%s\n' % (k, p[k]) for k in RUNSCALERS)
        self.assertEqual(text.count('\n' + block), 1, 'the six lines are one block')
        for v, t, b in (('PINNED', 'TGZ_SHA', 'BIN_SHA'), ('WAYBACK', 'WAYBACK_TGZ_SHA', 'WAYBACK_BIN_SHA')):
            self.assertRegex(p[v], TAGRE.pattern + '$', v)
            for k in (t, b):
                self.assertRegex(p[k], '^[0-9a-f]{64}$', k)
            if '-liveapp.' not in p[v]:
                self.assertIn(p[v], UPSTREAM, '%s %s: an upstream release this suite does not know' % (v, p[v]))
                self.assertEqual((p[t], p[b]), UPSTREAM[p[v]], v)
        self.assertNotEqual(p['PINNED'], p['WAYBACK'])
        self.assertNotEqual(p['BIN_SHA'], p['WAYBACK_BIN_SHA'])

    def test_the_readme_downloads_the_pinned_runscaler(self):
        """M-2: Install step 4 downloads runscaler v<PINNED>'s tarball (PINNED as the cell above reads it in 03) from
        its own release (our fork's for N.N.N-liveapp.N, upstream's for N.N.N) into
        ~/build/dl/runner-linux-amd64.tar.gz, the file 03 checks by TGZ_SHA; no line of the README puts another release
        into that file."""
        text = readme()
        url = rs_url(runscaler_pins()['PINNED'])
        self.assertIn('-o ~/build/dl/runner-linux-amd64.tar.gz %s' % url, step(text, 4))
        into = re.findall(r'-o ~/build/dl/runner-linux-amd64\.tar\.gz (\S+?)\'?(?:\s|$)', text)
        self.assertEqual(sorted(set(into)), [url])

    def test_the_readme_says_what_03_does_with_the_runscaler(self):
        """M-1 as a person reads it: Install step 4 says 03 installs the download on a fresh host only, and step 9 that
        03 keeps a runscaler that is there (v<PINNED>, or v<WAYBACK>, the way back), refuses any other before it changes
        anything, and names the one step that changes it. The Files table says it too: what each of 03's modes does
        with ~/bin/runner (real: a fresh host's only, and keeps one that is there; render: installs nothing; stage, from
        `pool-image.sh runscaler`: replaces it), and that an image operation keeps it (slice H2b-1 review r1, Codex F4:
        49a2004's row said 03 "never replaces one that is there", which its stage does). "The log-file line" no longer
        says that 03 installs v0.9.5, and says a `back` to a config with no line refuses (H3 R-5)."""
        text = readme()
        s4, s9 = step(text, 4), step(text, 9)
        p = runscaler_pins()
        for w in ('v' + p['PINNED'], 'fresh host', DOOR):
            self.assertIn(w, s4)
        for w in ('fresh host', '`~/bin/runner.new`', 'v' + p['PINNED'], 'v' + p['WAYBACK'], 'the way back', DOOR,
                  'before it changes anything'):
            self.assertIn(w, s9)
        row = [l for l in text.splitlines() if l.startswith('| `setup/03-runscaler.sh` |')]
        self.assertEqual(len(row), 1)
        self.assertIn('fresh host', row[0])
        for w in ('`real` installs runscaler (by sha256) on a fresh host only, and keeps one that is there',
                  '`render` (the updater\'s) renders and validates a config into a file of its own and installs nothing',
                  '`stage` (from `pool-image.sh runscaler` only) replaces `~/bin/runner`',
                  'an image operation (`up`, `back`, `accept`, the updater\'s switch and rollback) keeps it'):
            self.assertIn(w, row[0])
        self.assertNotIn('never replaces one that is there', row[0])
        sec = text.split('\n## The log-file line\n', 1)[1].split('\n## ', 1)[0]
        self.assertNotIn('the release 03 installs', sec)
        for w in ('comment', 'way back', 'a `back` to a kept config with no line refuses'):
            self.assertIn(w, sec)


def code_lines(path):
    """(line number, line) of each line of a program that is not a whole-line comment."""
    with open(path, errors='replace') as f:
        return [(i, l.rstrip('\n')) for i, l in enumerate(f, 1) if not l.lstrip().startswith('#')]


# THE CENSUS (R-8; slice H2b-1 review r1: Codex F2, Opus F2; review r2: Opus F3, Codex F1; review r1 of H2c: opus F2,
# opus2 F3): every line of linux-docker/ (but the README) that is not a whole-line comment and NAMES the binary:
# bin/runner (and bin/runner.new; not runner-start, runner-updater), also with the path split (`"$HOME/bin"/runner`,
# `~/bin/'runner'`, `bin//runner`, `bin/./runner`) or joined (python's `'bin', 'runner'`, or a join that ends in
# 'runner'; pathlib's `/ 'runner'`); runner.new; a `runner` in a folder variable (`$d/runner`, `${d}/runner`); one of
# the words RB, NEWBIN, RUNNER (03's and runner-start's names for it) in any form ($X, ${X}, X=, python's RUNNER); a
# line that names RS_USER's bin FOLDER itself (`$HOME/bin`, `~/bin/`, `bin/.`, `%h/bin`, `/home/USER/bin`, quoted or
# not) together with a `runner` (a folder destination: `install … runner "$HOME/bin/"`); a variable set to that folder
# (`d=$HOME/bin`, python's `d = os.path.join(home, 'bin')`, pathlib's `d = Path.home() / 'bin'`); and a line that makes
# that folder the WORKING folder (`cd` or `pushd` into it, python's `os.chdir` of a path that ends in it: the line
# itself is read, since what follows it may name `runner` alone). Each is one of 03's three WRITES or a READ listed here
# by its text (a line that reads the binary or names it in a text, and 03's trap, which removes a runner.new it made):
# a line of these spellings that is neither is red (a new writer, a new reader, a new name), so a reviewer reads it
# before it is listed. It does NOT walk, and review reads instead: a variable that holds the home or the file name (`h=$HOME` then
# `"$h/bin/"`; `n=runner` then `"$HOME/bin/$n"`), string concatenation (`home + '/bin/' + 'runner'`), a file name split
# by quotes (`"$HOME/bin/run"ner`) and a glob (`~/bin/runne[r]`). A copy of another file into that folder (by its name
# or by the folder) names none of these: it stays apart (APART, below).
NAMES = re.compile('|'.join((
    r'bin/runner(?![-_A-Za-z0-9])|runner\.new|(?<![A-Za-z0-9_])(?:RB|NEWBIN|RUNNER)(?![A-Za-z0-9_])',
    r'bin(?:["\']|/|\./)+runner(?:\.new)?(?![-_.A-Za-z0-9])',                                   # a split path
    r'["\']bin["\']\s*,\s*["\']runner(?:\.new)?["\']|,\s*["\']runner(?:\.new)?["\']\s*\)',      # python's join
    r'/\s*["\']runner(?:\.new)?["\']',                                                          # pathlib's join
    r'\$\{?[A-Za-z_][A-Za-z0-9_]*\}?["\']?/+(?:\./)*["\']?runner(?:\.new)?(?![-_./A-Za-z0-9])')))  # a folder variable
BINDIR = r'(?:\$HOME|\$\{HOME\}|~|%h|/home/[^/\s"\']+)["\']?/+(?:\./)*bin'   # RS_USER's bin folder
ITSELF = r'["\']?(?:/\.?)*["\']?(?=[\s;|&)]|$)'                                 # ... as itself (`bin/.` too), no file
FOLDER = re.compile(BINDIR + ITSELF)
A_RUNNER = re.compile(r'(?<![-A-Za-z0-9_.])runner(?:\.new)?(?![-A-Za-z0-9_.])')    # the file name `runner`, as a word
ALIAS = re.compile(r'(?:^|[\s;(])[A-Za-z_][A-Za-z0-9_]*=["\']?' + BINDIR + ITSELF
                   + r'|[A-Za-z_][A-Za-z0-9_]*\s*=\s*os\.path\.join\([^)]*["\']bin["\']\s*\)'
                   r'|[A-Za-z_][A-Za-z0-9_]*\s*=\s*[^=\n]*/\s*["\']bin["\']\s*(?:#.*)?$')     # pathlib's
CHDIR = re.compile(r'(?:^|[\s;&|(])(?:cd|pushd)\s+(?:--\s+)?["\']?' + BINDIR + ITSELF)   # the working folder
PYCHDIR = re.compile(r'\bos\.chdir\(')                                                # ... python's, of a path
BINJOIN = re.compile(r'["\']bin["\']\s*\)|/\s*["\']bin["\'](?!\s*/)')    # that ends in it: a join, pathlib's


def names_binary(line):
    """Does LINE (no whole-line comment) name the binary, as THE CENSUS reads it (the comment above)?"""
    return bool(NAMES.search(line) or (FOLDER.search(line) and A_RUNNER.search(line)) or ALIAS.search(line)
                or CHDIR.search(line) or (PYCHDIR.search(line) and (FOLDER.search(line) or BINJOIN.search(line))))


S03R = 'setup/03-runscaler.sh'
WRITES = [(S03R, 'install -m 755 "$tmp/runner" "$NEWBIN"; sha "$NEWBIN" "$BIN"'),
          (S03R, 'mv -f "$NEWBIN" "$RB"; NEWBIN='), (S03R, 'mv -f "$NEWBIN" "$RB"; NEWBIN=')]
READS = [
    ('setup/install-release.sh',     # W4 X-4: a release's install line names a moved runscaler pin, never changes it
     'rb=$(sha256sum < "$HOME/bin/runner" 2> /dev/null | cut -d \' \' -f 1)'),
    ('bin/runner-start',
     'RUNNER=/home/${RS_USER}/bin/runner   # the file exec runs: ~/bin/runner, or runner.new (--staged)'),
    ('bin/runner-start',
     'validate) case $#:${2-} in 1:) ;; 2:--staged) RUNNER=$RUNNER.new ;; *) die "usage: runner-start run|validate [--staged]|delete NAME" ;; esac; args=(validate) ;;'),
    ('bin/runner-start',
     'exec "$RUNNER" "${args[@]}" --config "$CONFIG"'),
    ('setup/03-runscaler.sh',
     'MODE=${1-} DIGEST= STAGED= ONLY= NEWBIN= VERSION= RULE= PHOST= PPOOL= POUT='),
    ('setup/03-runscaler.sh',
     'trap \'rm -rf "${tmp:?}"; [ -z "$NEWBIN" ] || rm -f -- "$NEWBIN"; [ "${#PUBS[@]}" = 0 ] || rm -f -- "${PUBS[@]}"; [ -z "$STAGED" ] || [ "$kept" = 1 ] || rm -f -- "$STAGED"\' EXIT'),
    ('setup/03-runscaler.sh',
     'RB=$HOME/bin/runner   # ONE DOOR (the header)'),
    ('setup/03-runscaler.sh',
     "VSEL=   # runner-start validate's selector: --staged in THE STAGE (the header), so it runs ~/bin/runner.new"),
    ('setup/03-runscaler.sh',
     'say "runscaler: ~/bin/runner (ONE DOOR: 03 installs one on a fresh host, and in THE STAGE)"'),
    ('setup/03-runscaler.sh',
     'DL=$(dl_of "$VERSION") VSEL=--staged NOTCH="config.toml and $RB NOT changed"'),
    ('setup/03-runscaler.sh',
     'NEWBIN=$RB.new   # from here on every exit before the rename removes it (the trap): one a cut left too'),
    ('setup/03-runscaler.sh',
     'got=$(sha256sum < "$RB" 2> /dev/null) || got=none'),
    ('setup/03-runscaler.sh',
     'ok "$RB is $was; this stage puts runscaler v$VERSION in its place (from $DL)"'),
    ('setup/03-runscaler.sh',
     'elif [ -e "$RB" ] || [ -L "$RB" ]; then'),
    ('setup/03-runscaler.sh',
     'got=$(sha256sum < "$RB" 2> /dev/null) || got='),
    ('setup/03-runscaler.sh',
     '"$BIN_SHA") ok "$RB is runscaler v$PINNED, the one this release pins: kept as it is" ;;'),
    ('setup/03-runscaler.sh',
     '"$WAYBACK_BIN_SHA") ok "$RB is runscaler v$WAYBACK, the way back: kept as it is" ;;'),
    ('setup/03-runscaler.sh',
     'die "$RB (sha256 ${got:0:12}) is neither runscaler v$PINNED (BIN_SHA) nor v$WAYBACK (WAYBACK_BIN_SHA), the two this release knows: 03 never replaces a runscaler that is there, and only pool-image.sh runscaler changes it; $what" ;;'),
    ('setup/03-runscaler.sh',
     'die "there is no $RB, so the render cannot be validated: install this release first (03 real); nothing staged"'),
    ('setup/03-runscaler.sh',
     'ok "no $RB: a fresh host, so this run installs runscaler v$PINNED"'),
    ('setup/03-runscaler.sh',
     'if [ "$MODE" = stage ] || { ! [ -e "$RB" ] && ! [ -L "$RB" ]; }; then   # ONE DOOR (the header): through runner.new'),
    ('setup/03-runscaler.sh',
     'NEWBIN=$RB.new'),
    ('setup/03-runscaler.sh',
     'tar -xzf "$DL" -C "$tmp" runner; sha "$tmp/runner" "$BIN"'),   # the extraction into $tmp (a folder variable)
    ('setup/03-runscaler.sh',
     'ok "installed runscaler v$PINNED as $RB"'),
    ('setup/03-runscaler.sh',
     'ver=$("${NEWBIN:-$RB}" version 2>&1) || die "runner version: $ver"; ok "${ver%%$\'\\n\'*} (${NEWBIN:-$RB})"'),
    ('setup/03-runscaler.sh',
     'sha "$NEWBIN" "$BIN"'),
    ('setup/03-runscaler.sh',
     'ok "renamed $RB.new over $RB: runscaler v$VERSION"'),
    ('setup/03-runscaler.sh',
     'echo; echo "03 DONE (stage): $RB is runscaler v$VERSION and config.toml is this release\'s render; the unit was NOT restarted (pool-image.sh runscaler restarts it)"'),
    ('setup/pool-image.sh',
     'runner_sha() { local s; s=$(sha256sum < "$HOME/bin/runner" 2> /dev/null) && echo "${s%% *}"; }   # ~/bin/runner\'s'),
    ('setup/pool-image.sh',
     'ok "DONE ALREADY: $HOME/bin/runner is runscaler v$RSV, its process runs config.toml, which has the log-file line: no stage, no restart"'),
    ('setup/pool-image.sh',
     'echo; echo "== 03-runscaler.sh stage $RSV $rule ($HOME/bin/runner is $(rs_name "$rs"); the unit $st)"'),
    ('setup/pool-image.sh',
     'bash "$S03" stage "$RSV" "$rule" < /dev/null || die "03 stage failed (its FAIL line above): nothing restarted; $HOME/bin/runner is $(rs_name "$(runner_sha || echo none)"). $(again)"'),
    ('setup/pool-image.sh',
     '[ "$(runner_sha)" = "$WANT" ] || die "03 said DONE, but $HOME/bin/runner is not runscaler v$RSV: read it; nothing restarted"'),
    ('setup/pool-image.sh',
     '[ "$rs" = "$pin" ] || [ "$rs" = "$wb" ] || die "$HOME/bin/runner (sha256 ${rs:0:12}) is neither of the two runscalers this release knows (03-runscaler.sh\'s BIN_SHA and WAYBACK_BIN_SHA): an image switch never changes it, and only pool-image.sh runscaler does; nothing changed"'),
    ('setup/pool-image.sh',
     'case $MODE in up|back) holds="config.toml runs the $MODE image" ;; *) holds="$HOME/bin/runner is runscaler v$RSV" ;; esac'),
    ('setup/pool-image.sh',
     'echo "POOL RUNSCALER DONE: runscaler v$RSV runs ($HOME/bin/runner and the process, sha256 ${WANT:0:12}), on config.toml with the log-file line"'),
    ('setup/03-runscaler.sh',      # THE EXTRA SETS: the runscaler the render is for, from the sha256 03 read above
     'if [ "$MODE" = stage ]; then runs=$BIN; elif [ "$MODE" != preview ] && { [ -e "$RB" ] || [ -L "$RB" ]; }; then runs=${got%% *}; fi'),
    ('setup/03-runscaler.sh',      # THE PREVIEW: it names the binary only to say it does not read it
     'ok "preview: the render is for runscaler v$PINNED, the one this release pins; $RB is not read"'),
    ('bin/budget-check',           # A6: --live reads the installed runscaler's sha256, never writes it
     "--live: RS_USER's config.toml against the installed ~/bin/runner, and the live limits."),
    ('bin/budget-check', 'with open(f\'{HOMES}/{keys["RS_USER"]}/bin/runner\', \'rb\') as f:'),
    ('bin/budget-check', "raise Refuse(f'~/bin/runner cannot be read ({e.strerror})')"),
    ('setup/d81-root',             # --narrow and --go-live render only for the pinned runscaler: its sha256, read
     "return f'{bc.HOMES}/{rs}/bin/runner'"),
    ('setup/d81-root',
     "raise Refuse(f'~/bin/runner ({path}, sha256 {got[:12]}) is not the runscaler this release pins (03-runscaler.sh\\'s '"),
]


def census(root):
    """[(file relative to ROOT, its text stripped)] of each line of ROOT's files (but *.md) that is not a whole-line
    comment and names the binary (names_binary), in file and line order."""
    found = []
    for d, dirs, names in os.walk(root):
        dirs.sort()
        for n in sorted(names):
            if n.endswith('.md'):
                continue
            for i, l in code_lines(os.path.join(d, n)):
                if names_binary(l):
                    found.append((os.path.relpath(os.path.join(d, n), root), l.strip()))
    return found


def unread(found):
    """FOUND less the READS (each listed line once per listing): what is left must be exactly the WRITES."""
    left, reads = [], list(READS)
    for x in found:
        if x in reads:
            reads.remove(x)
        else:
            left.append(x)
    return left


# The shapes a command-pattern census missed (Opus r1 census_probe.txt: the eight; Codex r1 F2: a redirection into the
# home's path, `>` and `>>`), and two in other files: each planted in a COPY of the tree, never run
PLANTED = (('setup/pool-image.sh', 'if [ -s x ]; then mv -f "$tmp/runner" "$RB"; fi'),
           ('setup/pool-image.sh', '  else cp "$tmp/runner" "$HOME/bin/runner"'),
           ('setup/pool-image.sh', 'for f in a; do install -m 755 "$f" "$RB"; done'),
           ('setup/03-runscaler.sh', '  mv -f "$tmp/runner" "${RB}"'),
           ('setup/03-runscaler.sh', '  install -m 755 "$tmp/runner" "$RB.new"'),
           ('setup/03-runscaler.sh', '  cp "$tmp/runner" "$HOME/bin/runner.new"'),
           ('setup/03-runscaler.sh', '  /bin/mv -f "$tmp/runner" "$RB"'),
           ('setup/03-runscaler.sh', '  command mv -f "$tmp/runner" "$RB"'),
           ('setup/pool-image.sh', 'printf x > "$HOME/bin/runner"'),
           ('setup/pool-image.sh', 'cat "$tmp/runner" >> "$HOME/bin/runner"'),
           ('config/runscaler.service', 'ExecStartPre=/bin/cp %h/build/dl/runner %h/bin/runner'),
           ('bin/runner-start', 'cp "$RUNNER.x" "$RUNNER"'),
           # review r2 (Opus F3, Codex F1): a path split by quotes, a doubled slash or ./ (from a source of another
           # name: the destination alone names the binary), a folder variable, python's join, and the folder as the
           # destination of an install, cp or mv of a `runner`
           ('setup/pool-image.sh', 'cp "$tmp/x" "$HOME/bin"/runner'),
           ('setup/03-runscaler.sh', '  d=$HOME/bin\n  mv -f "$tmp/runner" "$d/runner"'),
           ('setup/03-runscaler.sh', '  mv -f "$tmp/runner" "${d}/runner"'),
           ('setup/pool-image.sh', 'd=$HOME/bin'),
           ('setup/03-runscaler.sh', "  cp \"$tmp/x\" ~/bin/'runner'"),
           ('setup/pool-image.sh', 'cp "$tmp/x" "$HOME/bin//runner"'),
           ('setup/pool-image.sh', 'cp "$tmp/x" "$HOME/bin/./runner"'),
           ('bin/runner-start', "    open(os.path.join(home, 'bin', 'runner'), 'wb').write(b)"),
           ('bin/runner-start', "    d = os.path.join(home, 'bin')\n    open(os.path.join(d, 'runner'), 'wb').write(b)"),
           ('setup/03-runscaler.sh', '  install -m 755 "$tmp/runner" "$HOME/bin/"'),
           ('setup/03-runscaler.sh', '  cp "$tmp/runner" ~/bin/'),
           ('setup/pool-image.sh', '  mv "$tmp/runner" "$HOME/bin"'),
           ('setup/03-runscaler.sh', '  cd "$tmp" && install -m 755 runner "$HOME/bin/"'),
           # review r1 of H2c (opus F2, opus2 F3): the bin folder as the working folder (cd, pushd, python's os.chdir
           # into it: that line is left over, the write after it names only `runner`, so the third item names the lines
           # that must be left over), pathlib's joins, and `bin/.` as the folder
           ('setup/pool-image.sh', '  cd "$HOME/bin" || exit 1\n  mv -f "$tmp/x" runner', ('  cd "$HOME/bin" || exit 1',)),
           ('setup/03-runscaler.sh', '  pushd ~/bin > /dev/null\n  install -m 755 "$tmp/x" runner',
            ('  pushd ~/bin > /dev/null',)),
           ('bin/runner-start', "    os.chdir(os.path.join(home, 'bin')); open('runner', 'wb').write(b)"),
           ('bin/runner-start', "    os.chdir(pathlib.Path.home() / 'bin')\n    open('runner', 'wb').write(b)",
            ("    os.chdir(pathlib.Path.home() / 'bin')",)),
           ('bin/runner-start', "    (pathlib.Path.home() / 'bin' / 'runner').write_bytes(b)"),
           ('bin/runner-start', "    d = pathlib.Path.home() / 'bin'\n    (d / 'runner').write_bytes(b)"),
           ('setup/03-runscaler.sh', '  cd "$tmp" && install -m 755 runner "$HOME/bin/."'))
# THE CONTROL of PLANTED (Codex r2 F1): copies of OTHER files into the bin folder, as a file or as the folder, stay
# apart: planted in a COPY, the census is the tree's (the three WRITES, every listed READ). Review r1 of H2c: so do a
# working folder that is not the bin folder, pathlib's join to another file in it, and `bin/.` for another file
APART = (('setup/03-runscaler.sh', '  install -m 755 "$tmp/pool-ready" "$HOME/bin/"'),
         ('setup/pool-image.sh', 'cp "$B/bin/runner-start" ~/bin/'),
         ('setup/pool-image.sh', '  mv "$tmp/validate-class" "$HOME/bin"'),
         ('setup/pool-image.sh', '  cd "$HOME/build" || exit 1'),
         ('bin/runner-start', "    (pathlib.Path.home() / 'bin' / 'pool-ready').write_bytes(b)"),
         ('setup/03-runscaler.sh', '  install -m 755 "$tmp/pool-ready" "$HOME/bin/."'),
         ('setup/03-runscaler.sh', '  install -m 755 "$tmp/runner-start" "$HOME/bin/runner-start"'),
         ('bin/runner-start', "    open(os.path.join(home, 'bin', 'pool-ready'), 'wb').write(b)"),
         ('setup/pool-image.sh', 'tail -n 3 "$R/runner.log"'))


def planted(test, rel, line):
    """A COPY of linux-docker/ (in a folder TEST's cleanup removes) with LINE appended to its file REL: its root."""
    tmp = tempfile.mkdtemp(prefix='census-')
    test.addCleanup(shutil.rmtree, tmp, True)
    root = os.path.join(tmp, 'linux-docker')
    shutil.copytree(os.path.join(REPO, 'linux-docker'), root)
    with open(os.path.join(root, rel), 'a') as f:
        f.write(line + '\n')
    return root


class Census(unittest.TestCase):
    def test_only_03_s_two_renames_write_bin_runner(self):
        """R-8, THE CENSUS (the comment above): the tree's lines that name the binary are 03's three WRITES and the
        listed READS, nothing else: the install of a checked `runner` into ~/bin/runner.new (one function, for a fresh
        host and for the stage) and the two renames of runner.new over ~/bin/runner (a fresh host's at once, the
        stage's after config.toml). The control of the cell below. The fix log has the census's own listing."""
        found = census(os.path.join(REPO, 'linux-docker'))
        self.assertEqual(unread(found), WRITES)
        self.assertEqual(len(found), len(WRITES) + len(READS), 'every listed read is in the tree')

    def test_a_line_of_any_other_shape_that_names_the_binary_is_red(self):
        """Each of PLANTED, put in a COPY of linux-docker/ (appended to that file; never run), turns the census red:
        each of its lines is left over, beside the three WRITES. 49a2004's census matched a command name or a
        redirection right after the names, and missed each of the first eight (Opus r1 census_probe.txt) and both
        redirections into "$HOME/bin/runner" (Codex r1 F2); 8407d35's (bin/runner, runner.new, RB, NEWBIN, RUNNER)
        missed each of review r2's thirteen (Opus r2 F3: a split path, a folder variable, python's join; Codex r2 F1:
        the folder as the destination), and 8b917c7's missed review r1 of H2c's seven (opus F2, opus2 F3: the bin
        folder as the working folder by cd, pushd or os.chdir, pathlib's joins, `bin/.`). An entry with a third item
        names the lines of it that must be left over (the working folder's line; the write after it names `runner`
        only)."""
        for rel, line, *must in PLANTED:
            with self.subTest(file=rel, line=line):
                left = unread(census(planted(self, rel, line)))
                for l in (must[0] if must else line.split('\n')):   # each line of it (a folder variable and its use)
                    self.assertIn((rel, l.strip()), left)
                self.assertNotEqual(left, WRITES)

    def test_control_copies_of_other_files_into_the_bin_folder_stay_apart(self):
        """Codex r2 F1's control: each of APART (an install, cp or mv of another file into the bin folder, by the folder
        or by its file name, python's join to another file, a read of runner.log), planted in a COPY as PLANTED's are,
        leaves the census as the tree's: the three WRITES, and every listed READ found."""
        for rel, line in APART:
            with self.subTest(file=rel, line=line):
                found = census(planted(self, rel, line))
                self.assertEqual(unread(found), WRITES)
                self.assertEqual(len(found), len(WRITES) + len(READS))

    def test_the_h2_7_texts_say_what_03_s_header_says(self):
        """H2a review r1, Opus F1: 03 real --image-only refuses a drifted render after its validate and before it
        installs config.real.toml or config.toml, by which time it HAS installed this release's runner-start,
        pool-ready, validate-class and the unit (NoExposure measures it). No H2-7 text says "before it installs anything";
        README sends a pool.env mismatch to up's own check (holds_pool, before 03 runs)."""
        def between(path, a, b):
            with open(path) as f:
                text = f.read()
            self.assertEqual(text.count(a), 1, (path, a))
            return text.split(a, 1)[1].split(b, 1)[0]
        texts = (between(PIMG, '\n# up:   refuses', '\n# back: '),
                 between(S03, '\n# NO EXPOSURE BEFORE THE COMPARE', "\n# RUNSCALER'S LOG"),
                 between(S03, '\nif [ -n "$ONLY" ]; then', '\n'),
                 readme().split('\n## The log-file line\n', 1)[1].split('\n## ', 1)[0],
                 between(os.path.abspath(__file__), '\nclass NoExposure(', '\n    def test_control_a_bare_03'))
        for text in texts:   # the H2-7 texts (the stage's own compare does come before anything is installed)
            self.assertNotIn('before it installs ' + 'anything', text)
            self.assertNotIn('before anything ' + 'is installed', text)
        with open(PIMG) as f:   # the header's lines joined
            self.assertIn('before it installs config.real.toml or config.toml (this release\'s runner-start, '
                          'pool-ready, validate-class and the unit are installed by then', re.sub(r'\n#\s+', ' ', f.read()))
        sec = readme().split('\n## The log-file line\n', 1)[1].split('\n## ', 1)[0]
        for w in ('`up` itself stops before it runs 03', 'before it installs config.real.toml or config.toml',
                  'this release\'s `runner-start`'):
            self.assertIn(w, sec)

    def test_no_text_says_render_needs_the_pinned_runscaler(self):
        """H2a review r1, Opus F2: render takes the pinned or the way-back runscaler, so no text says that runscaler,
        or its binary, is (or goes by) the pinned BIN_SHA alone (the pattern below); the control: 03's ONE DOOR
        paragraph names both BIN_SHA and WAYBACK_BIN_SHA."""
        pat = re.compile(r"runscaler('s binary)? (is|by) BIN_SHA")
        for d in (os.path.join(REPO, 'linux-docker'), os.path.join(REPO, 'tests', 'hetzner')):
            for dd, _, names in os.walk(d):
                for n in names:
                    if n.endswith(('.py', '.sh', '.md')) or '.' not in n:
                        with open(os.path.join(dd, n), errors='replace') as f:
                            hits = [l for l in f if pat.search(l) and 'pat = re.compile' not in l]
                        self.assertEqual(hits, [], n)
        with open(S03) as f:
            head = f.read().split('\n# ONE DOOR ', 1)[1].split('\n# NO EXPOSURE', 1)[0]
        self.assertIn('BIN_SHA', head.replace('WAYBACK_BIN_SHA', ''))
        self.assertIn('WAYBACK_BIN_SHA', head)


@needs_container
class Door(unittest.TestCase):
    def test_a_fresh_host_s_03_real_installs_the_pinned_runscaler_by_a_rename(self):
        """R-8: no ~/bin/runner: 03 real installs the pinned one (the tarball by TGZ_SHA, its runner by BIN_SHA) into
        ~/bin/runner.new and renames it over ~/bin/runner (the mv substitute logs the rename), 0755, no runner.new left.
        b2eb739 wrote it in place (`install` onto the name: a cut leaves a partial binary)."""
        p = Pool(self)
        p.image_ref(V2)
        p.hooks()
        r = p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        rb = os.path.join(p.HOME, 'bin', 'runner')
        self.assertEqual(sha256_file(rb), assignment(os.path.join(p.build, 'setup', '03-runscaler.sh'), 'BIN_SHA')[0])
        self.assertEqual(os.stat(rb).st_mode & 0o777, 0o755)
        self.assertFalse(os.path.lexists(rb + '.new'))
        self.assertIn('mv runner', p.events())

    def test_a_fresh_host_s_03_real_that_ends_before_the_rename_leaves_neither_name(self):
        """H2a review r1, Opus F4: a fresh host's 03 real that ends after the install into ~/bin/runner.new and before
        its rename (runner.new's bytes change before its second sha check: a hook) exits 1 and leaves no ~/bin/runner
        and no ~/bin/runner.new (the trap removes the runner.new this run made). The control: the cell above (the
        rename logged, nothing left). The trap mutant leaves runner.new."""
        p = Pool(self)
        p.image_ref(V2)
        p.hooks(('install-done:runner.new', 'taint-runner-new'))
        r = p.s03('real')
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
        self.assertIn('tainted runner.new', p.events())
        self.assertIn('FAIL sha256 %s' % os.path.join(p.HOME, 'bin', 'runner.new'), r.stdout)
        for n in ('runner', 'runner.new'):
            self.assertFalse(os.path.lexists(os.path.join(p.HOME, 'bin', n)), n)

    def test_a_host_with_a_runscaler_keeps_it(self):
        """M-1: a re-run of `03 real` on a host whose ~/bin/runner is the pinned runscaler, or the way-back one, leaves
        it as it is (bytes, mtime, inode) and validates with it. b2eb739 installed its pin over it each time."""
        for which in ('pinned', 'way back'):
            with self.subTest(which):
                p = Pool(self)
                p.production(V2)
                if which == 'way back':
                    way_back(self, p)
                before = binary(p)
                r = p.s03('real')
                self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
                self.assertIn('03 DONE (real)', r.stdout)
                self.assertEqual(binary(p), before)

    def test_up_keeps_the_installed_runscaler(self):
        """M-1: a person's `up` to another image (its `03 real DIGEST --image-only`) leaves ~/bin/runner as it is, the
        pinned runscaler or the way-back one: an image switch never changes it. The mutant (03 real installs the
        pinned one whatever is there) replaces the way-back one."""
        for which in ('pinned', 'way back'):
            with self.subTest(which):
                g = Before(self)
                if which == 'way back':
                    g.way_back()
                before = binary(g.p)
                r = g.p.pool('up', UPV)
                self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
                self.assertIn('POOL IMAGE DONE (up): %s' % ref(UPNEW), r.stdout)
                self.assertEqual(binary(g.p), before)

    def test_render_stages_with_the_way_back_runscaler(self):
        """M-1: the updater's D3 (`03 render`) on a host that runs the way-back runscaler stages and validates (an image
        switch runs on v0.12.0 after a way back). b2eb739 refused every runscaler but its BIN_SHA."""
        p = Pool(self)
        p.production(V2)
        way_back(self, p)
        staged = p.rpath('config.staged.toml')
        r = p.s03('render', X, staged)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertIn('VALIDATE PASS', r.stdout)
        self.assertEqual(p.images('config.staged.toml'), [ref(X)] * 2)

    def test_an_unknown_runscaler_refuses_before_any_change(self):
        """M-1: ~/bin/runner neither the pinned nor the way-back runscaler: a bare `03 real`, `03 render` and a person's
        `up` refuse (exit 1), naming `pool-image.sh runscaler`, and change no file of the home (no config, no keep, no
        STAGED, no installed file; render: no validate). The controls: the two cells above."""
        for how in ('03 real', '03 render', "a person's up"):
            with self.subTest(how):
                g = Before(self)
                p = g.p
                unknown(p)
                p.write(p.path('logs', 'runner.log'), '')
                before = files(p)
                if how == '03 real':
                    r = p.s03('real')
                elif how == '03 render':
                    r = p.s03('render', X, p.rpath('config.staged.toml'))
                else:
                    r = p.pool('up', UPV)
                self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
                self.assertIn('pool-image.sh runscaler', r.stdout)
                self.assertIn(os.path.join(p.HOME, 'bin', 'runner'), r.stdout)
                self.assertEqual(files(p), before)
                self.assertEqual([c for c in p.calls('runner') if c['argv'][:1] == ['validate']], [])
                self.assertEqual(g.restarts(), [])


@needs_container
class NoExposure(unittest.TestCase):
    def test_a_drifted_host_value_refuses_inside_03_and_config_toml_never_moves(self):
        """H2-7: the host config's MAIN_LABEL is not the one the pool runs. A person's `up` runs `03 real DIGEST
        --image-only`, which refuses after its validate (the render differs from config.toml in more than the image)
        and before it installs config.real.toml or config.toml (it has installed this release's runner-start by then:
        its mtime moved, its bytes the pinned ones): no rename onto config.toml or config.real.toml at any point (the mv
        substitute's log), each one's sha256, mtime and inode as they were, nothing restarted. b2eb739 installed the
        render and then put the rollback back (a new inode, and the drifted values on disk in between)."""
        g = Before(self)
        p = g.p
        g.label('linux-ci-x')
        p.hooks()

        def st(name):
            f = p.rpath(name)
            s = os.stat(f)
            return sha256_file(f), s.st_mtime_ns, s.st_ino
        before = {n: st(n) for n in ('config.toml', 'config.real.toml')}
        rs = os.path.join(p.HOME, 'bin', 'runner-start')
        rs0 = os.stat(rs).st_mtime_ns
        r = p.pool('up', UPV)
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
        self.assertIn('VALIDATE PASS', r.stdout)
        self.assertIn('FAIL the render differs from config.toml in more than the runner-image lines', r.stdout)
        self.assertIn('03 real failed: config.toml was not changed', r.stdout)
        self.assertEqual({n: st(n) for n in before}, before)
        moved = [e for e in p.events() if e in ('mv config.toml', 'mv config.real.toml')]
        self.assertEqual(moved, [])
        self.assertIn('mv config.toml.pre-image', p.events(), 'the cell saw the renames (its control)')
        self.assertEqual(g.restarts(), [])
        # what the texts say (H2a review r1, Opus F1): by its refusal 03 has installed this release's runner-start
        self.assertNotEqual(os.stat(rs).st_mtime_ns, rs0)
        self.assertEqual(sha256_file(rs), sha256_file(os.path.join(p.build, 'bin', 'runner-start')))

    def test_control_a_bare_03_real_installs_what_it_renders(self):
        """H2-7's other side: a bare `03 real` (Install step 9, a change of pool.env's numbers or of the host config)
        keeps its rule and installs the render with the new value."""
        g = Before(self)
        g.label('linux-ci-x')
        r = g.p.s03('real')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertIn('labels = ["self-hosted", "linux-ci-x"]\n', g.p.config())


@needs_container
class Belt(unittest.TestCase):
    def back_refuses(self, g):
        """`back` refuses before any put, naming what is wrong, and changes no file; nothing restarts; and the belt's
        premise, by the INSTALLED guard: that pair (~/bin/runner, the kept config) is refused."""
        before = files(g.p)
        r = g.p.pool('back')
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
        self.assertIn('the rollback %s has no log-file key: runner-start runs no such config under any runscaler'
                      % g.p.rpath('config.toml.pre-image'), r.stdout)
        self.assertEqual(files(g.p), before)
        self.assertEqual(g.restarts(), [])
        rg, ran = guard(g.p, g.p.rpath('config.toml.pre-image'))
        self.assertIn('runner-start: REFUSE the config has no log-file key', rg.stderr)
        self.assertEqual(ran, [])

    def test_back_refuses_a_rollback_with_no_log_file_key(self):
        """R-4's belt (H3 R-5; was test_back_refuses_a_rollback_with_no_log_file_key_off_the_way_back_runscaler): after
        an up from a config with no log-file line (config.toml.pre-image has none), on the pinned runscaler: `back`
        refuses. b2eb739 put it back and restarted into a pair runner-start refuses."""
        g = Before(self)
        g.after_up('config.toml.pre-image')
        self.back_refuses(g)

    def test_on_the_way_back_runscaler_it_refuses_too(self):
        """H3 R-5 (A1's twin of D2; was test_control_on_the_way_back_runscaler_it_rolls_back, whose v0.9.5 ran a config
        with no line): the same back on the way-back runscaler refuses too, as runner-start refuses that pair now. Red on
        79cd257, which put the kept config back there."""
        g = Before(self)
        g.after_up('config.toml.pre-image')
        g.way_back()
        self.back_refuses(g)

    def test_control_a_rollback_with_the_key_rolls_back_on_any_runscaler(self):
        """The belt's other control: a kept config WITH the log-file key (03's render of the old image) goes back on
        the pinned runscaler."""
        g = Before(self)
        g.after_up('config.toml.pre-image')
        g.put(g.p.rpath('config.toml.pre-image'), g.h1)
        r = g.p.pool('back')
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertEqual(g.p.config(), g.h1)
        self.assertEqual(g.p.unit_now()['restarts'], 1)
        starts(self, g.p)


@needs_container
class Selector(unittest.TestCase):
    """R-2: ~/bin/runner is the pinned substitute, ~/bin/runner.new the way-back one. runscaler's log names the file
    that ran (support.POOL_RUNNER's exe). A config with no log-file key is refused whichever file the selector names
    (H3 D2: runner-start hashes no runner any more), and runs nothing."""

    def rig(self):
        p = Pool(self)
        p.production(V2)
        s = way_back(self, p, install=False)
        with open(os.path.join(p.HOME, 'bin', 'runner'), 'rb') as f:
            wb = f.read() + b'# the way-back runscaler of the cell: the same program, other bytes\n'
        new = os.path.join(p.HOME, 'bin', 'runner.new')
        with open(new, 'wb') as f:
            f.write(wb)
        os.chmod(new, 0o755)
        self.assertEqual(sha256_file(new), s)
        bare = p.write(p.rpath('bare.toml'), without_log_file(p.config()), 0o600)
        return p, bare

    def start(self, p, cfg, *args, env=None):
        p.write(p.path('logs', 'runner.log'), '')
        r = p.run([os.path.join(p.HOME, 'bin', 'runner-start')] + list(args),
                  env=dict(p.env(), RUNNER_START_CONFIG=cfg, **(env or {})))
        return r, [c['exe'] for c in p.calls('runner')]

    def test_validate_staged_validates_with_runner_new(self):
        """`validate --staged` execs ~/bin/runner.new; `validate` alone execs ~/bin/runner; each refuses the config
        with no key and execs nothing. b2eb739's and 3c0e0aa's runner-start ignore the selector (Opus r3 F2, measured).
        (Was test_validate_staged_validates_with_runner_new_and_hashes_it: the hash was the v0.9.5 case, gone in H3 D2.)"""
        p, bare = self.rig()
        cfg = p.rpath('config.toml')
        for args, exe in ((('validate', '--staged'), 'runner.new'), (('validate',), 'runner')):
            with self.subTest(args=args):
                r, ran = self.start(p, cfg, *args)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(ran, [os.path.join(p.HOME, 'bin', exe)])
                r, ran = self.start(p, bare, *args)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('runner-start: REFUSE the config has no log-file key', r.stderr)
                self.assertEqual(ran, [])

    def test_validate_takes_no_other_argument(self):
        """The selector names the staged file and no other path: any other argument of validate is a usage refusal
        that runs nothing."""
        p, bare = self.rig()
        for args in (('validate', p.rpath('x')), ('validate', '--staged', 'x'), ('validate', '--runner')):
            with self.subTest(args=args):
                r, ran = self.start(p, p.rpath('config.toml'), *args)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('runner-start: REFUSE usage', r.stderr)
                self.assertEqual(ran, [])

    def test_run_with_any_argument_execs_bin_runner(self):
        """`run` with the selector (or any argument, or an env var naming another runner) execs ~/bin/runner: the
        config with the line runs on ~/bin/runner, the config with no key is refused. (Was
        test_run_with_any_argument_execs_bin_runner_and_hashes_it: the hash was the v0.9.5 case, gone in H3 D2.)"""
        p, bare = self.rig()
        cfg = p.rpath('config.toml')
        for args, env in ((('run', '--staged'), None), (('run', 'x', 'y'), None),
                          (('run',), {'RUNNER': os.path.join(p.HOME, 'bin', 'runner.new'),
                                      'RUNNER_START_RUNNER': os.path.join(p.HOME, 'bin', 'runner.new')})):
            with self.subTest(args=args, env=bool(env)):
                r, ran = self.start(p, cfg, *args, env=env)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(ran, [os.path.join(p.HOME, 'bin', 'runner')])
                r, ran = self.start(p, bare, *args, env=env)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('runner-start: REFUSE the config has no log-file key', r.stderr)
                self.assertEqual(ran, [])


if __name__ == '__main__':
    unittest.main()
