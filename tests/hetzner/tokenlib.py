"""The rig of the runner-token cells (tests/hetzner/test_token_*.py): linux-docker/bin/runner-token, run as RS_USER on
a host that support.Pool set up with its production run (03-runscaler.sh real: runner-start, pool-ready, validate-class
and config.toml installed, runscaler's unit enabled and started after that install), Install step 10's
~/bin/runner-updater link, and a live token file of OLD's bytes. No module of its own: it is not a test_*.py file.

THE TAPS (each a substitute in front of the one the pool cells already have, set by tap.json; none is a hook of the
program under test):
- `sleep` returns at once (until Pool.fake_clock puts the fake clock's sleep there): healthz_pair's 3 s pause and every
  RUNNER_TOKEN_* pause cost no time. A `03-runscaler.sh real` of the cell gets the real one (Pool.s03): it waits for a
  later second;
- every systemctl call is the event `systemctl ARGS` (events.log, in order with the `healthz read` events);
- `systemctl --user show runscaler -p Environment` answers systemd.json's `environment` (default `TZ=UTC`, the unit's
  own line);
- `systemctl --user show runscaler -p FreezerState` answers systemd.json's `freezer` (default `running`), logged as
  the pool stub logs a call (and its fds 8 and 9); tap `at_freezer` {N: [ACTION...]} acts once the Nth FreezerState
  read is answered: `freeze`, or hzlib's (`stop`, `disable`, ...); the pool stub gets the caller's fds; a restart or
  try-restart of a frozen unit thaws it first, then runs, as systemd does (systemctl(1), `freeze`: a frozen unit is
  thawed just before a job runs on it); tap `on_restart`: `noop` (the restart is logged and does nothing: the
  process did not restart) or `freeze` (after the restart, the unit reads frozen);
- `curl` counts its /healthz reads; tap `at_read` {N: [ACTION...]} acts once the Nth read is answered: `freeze` (the
  unit reads frozen), `rm:PATH` (PATH removed), or hzlib's actions: `restart` (an independent restart of runscaler:
  its start is the clock now), `disable`, `disable-only`, `stop`, ...;
- ~/bin/pool-ready: tap `ready` false (NOT READY on every call) or `ready_from` N (NOT READY before the Nth call);
  tap `after_ready` [ACTION...] acts once right after the first READY answer: `not-ready` (/healthz lists every set,
  none ready) or hzlib's (`restart`: a new process, its start the clock now);
- ~/bin/runner (runscaler): each `validate --config FILE` copies FILE to logs/validated-N.toml; tap `age_next` sets the
  mtime of the token file's `_next` back 10 s (a start can then fall between its write and the rename); tap
  `want_next` (Host.expect_next; Host.rotate sets it to the token it pastes): the value runner-start loaded under
  <TOKEN_ENV>_NEXT must have that sha256 (compared in memory; logs/next.log gets `match` or `other`, never a value),
  else it answers GitHub's 401 API line, exit 1, and runs no runscaler substitute;
- ~/bin/validate-class: tap `class` {rc, out} answers instead of the real one;
- KILLS (Host.kill): a substitute of a command that SIGKILLs runner-token's whole process group (each cell starts it in
  a session of its own: the session id), and its own group when another (a validate under timeout), before or after
  the Nth call of that command whose arguments hold a given text.
"""
import fcntl
import hashlib
import json
import os
import shutil
import signal
import stat
import subprocess
import threading
import time

from tests.hetzner.support import Pool, digest

LETTERS = 'abcdefghijklmnopqrstuvwxyzABCD'
OLD = 'decoytoken_' + LETTERS                       # the live token before a rotate: no real token's shape
NEW = 'decoytoken_' + LETTERS[::-1]                 # the token a rotate puts in
TOKEN = os.path.join(Pool.HOME, 'build', 'bin', 'runner-token')
KNOBS = {'RUNNER_TOKEN_QUIET_PAUSE': '0', 'RUNNER_TOKEN_READY_PAUSE': '0', 'RUNNER_TOKEN_RETRY_PAUSE': '0'}
WAY_BACK = 'ONLY while the old token still exists on GitHub'
DELETE = 'you may delete the old token on GitHub'
HAND = 'at a QUIET time: `systemctl --user restart runscaler`'

SLEEP_NOW = '#!/bin/sh\nexit 0\n'

SYSTEMCTL_TAP = r'''#!/usr/bin/python3 -I
# systemctl, the token cells' tap in front of the pool stub (tests/hetzner/tokenlib.py)
import json, os, sys
SB = @SB@
sys.path.insert(0, SB + '/stubs')
import hzlib
a = sys.argv[1:]
tap = hzlib.load('tap.json', {})
def fd_open(n):
    try:
        os.fstat(n)
        return True
    except OSError:
        return False


hzlib.event('systemctl ' + ' '.join(a))   # the order of the reads, with the /healthz reads (events.log)


def log():
    with open(SB + '/logs/systemctl.log', 'a') as f:
        f.write(' '.join(a) + '\n')
    with open(SB + '/logs/systemctl-fds.log', 'a') as f:
        f.write(json.dumps({'argv': a, 'fd8': fd_open(8), 'fd9': fd_open(9)}) + '\n')


if a[:3] == ['--user', 'show', 'runscaler'] and 'FreezerState' in a:
    log()
    v = hzlib.load('systemd.json').get('freezer', 'running')
    print(v if '--value' in a else 'FreezerState=' + v)
    sys.stdout.flush()
    tap['freezer_reads'] = tap.get('freezer_reads', 0) + 1
    hzlib.save('tap.json', tap)
    for act in tap.get('at_freezer', {}).get(str(tap['freezer_reads']), []):
        hzlib.event('tap freezer %d: %s' % (tap['freezer_reads'], act))
        if act == 'freeze':
            st = hzlib.load('systemd.json')
            st['freezer'] = 'frozen'
            hzlib.save('systemd.json', st)
        else:
            hzlib.act(act)
    sys.exit(0)
if a[:3] == ['--user', 'show', 'runscaler'] and 'Environment' in a:
    log()
    v = hzlib.load('systemd.json').get('environment', 'TZ=UTC')   # config/runscaler.service's Environment= line
    print(v if '--value' in a else 'Environment=' + v)
    sys.exit(0)
RESTART = a[:1] == ['--user'] and a[1:] in (['restart', 'runscaler'], ['try-restart', 'runscaler'])
if RESTART and hzlib.load('systemd.json').get('freezer', 'running') == 'frozen':
    # systemd thaws a frozen unit before it runs a job on it (systemctl(1), `freeze`), then the job runs
    st = hzlib.load('systemd.json')
    st['freezer'] = 'running'
    hzlib.save('systemd.json', st)
    hzlib.event('thaw runscaler (before its %s job)' % a[1])
if RESTART and tap.get('on_restart') == 'noop':
    log()
    hzlib.event('restart noop')
    sys.exit(0)
r = __import__('subprocess').run([SB + '/stubs/systemctl.pool'] + a, close_fds=False)   # its fds: the pool stub logs them
if r.returncode == 0 and RESTART and tap.get('on_restart') == 'freeze':
    st = hzlib.load('systemd.json')
    st['freezer'] = 'frozen'
    hzlib.save('systemd.json', st)
sys.exit(r.returncode)
'''

CURL_TAP = r'''#!/usr/bin/python3 -I
# curl, the token cells' tap in front of the pool stub: counts the /healthz reads (tests/hetzner/tokenlib.py)
import json, os, subprocess, sys
SB = @SB@
sys.path.insert(0, SB + '/stubs')
import hzlib
a = sys.argv[1:]
if not any(x.endswith('/healthz') for x in a):
    os.execv(SB + '/stubs/curl.pool', [SB + '/stubs/curl.pool'] + a)
r = subprocess.run([SB + '/stubs/curl.pool'] + a, close_fds=False)
tap = hzlib.load('tap.json', {})
tap['hz_reads'] = tap.get('hz_reads', 0) + 1
hzlib.save('tap.json', tap)
for act in tap.get('at_read', {}).get(str(tap['hz_reads']), []):
    hzlib.event('tap read %d: %s' % (tap['hz_reads'], act))
    if act == 'freeze':
        st = hzlib.load('systemd.json')
        st['freezer'] = 'frozen'
        hzlib.save('systemd.json', st)
    elif act.startswith('rm:'):           # a file removed (the live token file, by a person)
        os.remove(act[3:])
    else:
        hzlib.act(act)
sys.exit(r.returncode)
'''

READY_TAP = r'''#!/usr/bin/python3 -I
# ~/bin/pool-ready, the token cells' tap (tests/hetzner/tokenlib.py)
import json, os, subprocess, sys
SB = @SB@
sys.path.insert(0, SB + '/stubs')
import hzlib
tap = hzlib.load('tap.json', {})
tap['ready_calls'] = tap.get('ready_calls', 0) + 1
hzlib.save('tap.json', tap)
if tap.get('ready') is False or tap['ready_calls'] < tap.get('ready_from', 0):
    print('NOT READY')
    sys.exit(1)
r = subprocess.run(['/bin/bash', os.path.join(os.environ['HOME'], 'bin', '@NAME@.real')] + sys.argv[1:])
tap = hzlib.load('tap.json', {})
if r.returncode == 0 and tap.get('after_ready'):   # once, right after the first READY answer
    acts = tap.pop('after_ready')
    hzlib.save('tap.json', tap)
    for act in acts:
        hzlib.event('tap after ready: ' + act)
        if act == 'not-ready':             # /healthz lists every set from now on, none of them ready
            c = hzlib.load('curl.json')
            for s in c['healthz']['scale_sets']:
                s['ready'] = False
            hzlib.save('curl.json', c)
        else:
            hzlib.act(act)
sys.exit(r.returncode)
'''

RUNNER_TAP = r'''#!/usr/bin/python3 -I
# ~/bin/runner (runscaler), the token cells' tap in front of the pool's substitute (tests/hetzner/tokenlib.py)
import hashlib, json, os, shutil, sys, time
SB = @SB@
sys.path.insert(0, SB + '/stubs')
import hzlib
a = sys.argv[1:]
me = os.path.realpath(sys.argv[0])
if a[:1] == ['validate'] and '--config' in a:
    c = a[a.index('--config') + 1]
    if not c.endswith('.toml'):            # as runscaler: its type is the extension (support.POOL_RUNNER says the same)
        print('failed to read config file: Unsupported Config Type "%s"' % os.path.splitext(c)[1][1:])
        sys.exit(1)
    n = len([x for x in os.listdir(SB + '/logs') if x.startswith('validated-')]) + 1
    shutil.copyfile(c, SB + '/logs/validated-%d.toml' % n)
    tap = hzlib.load('tap.json', {})
    if tap.get('age_next'):                # the absolute path of the token file's _next
        t = time.time() - 10
        os.utime(tap['age_next'], (t, t))
        hzlib.event('aged %s to %d' % (os.path.basename(tap['age_next']), int(t)))
    if tap.get('want_next'):               # the sha256 of the token runner-start must have loaded under *_NEXT
        vals = [v for k, v in os.environ.items() if k.startswith('RUNNER_TOKEN_') and k.endswith('_NEXT')]
        ok = len(vals) == 1 and hashlib.sha256(vals[0].encode()).hexdigest() == tap['want_next']
        with open(SB + '/logs/next.log', 'a') as f:   # the verdict only, never a value
            f.write(('match' if ok else 'other') + '\n')
        if not ok:                         # GitHub refuses a token it does not know: the API line, exit 1
            sys.stdout.write('  \u2717 scaleset[0] "linux-ci-main" GitHub API: failed to create new actions service '
                             'request: 401 Unauthorized\nError: validation failed\n')
            sys.exit(1)
os.execv(me + '.pool', [me + '.pool'] + a)
'''

CLASS_TAP = r'''#!/usr/bin/python3 -I
# ~/bin/validate-class, the token cells' tap (tests/hetzner/tokenlib.py): tap `class` {rc, out} answers instead
import json, os, sys
SB = @SB@
sys.path.insert(0, SB + '/stubs')
import hzlib
c = hzlib.load('tap.json', {}).get('class')
if c is not None:
    sys.stdout.write(c['out'])
    sys.exit(c['rc'])
os.execv('/bin/bash', ['bash', os.path.join(os.environ['HOME'], 'bin', '@NAME@.real')] + sys.argv[1:])
'''

KILL_STUB = r'''#!/usr/bin/python3 -I
# a command, for a kill cell (tests/hetzner/tokenlib.py, Host.kill): the Nth call whose arguments hold TEXT SIGKILLs
# runner-token's process group before (`before`) or after (`after`) the real command runs
import json, os, signal, subprocess, sys
SB = @SB@
NAME, REAL = @NAME@, @REAL@
a = sys.argv[1:]
k = json.load(open(SB + '/kill.json'))
hit = False
if k['name'] == NAME and k['text'] in ' '.join(a):
    k['seen'] = k.get('seen', 0) + 1
    hit = k['seen'] == k['n']
    with open(SB + '/kill.json', 'w') as f:
        json.dump(k, f)
def kill():
    with open(SB + '/logs/events.log', 'a') as f:
        f.write('kill %s %s %d\n' % (k['when'], NAME, k['n']))
    # runner-token's group (the cell starts it in a session of its own: the session id is its pid and its group),
    # then this command's own group when another (a validate runs under timeout, in timeout's own group)
    for g in dict.fromkeys((os.getsid(0), os.getpgid(0))):
        os.killpg(g, signal.SIGKILL)
if hit and k['when'] == 'before':
    kill()
r = subprocess.run([REAL] + a)
if hit and k['when'] == 'after':
    kill()
sys.exit(r.returncode)
'''


class Host(Pool):
    """A Pool after its production run, set for runner-token: the taps (above), ~/bin/runner-updater linked to the
    release tree (Install step 10), and the live token file (OLD, 0600). conf: host.conf keys to set before the
    production run (TOKEN_ENV, TOKEN_FILE: the config then names that env)."""

    def __init__(self, test, conf=None):
        super().__init__(test)
        if conf:
            p = self.path('host.conf')
            text = self.read(p)
            for k, v in conf.items():
                lines = [l for l in text.split('\n') if l.startswith(k + '=')]
                if len(lines) != 1:
                    raise AssertionError('host.conf: no single %s line' % k)
                text = text.replace(lines[0] + '\n', '%s=%s\n' % (k, v))
            self.write(p, text, 0o644)
            if 'TOKEN_FILE' in conf:
                self.write(os.path.join(self.R, conf['TOKEN_FILE']), 'a-test-token-not-a-secret\n', 0o600)
        self.production(digest(1))
        self.live = os.path.join(self.R, self.conf('TOKEN_FILE'))
        self.next = self.live + '_next'
        self.old = self.live + '.old'
        self.write(self.live, OLD, 0o600)
        b = os.path.join(self.HOME, 'bin')
        os.symlink(os.path.join(self.build, 'bin', 'runner-updater'), os.path.join(b, 'runner-updater'))
        sb = repr(self.root)
        self.write(self.path('stubs', 'sleep'), SLEEP_NOW, 0o755)
        for n, tap in (('systemctl', SYSTEMCTL_TAP), ('curl', CURL_TAP)):
            os.rename(self.path('stubs', n), self.path('stubs', n + '.pool'))
            self.write(self.path('stubs', n), tap.replace('@SB@', sb), 0o755)
        os.rename(os.path.join(b, 'runner'), os.path.join(b, 'runner.pool'))
        self.write(os.path.join(b, 'runner'), RUNNER_TAP.replace('@SB@', sb), 0o755)
        for n, tap in (('pool-ready', READY_TAP), ('validate-class', CLASS_TAP)):
            os.rename(os.path.join(b, n), os.path.join(b, n + '.real'))
            self.write(os.path.join(b, n), tap.replace('@SB@', sb).replace('@NAME@', n), 0o755)
        self.tap({})
        for n in os.listdir(self.path('logs')):    # the logs from here on are runner-token's (and the cell's)
            if os.path.isfile(self.path('logs', n)):
                os.remove(self.path('logs', n))

    def conf(self, key):
        for l in self.read(self.path('host.conf')).split('\n'):
            if l.startswith(key + '='):
                return l.split('=', 1)[1]
        raise AssertionError('host.conf has no ' + key)

    def tap(self, d=None, **kw):
        """tap.json: D (replaces it), or KW over it as it is now."""
        cur = {} if d is not None else json.loads(self.read(self.path('tap.json')) or '{}')
        cur.update(d or {})
        cur.update(kw)
        self.write(self.path('tap.json'), json.dumps(cur))

    def token(self, *args, stdin=None, x=False, env=None, timeout=300, during=None):
        """runner-token ARGS as RS_USER runs it (its own #! line; `bash -x` with x), in a session of its own (a kill
        cell's SIGKILL ends its group, never the cell), STDIN (bytes or str) on its stdin (else /dev/null); DURING, a
        function, runs in a thread with runner-token's pid while it runs. Returns (CompletedProcess, pid)."""
        self.files()
        e = dict(self.env(), **KNOBS)
        e.update(env or {})
        argv = (['bash', '-x'] if x else []) + [TOKEN] + list(args)
        p = subprocess.Popen(argv, env=e, cwd=self.HOME, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)

        def stop():
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.test.addCleanup(stop)
        if during is not None:
            t = threading.Thread(target=during, args=(p.pid,), daemon=True)
            t.start()
        data = stdin.encode() if isinstance(stdin, str) else stdin
        try:
            out, err = p.communicate(data, timeout=timeout)
        except subprocess.TimeoutExpired:
            stop()
            out, err = p.communicate()
            return subprocess.CompletedProcess(argv, 124, out.decode('utf-8', 'replace'), err.decode('utf-8', 'replace')), p.pid
        return subprocess.CompletedProcess(argv, p.returncode, out.decode('utf-8', 'replace'),
                                           err.decode('utf-8', 'replace')), p.pid

    def expect_next(self, token):
        """The validate substitute answers PASS only when runner-start loaded TOKEN under <TOKEN_ENV>_NEXT."""
        self.tap(want_next=hashlib.sha256(token.encode()).hexdigest())

    def rotate(self, text=NEW + '\n', **kw):
        """rotate with TEXT on stdin; the validate substitute expects TEXT (one trailing newline stripped) under
        <TOKEN_ENV>_NEXT (expect_next)."""
        self.expect_next(text[:-1] if text.endswith('\n') else text)
        return self.token('rotate', stdin=text, **kw)[0]

    def restart(self, **kw):
        return self.token('restart', **kw)[0]

    def bytes(self, path):
        """The bytes of PATH, or None."""
        if not os.path.lexists(path):
            return None
        with open(path, 'rb') as f:
            return f.read()

    def stamp(self, path=None):
        """`stat -c '%i %Z'` of the live file (or PATH): its inode and its ctime second."""
        s = os.stat(path or self.live)
        return (s.st_ino, int(s.st_ctime))

    def rotated(self):
        """The end state of a rotate, made by the cell: `.old` a second name of the live inode (OLD), then NEW renamed
        over the live file (its ctime: the rename)."""
        os.link(self.live, self.old)
        self.write(self.next, NEW, 0o600)
        os.rename(self.next, self.live)

    def restarts(self):
        """The restart calls: `restart` and `try-restart` (which acts only on an active unit)."""
        return [l for l in self.lines('systemctl') if l.split(' ')[1:3] in (['restart', 'runscaler'],
                                                                          ['try-restart', 'runscaler'])]

    def starts(self):
        """The process starts of the run (the pool stub's `process N started` events)."""
        return [e for e in self.events() if e.startswith('process ') and ' started ' in e]

    def hold_lock(self):
        """pool-image.sh's lock, held by this cell (a new open, flock -n): the lock a run of pool-image.sh or of an
        install holds, until the function it returns is called (or the cell ends)."""
        fd = os.open(os.path.join(self.R, 'pool-image.lock'), os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        held = [fd]

        def release():
            if held:
                os.close(held.pop())
        self.test.addCleanup(release)
        return release

    def kill(self, name, when, n=1, text=''):
        """From now on command NAME (a PATH command, or 'validate-class' / 'runner-start' of ~/bin) SIGKILLs
        runner-token's group before or after (WHEN) its Nth call whose arguments hold TEXT."""
        self.write(self.path('kill.json'), json.dumps({'name': name, 'when': when, 'n': n, 'text': text}))
        if name in ('validate-class', 'runner-start'):
            real = os.path.join(self.HOME, 'bin', name + '.killreal')
            if not os.path.exists(real):
                os.rename(os.path.join(self.HOME, 'bin', name), real)
            dest = os.path.join(self.HOME, 'bin', name)
        else:
            real = shutil.which(name, path='/usr/bin:/bin')
            dest = self.path('stubs', name)
        self.write(dest, KILL_STUB.replace('@SB@', repr(self.root)).replace('@NAME@', repr(name))
                   .replace('@REAL@', repr(real)), 0o755)

    def unkill(self):
        """No kill from now on (the stubs stay, and run the real commands)."""
        self.write(self.path('kill.json'), json.dumps({'name': '', 'when': '', 'n': 0, 'text': ''}))

    def compare_fails(self):
        """From now on `python3` (PATH) exits 1 before it runs anything when its last argument is the live token file:
        an interpreter that fails before it compares (Python's exit for an uncaught exception is 1 too)."""
        self.write(self.path('stubs', 'python3'), '#!/bin/bash\nif [ "${@: -1}" = %s ]; then exit 1; fi\n'
                   'exec /usr/bin/python3 "$@"\n' % self.live, 0o755)

    def stat_z(self, value):
        """From now on `stat -c %Z -- LIVE` prints VALUE (every other stat is the real one)."""
        self.write(self.path('stubs', 'stat'), '#!/bin/bash\nif [ "$*" = "-c %%Z -- %s" ]; then echo %d; exit 0; fi\n'
                   'exec /usr/bin/stat "$@"\n' % (self.live, value), 0o755)

    def healthz_sets(self, *sets):
        """/healthz lists SETS (each a dict of the set's fields over a ready, idle set of every count 0)."""
        out = []
        for s in sets:
            d = {'ready': True, 'idle': 0, 'busy': 0, 'provisioning': 0, 'removing': 0, 'metrics': {}}
            d.update(s)
            out.append(d)
        self.curl['healthz'] = {'scale_sets': out}

    def both(self, **over):
        """/healthz lists both sets of host.conf with OVER on each."""
        self.healthz_sets(dict(name='linux-ci-main', **over), dict(name='linux-ci-small', **over))


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)
