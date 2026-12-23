"""RS_USER's pass SWITCHES (S2b-3c-2 B4a; the slice plan's E-1, E-2, E-9, E-11, E-13, E-14's pass side, E-15, THE TWO
LEVELS and THE OUTAGE RULE after every window, with its r2 and r3 FOLDs): DUE's step 12, a due release V with RUN_USER's
build record of digest D, is no longer a "would switch" line but the switch window itself.

- THE SWITCH CALLER (E-1 + r2 FOLD): with the updater ON, no window journal, no window in this pass and no restart by
  this pass's RECOVER, the pass runs `pool-image.sh up --unattended V D` as its child (fd 9), then: a closed journal ->
  THE APPLY STEP (the candidate, `due` removed in the same write: E-15); an open one with no `stopping` or `starting`
  line -> RECOVER at once (the pass's one restart); an open one after the child's own stop or start -> the STOP line,
  no RECOVER in this pass, exit 1 (E-13: one restart per pass); exit 3 (not idle, START STATE) -> THE NO IDLE CLOCK.
  THE OUTAGE RULE is the pass's LAST step after any child (also one that kept no journal).
- THE NO IDLE CLOCK (E-2): `due` {version, since}, the first pass that found the family due for V; OFF days count; a
  newer release starts it again. An `up` that exits 3 with now - since >= 3 days holds STOP NO IDLE of V (detail
  `digest`, hand `runner-updater switch-now hz-docker`), and that pass exits 0; before, "the switch to runner V waits for
  idle (since ...)", exit 0, no journal (E-11). A cut switch's RECOVER wait keeps the journal: exit 1 (E-11).
- THE TWO LEVELS (r3 FOLD), before the facts: a held DISK is cleared when disk_ok passes; a held NO IDLE of V is
  dropped when the family has a candidate or runs V or newer: config.toml on that image AND the runscaler that runs
  started after its install (an install with no restart after it counts nothing: B4a fix 1). DISK is RAISED only when
  DUE finds a release due (E-9), by runner-facts.sh's disk_ok (ONE copy): exactly 10 % free goes on, 10 % less 1 KiB
  holds it.
- A POOL WITH EXTRA SETS (FourSets): a main, a small, an extra and a Docker set. The updater judges the first two, and
  one image runs all four: the switch, its idle check, R1's rollback, a person's `back` and `back` after an accept
  cover every set of config.toml.
- E-14, the pass's side: the copy `up` reads (pass/state.json) holds THIS pass's core state: a copy an older pass, an
  OFF time or a set this host does not have left excuses nothing; a copy the pass cannot write starts no `up`. The
  ages grown by real passes: test_recurring_passes.py (24 h of passes) and test_age_reset.py (the reset).
Every cell runs the real scripts (support.Pool, a throwaway container, the fake clock) and the updater as RS_USER.
(Named for its CI part, test_pa*.py: .github/workflows/release-check.yml.)
"""
import json
import os
import time
import unittest

from tests.hetzner.support import REPO, Pool, digest, healthz, iso, needs_container, ref, tarball
from tests.hetzner.test_back import one, readme, section
from tests.hetzner.test_dind_render import CONF, NUMS, docker_host
from tests.hetzner.test_recover import cut
from tests.hetzner.test_release_due import CUR, DAY, FAM, MAIN, NEW, NOT, OLD, SMALL, STATE, V, Due, stop
from tests.hetzner.test_unattended import value
from tests.hetzner.test_updater import completed, failed, scaling

WINDOW = os.path.join(Pool.STATE, 'window')
WINDOWS = os.path.join(Pool.STATE, 'windows')
CORE_COPY = os.path.join(Pool.STATE, 'pass', 'state.json')
BUSY = healthz(**{MAIN: {'busy': 1}})
IDLE = healthz()
DUE_LINE = ('runner-updater: pass: hz-docker is due for runner %s: the switch window, pool-image.sh up --unattended %s '
            '%s (its lines follow)' % (V, V, NEW))
WAITS = 'runner-updater: pass: hz-docker: the switch to runner %s waits for idle (since ' % V   # W2 fix1 (opus F3)
NO_IDLE_S = 3 * DAY
BIG = 1000000          # KiB: df's size in the DISK cells (10 % of it: 100000)


class G(Due):
    """Due's rig (production on OLD, RUN_USER's records of CUR on OLD and of V on NEW, the release V 3 days old, ON),
    the pool IDLE (Due's own cells make it busy), and a pass that may write the state."""

    def __init__(self, test, hz=IDLE, **kw):
        super().__init__(test, **kw)
        self.p.curl['healthz'] = hz
        self.p.write(self.p.path('logs', 'systemctl.log'), '')   # the production's calls are not the updater's

    def go(self, rc=0):
        r = self.p.updater('pass')
        self.t.assertEqual(r.returncode, rc, r.stdout[-5000:] + r.stderr)
        return r

    def fam(self):
        return self.families().get(FAM, {})

    def held(self, name=None):
        return [s for s in self.fam().get('stops', []) if name is None or s['stop'] == name]

    def calls(self, verb):
        return [l for l in self.p.lines('systemctl') if l.split(' ')[1:2] == [verb]]

    def ups(self):
        """The switch windows the passes started: each a journal (open, or archived) of kind switch."""
        out = [l for _, l in self.p.closed() if 'kind switch' in l]
        w = self.p.window()
        return out + ([w] if w and 'kind switch' in w else [])


@needs_container
class TheSwitchCaller(unittest.TestCase):
    def test_a_due_release_on_an_idle_pool_is_switched_by_the_pass(self):
        """E-1: one window `up --unattended V D`, one stop and one start; THE APPLY STEP: the candidate V on D's image,
        previous the old image, `due` gone in that write (E-15); DUE's line says what was done; exit 0. No "would"."""
        g = G(self)
        r = g.go()
        self.assertIn(DUE_LINE, r.stdout)
        self.assertNotIn('would switch', r.stdout)
        self.assertIn('runner-updater: pass: switched hz-docker to %s: it runs %s (the window journal ' % (V, ref(NEW)),
                      r.stdout)
        ups = g.ups()
        self.assertEqual(len(ups), 1, r.stdout[-3000:])
        self.assertIn('digest ' + NEW, ups[0])
        self.assertEqual((len(g.calls('stop')), len(g.calls('start')), len(g.calls('restart'))), (1, 1, 0))
        f = g.fam()
        self.assertEqual(f['candidate']['version'], V)
        self.assertEqual(f['candidate']['lines'], {MAIN: ref(NEW), SMALL: ref(NEW)})
        self.assertEqual(f['previous'], {MAIN: ref(OLD), SMALL: ref(OLD)})
        self.assertNotIn('due', f, 'E-15: the close that sets the candidate removes `due`')
        self.assertIsNone(g.p.window())
        self.assertEqual(g.p.images(), [ref(NEW)] * 2)
        r2 = g.go()
        self.assertIn(NOT + 'an open candidate (runner %s)' % V, r2.stdout)

    def test_controls_no_window_starts(self):
        """OFF; an open candidate (DUE step 1); a STOP that holds it (step 2); this pass's RECOVER started runscaler
        (D-g: a pass makes at most one restart; a window cut before its first effect, with the unit down: RECOVER's
        start is the pass's one): no switch window, and DUE's line says why."""
        for why in ('off', 'a candidate', 'a stop', "recover's start"):
            with self.subTest(why):
                fam = {'candidate': {'version': '2.338.9', 'lines': {MAIN: ref(OLD), SMALL: ref(OLD)},
                                     'closed_at': 1761955200}} if why == 'a candidate' else \
                      {'stops': [stop('HAND CHANGE', text='x')]} if why == 'a stop' else None
                g = G(self, family=fam)
                if why == 'off':
                    st = json.loads(g.p.read(STATE))
                    st['on'] = False
                    g.put(st)
                if why == "recover's start":
                    os.makedirs(WINDOWS, mode=0o700, exist_ok=True)
                    g.p.write(WINDOW, 'window 20261106010000-4242\n', 0o600)
                    g.p.act('stop')                                # the unit enabled and down: RECOVER starts it
                r = g.go()
                self.assertEqual(g.ups(), [], r.stdout[-3000:])
                self.assertNotIn('pool-image.sh up --unattended', r.stdout)
                if why == "recover's start":
                    self.assertIn("this pass's RECOVER started runscaler", r.stdout)
                    self.assertEqual(len(g.calls('start')), 1)

    def test_a_child_that_restarted_and_left_its_journal_open_is_a_stop_with_no_recover(self):
        """E-1 + r2 FOLD (Codex r1 F1, Opus r1 F4), E-13: the new runscaler never serves (it hangs after the stop):
        `up` journals `pre-close-failure` and exits 1 with its journal open after its own stop and start: no RECOVER in
        this pass, exactly one stop and one start, the STOP line, exit 1, and THE OUTAGE RULE (the last step) holds POOL
        DOWN naming the journal's last line (Codex r1 F2). The control: an open journal with neither line (a hand change
        found right after `rename-start`): RECOVER runs in the same pass."""
        g = G(self)
        g.p.hooks(('systemctl:stop-done', 'hang'))
        r = g.go(rc=1)
        w = g.p.window()
        self.assertIsNotNone(w, r.stdout[-3000:])
        self.assertIn('pre-close-failure', [l.split(' ')[0] for l in w])
        self.assertNotIn('recover-start', [l.split(' ')[0] for l in w], 'RECOVER ran in the same pass')
        self.assertEqual((len(g.calls('stop')), len(g.calls('start')), len(g.calls('restart'))), (1, 1, 0))
        self.assertIn('the next run\'s RECOVER ends it (a pass makes at most one restart of runscaler)', r.stdout)
        pd = g.held('POOL DOWN')
        self.assertEqual(len(pd), 1, r.stdout[-3000:])
        self.assertIn('pre-close-failure', pd[0]['detail']['text'])
        c = G(self)
        c.p.hooks(('journal:rename-start', 'hand-file'))
        r = c.go()
        w = c.ups()[-1]
        self.assertIn('recover-start', [l.split(' ')[0] for l in w], r.stdout[-3000:])
        self.assertIn('POOL IMAGE RECOVER: ', r.stdout)

    def test_a_child_that_closed_with_a_stop_is_applied_and_the_pass_exits_0(self):
        """`up` exits 1 with its journal CLOSED (STAGED changed after THE BACKUP: STOP check failed, closed pre): THE
        APPLY STEP holds check failed of V; no candidate; a STOP held anew: the pass exits 0 (E-15), and the next
        pass's DUE says step 8 (a STOP of the eligible release)."""
        g = G(self)
        g.p.hooks(('mv-done:config.toml.prev', 'edit-staged'))
        r = g.go()
        cf = g.held('check failed')
        self.assertEqual(len(cf), 1, r.stdout[-3000:])
        self.assertEqual(cf[0]['version'], V)
        self.assertIsNone(g.fam().get('candidate'))
        self.assertIsNone(g.p.window())
        g.p.hooks()
        self.assertIn(NOT + 'STOP check failed (runner %s): it is of the eligible release' % V, g.go().stdout)

    def test_the_switched_line_says_it_runs_only_after_a_start_into_its_target(self):
        """B4a fix 1 (Opus r1 F1): a person's `systemctl --user disable` during the switch's drain: the window closes
        target-idle (its TARGET installed, nothing started, STOP CI DISABLED held), the candidate is set, and the pass's
        line says the TARGET is installed and runscaler has not started into it, never "it runs". The control: the
        uninterrupted switch (target-running) says "it runs IMAGE"."""
        for disable in (True, False):
            with self.subTest(disable=disable):
                g = G(self)
                if disable:
                    g.p.hooks(('systemctl:stop-done', 'disable'))
                r = g.go()
                self.assertEqual(g.fam()['candidate']['version'], V, r.stdout[-3000:])
                line = [l for l in r.stdout.splitlines() if l.startswith('runner-updater: pass: switched hz-docker to ')]
                self.assertEqual(len(line), 1, r.stdout[-3000:])
                if disable:
                    self.assertEqual(len(g.calls('start')), 0)
                    self.assertEqual([s['stop'] for s in g.held()], ['CI DISABLED'])
                    self.assertNotIn('it runs', line[0])
                    self.assertIn('runner-updater: pass: switched hz-docker to %s: %s is installed, and runscaler has '
                                  'not started into it (the close: target-idle; the window journal ' % (V, ref(NEW)),
                                  line[0])
                else:
                    self.assertTrue(line[0].startswith('runner-updater: pass: switched hz-docker to %s: it runs %s (the '
                                                       'window journal ' % (V, ref(NEW))), line[0])

    def test_a_child_that_kept_no_journal_is_followed_by_the_outage_rule(self):
        """Codex r1 F2: runscaler is down when the switch starts (the unit enabled: CI down): `up` exits 3 (START
        STATE) with no journal; THE OUTAGE RULE as the pass's last step holds POOL DOWN. The control: the same exit 3
        with a healthy busy pool holds none."""
        for down in (True, False):
            with self.subTest(down=down):
                g = G(self, hz=BUSY)
                if down:
                    g.p.hooks(('journal:window', 'stop'))       # it stops right after the window's first line
                r = g.go()
                self.assertEqual(g.p.window(), None)
                self.assertIn(WAITS, r.stdout)
                self.assertEqual(len(g.held('POOL DOWN')), 1 if down else 0, r.stdout[-3000:])


EXTRA, DOCKER = 'linux-ci-pool', 'linux-ci-docker'
ALL = (MAIN, SMALL, EXTRA, DOCKER)


def healthz4(**over):
    """support.healthz with the extra set and the Docker set, ready and idle; over: {set name: fields to change}."""
    h = healthz(**{n: f for n, f in over.items() if n in (MAIN, SMALL)})
    for n in (EXTRA, DOCKER):
        h['scale_sets'].append(dict({'name': n, 'ready': True, 'idle': 0, 'busy': 0, 'metrics': {}}, **over.get(n, {})))
    return h


def pool4(test):
    """A Pool of four sets (no production yet): test_dind_render's Docker host (its set is EXTRA1) plus a plain EXTRA2."""
    return docker_host(test, CONF + 'EXTRA2_SET=%s\nEXTRA2_LABEL=%s\n' % (EXTRA, EXTRA),
                       dict(CONCURRENT=NUMS['CONCURRENT'] + 2, EXTRA2_MAX=2, EXTRA2_CPU=3, EXTRA2_MEMORY=3072))


def lines_of(text):
    """{set: its runner-image} of a config's text, read line by line."""
    out, name = {}, None
    for l in text.splitlines():
        if l.startswith('name = "'):
            name = l.split('"')[1]
        elif l.startswith('runner-image = "'):
            out[name] = l.split('"')[1]
    return out


def other_image(text, name, image):
    """TEXT with the runner-image line of the set NAME alone on IMAGE (None: with no such line)."""
    head, tail = text.split('name = "%s"\n' % name)
    line = 'runner-image = "%s"\n' % lines_of(text)[name]
    return head + 'name = "%s"\n' % name + tail.replace(line, image and line.replace(lines_of(text)[name], image) or '', 1)


def only(text, names):
    """TEXT with the [[scaleset]] blocks of NAMES alone."""
    head, *blocks = text.split('[[scaleset]]\n')
    return '[[scaleset]]\n'.join([head] + [b for b in blocks if lines_of(b).keys() <= set(names)])


def counted(t):
    """Three counted start failures of the main set, settled: R1's rollback."""
    return failed(t) + failed(t + 10) + failed(t + 20) + scaling(t + 160) + scaling(t + 161)


class G4(G):
    """G's rig on a pool of four sets."""
    SETS = 4

    def __init__(self, test, hz=None, **kw):
        super().__init__(test, hz=hz or healthz4(), **kw)
        self.before = self.p.config()                 # config.toml of the production, every set on OLD
        self.after = self.before.replace(ref(OLD), ref(NEW))

    def pool(self, test):
        return pool4(test)

    def lines(self):
        return lines_of(self.p.config())

    def restarts(self):
        return tuple(len(self.calls(v)) for v in ('stop', 'start', 'restart'))

    def state(self, change):
        """CHANGE(the family's member of the state), written back."""
        with open(STATE) as f:
            st = json.load(f)
        change(st['families'].setdefault(FAM, {}))
        self.p.write(STATE, json.dumps(st) + '\n', 0o600)

    def by_hand(self, text, restart=True):
        """A person writes config.toml, and restarts runscaler on it."""
        self.p.write(self.p.rpath('config.toml'), text, 0o600)
        if restart:
            m = int(os.stat(self.p.rpath('config.toml')).st_mtime)
            self.p.set_unit(start=max(m, self.p.clock()) + 1, pid=200)

    def switched(self):
        """The pass's own switch to V: the start of the rollback and accept cells."""
        r = self.go()
        self.t.assertEqual(self.p.config(), self.after, r.stdout[-3000:])
        self.t.assertEqual(self.fam()['candidate']['version'], V)
        return r

    def observed(self, records):
        """A pass opens the candidate's evidence window; then RECORDS(t) reach runscaler's log. The window's start."""
        self.go()
        r1 = json.loads(self.p.read(os.path.join(Pool.STATE, 'pass', 'r1.json')))['families'][FAM]
        self.t.assertTrue(r1['open'], r1)
        with open(self.p.rpath('runner.log'), 'a') as f:
            f.write(records(int(time.time()) + 100))
        return r1['since']

    def rolled_back(self, r, why, n):
        """ONE rollback window of WHY after the N windows before it, with its one stop and one start: config.toml is byte
        for byte the file before the switch, so all four sets run OLD."""
        t = self.t
        ws = self.p.closed()[n:]
        t.assertEqual([(value(l, 'kind'), value(l, 'why')) for _, l in ws], [('rollback', why)],
                      '%r\n%s' % ([s['stop'] + ': ' + str(s['detail'].get('text')) for s in self.held()],
                                  r.stdout[-3000:]))
        t.assertEqual(self.lines(), dict.fromkeys(ALL, ref(OLD)))
        t.assertEqual(self.p.config(), self.before)
        t.assertEqual(self.restarts(), (2, 2, 0), "the switch's restart and the rollback's")
        f = self.fam()
        t.assertEqual((f.get('candidate'), f.get('previous'), f.get('back_until')), (None, None, None))


@needs_container
class FourSets(unittest.TestCase):
    def test_a_due_release_switches_the_image_of_all_four_sets_and_nothing_else(self):
        """An idle pool: one window, one stop and one start; config.toml differs from the file before in its four
        runner-image lines alone, config.toml.prev is that file, and the candidate is V on NEW with previous OLD."""
        g = G4(self)
        self.assertEqual(g.lines(), dict.fromkeys(ALL, ref(OLD)), 'the premise: four sets, one image')
        r = g.go()
        self.assertEqual(len(g.ups()), 1, r.stdout[-3000:])
        self.assertEqual(g.lines(), dict.fromkeys(ALL, ref(NEW)))
        self.assertEqual(g.p.config(), g.after)
        self.assertEqual(g.p.config('config.toml.prev'), g.before)
        self.assertEqual(g.restarts(), (1, 1, 0))
        self.assertIsNone(g.p.window())
        f = g.fam()
        self.assertEqual(f['candidate']['version'], V)
        self.assertEqual(f['candidate']['lines'], dict.fromkeys(ALL, ref(NEW)))
        self.assertEqual(f['previous'], dict.fromkeys(ALL, ref(OLD)))
        self.assertEqual(g.held(), [])

    def test_a_busy_extra_or_docker_set_makes_the_pass_wait(self):
        """The two judged sets are idle, one other set runs a job: the pass waits, names that set, and changes nothing."""
        for busy in (EXTRA, DOCKER):
            with self.subTest(busy=busy):
                g = G4(self, hz=healthz4(**{busy: {'busy': 1}}))
                r = g.go()
                self.assertIn(DUE_LINE, r.stdout)
                self.assertIn(WAITS, r.stdout)
                self.assertIn('%s: busy 1' % busy, r.stdout)
                self.assertEqual(g.p.config(), g.before)
                self.assertIsNone(g.p.config('config.toml.prev'))
                self.assertEqual(g.ups(), [])
                self.assertEqual(g.restarts(), (0, 0, 0))
                self.assertIsNone(g.fam().get('candidate'))

    def test_r1_s_rollback_puts_all_four_sets_back(self):
        """The pass's own switch, then three counted start failures: the real core's R1 says rollback, and that pass
        puts back the file before the switch and rejects V."""
        g = G4(self)
        g.switched()
        g.observed(counted)
        n = len(g.p.closed())
        r = g.go()
        self.assertIn("runner-updater: pass: R1's rollback is due for hz-docker (runner %s)" % V, r.stdout)
        g.rolled_back(r, 'r1', n)
        self.assertEqual(g.fam()['rejected'], [V])
        self.assertEqual([s['stop'] for s in g.held()], ['ROLLED BACK'])

    def test_the_failures_of_an_extra_set_alone_are_not_judged(self):
        """R1 judges the main and the small set: the same three failures, on the extra set, roll nothing back."""
        g = G4(self)
        g.switched()
        g.observed(lambda t: counted(t).replace(MAIN, EXTRA))
        r = g.go()
        self.assertNotIn("R1's rollback is due", r.stdout)
        with open(os.path.join(Pool.STATE, 'pass', 'facts.json')) as f:
            self.assertEqual(json.load(f)['families'][FAM]['sets'], [MAIN, SMALL])
        self.assertEqual((g.p.config(), g.restarts(), g.held()), (g.after, (1, 1, 0), []))

    def test_a_person_s_back_puts_all_four_sets_back(self):
        """The pass's own switch, then `runner-updater back hz-docker`: exit 0, the file before the switch."""
        g = G4(self)
        g.switched()
        n = len(g.p.closed())
        r = g.p.updater('back', FAM)
        g.rolled_back(r, 'back', n)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertEqual(g.held(), [])

    def accepted(self):
        """The pass's own switch, a job that succeeded, 72 h: the pass accepts. (the rig, that pass, its clock)"""
        g = G4(self)
        g.switched()
        since = g.observed(lambda t: completed(t, 'succeeded') + scaling(t + 1))
        now = g.p.clock(now=since + 72 * 3600)
        r = g.go()
        self.assertIn('runner-updater: pass: accepted hz-docker: runner %s: ' % V, r.stdout)
        return g, r, now

    def test_an_accept_keeps_the_image_of_all_four_sets(self):
        """After the accept: no candidate, `previous` OLD until 7 days later, no STOP, no more restart, all four sets on
        NEW; the next pass finds nothing due."""
        g, r, now = self.accepted()
        f = g.fam()
        self.assertIsNone(f['candidate'])
        self.assertEqual(f['back_until'], now + 7 * DAY)
        self.assertEqual(f['previous'], dict.fromkeys(ALL, ref(OLD)))
        self.assertEqual(g.held(), [])
        self.assertIn('restores %s until ' % ref(OLD), r.stdout)
        self.assertEqual(g.p.config(), g.after)
        self.assertEqual(g.p.config('config.toml.prev'), g.before)
        r = g.go()
        self.assertIn(NOT + 'release v%s is not newer than its runner %s' % (V, V), r.stdout)
        self.assertEqual(g.restarts(), (1, 1, 0))

    def test_a_stop_an_earlier_release_held_does_not_keep_the_pool_on_the_new_image(self):
        """The states an updater of an earlier release left: every set's lines, and the STOP that its two-set reading
        held (HAND CHANGE with the candidate open, ROLLBACK FAILED after an accept). `back`, and R1's own pass, roll all
        four sets back, and the window drops that STOP."""
        for held, who in (('HAND CHANGE', 'back'), ('HAND CHANGE', 'r1'), ('ROLLBACK FAILED', 'back')):
            with self.subTest(held=held, who=who):
                if held == 'HAND CHANGE':
                    g = G4(self)
                    g.switched()
                    self.assertEqual(g.fam()['candidate']['lines'], dict.fromkeys(ALL, ref(NEW)))
                else:
                    g, _, _ = self.accepted()
                self.assertEqual(g.fam()['previous'], dict.fromkeys(ALL, ref(OLD)))
                if who == 'r1':
                    g.observed(counted)
                g.state(lambda f: f.update(stops=[stop(held, V)]))
                n = len(g.p.closed())
                r = g.p.updater('back', FAM) if who == 'back' else g.go()
                g.rolled_back(r, who, n)
                self.assertEqual([s['stop'] for s in g.held()], [] if who == 'back' else ['ROLLED BACK'])

    def test_a_hand_edit_of_one_other_set_holds_hand_change(self):
        """After the switch, a person changes the image of the extra set alone, of the Docker set alone, or removes the
        extra set, and restarts: `back` exits 1 and R1's pass exits 0, each holds HAND CHANGE, and neither starts a
        window. The same edit of config.toml.prev alone: ROLLBACK FAILED, and no window. A set removed: the step that
        keeps the candidate is named only while R1 has no rollback verdict (the next pass would undo it), by a pass and
        by the `back` after it."""
        third = ref(digest(36))
        for what in (EXTRA, DOCKER, 'removed', 'prev'):
            for who in ('back', 'r1'):
                with self.subTest(what=what, who=who):
                    g = G4(self)
                    g.switched()
                    want = 'HAND CHANGE'
                    if what == 'prev':
                        want = 'ROLLBACK FAILED'
                        g.p.write(g.p.rpath('config.toml.prev'), other_image(g.before, EXTRA, third), 0o600)
                    elif what == 'removed':
                        g.by_hand(only(g.after, set(ALL) - {EXTRA}))
                    else:
                        g.by_hand(other_image(g.after, what, third))
                    if who == 'r1':
                        g.p.clock(plus=600)
                        g.observed(counted)       # the failures come after the edit's restart
                        self.assertEqual(g.held(), [])
                    text, n = g.p.config(), len(g.p.closed())
                    r = g.p.updater('back', FAM) if who == 'back' else g.go()
                    self.assertEqual(r.returncode, 1 if who == 'back' else 0, r.stdout[-3000:] + r.stderr)
                    self.assertEqual([s['stop'] for s in g.held()], [want], r.stdout[-3000:])
                    self.assertEqual((g.p.config(), len(g.p.closed()), g.restarts()), (text, n, (1, 1, 0)))
                    self.assertIsNone(g.p.window())
                    if what != 'removed':
                        continue
                    keep = '; to keep runner %s instead: ' % V
                    said, = [s['detail']['text'] for s in g.held()]
                    self.assertIn("the pool's sets changed after the switch: ", said)
                    self.assertEqual(keep in said, who == 'back', said)
                    if who == 'r1':
                        self.assertTrue(said.endswith('restart runscaler on it, and the next pass tries again'), said)
                        g.p.updater('back', FAM)
                        said, = [s['detail']['text'] for s in g.held()]
                        self.assertTrue(said.endswith('restart runscaler on it, and then run back again'), said)

    def test_a_state_of_two_sets_on_a_pool_of_four_stops_and_says_the_next_steps(self):
        """Sets added after the switch: the state's candidate has two lines, config.toml four. `back` would drop the
        added sets unseen: STOP HAND CHANGE names both lists of sets and the next steps, and nothing changes. Each step
        works, once the candidate's own two sets are back (host.conf's too) and runscaler restarted: `back` rolls back;
        or RUN_USER's new build of V and `rebuild`, which keeps the candidate. Each drops the STOP."""
        judged = {MAIN, SMALL}
        for step in ('back', 'keep'):
            with self.subTest(step):
                g = G4(self)
                g.switched()
                g.state(lambda f: [f[m].update(lines={n: f[m]['lines'][n] for n in judged}) if m == 'candidate' else
                                   f.update(previous={n: f[m][n] for n in judged}) for m in ('candidate', 'previous')])
                # the two sets' own file, CONCURRENT as pool_env() gives it for them
                many = 'concurrent = %d\n' % (NUMS['CONCURRENT'] + 2)
                self.assertEqual(g.before.count(many), 1)
                before, two = (only(t, judged).replace(many, 'concurrent = 4\n') for t in (g.before, g.after))
                self.assertEqual(lines_of(before), dict.fromkeys(judged, ref(OLD)))
                g.p.write(g.p.rpath('config.toml.prev'), before, 0o600)
                n = len(g.p.closed())
                r = g.p.updater('back', FAM)
                self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
                held, = g.held()
                self.assertEqual(held['stop'], 'HAND CHANGE')
                self.assertTrue(held['detail']['text'].startswith(
                    "the pool's sets changed after the switch: config.toml has %s, and its candidate was switched with %s: "
                    % (' '.join(sorted(ALL)), ' '.join(sorted(judged)))), held)
                self.assertIn("put the candidate's config back (with its sets and its image), restart runscaler on it, and "
                              'then run back again; to keep runner %s instead: after that restart, as root: `ssh ' % V,
                              held['detail']['text'])
                self.assertIn("runner-updater build %s'`, then `runner-updater rebuild hz-docker %s`" % (V, V),
                              held['detail']['text'])
                r = g.p.updater('rebuild', FAM)
                self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
                self.assertIn("runner-updater: REFUSE rebuild hz-docker: the pool's sets changed after the switch: ", r.stdout)
                self.assertEqual((g.p.config(), len(g.p.closed()), g.restarts()), (g.after, n, (1, 1, 0)))
                conf = g.p.read(g.p.path('host.conf'))
                g.p.write(g.p.path('host.conf'), ''.join(l for l in conf.splitlines(True) if not l.startswith('EXTRA')), 0o644)
                g.p.pool_env()
                g.by_hand(two)
                g.p.curl['healthz'] = IDLE
                if step == 'back':
                    r = g.p.updater('back', FAM)
                else:
                    new = digest(41)
                    g.p.record(V, new)
                    g.p.curl['served'] = g.p.curl['served'] + [new]
                    r = g.p.updater('rebuild', FAM, V)
                self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
                self.assertEqual(g.p.config(), before if step == 'back' else two.replace(ref(NEW), ref(new)))
                self.assertEqual((g.held(), g.restarts()), ([], (2, 2, 0)))
                self.assertEqual((g.fam()['candidate'] or {}).get('version'), None if step == 'back' else V)

    def test_after_an_accept_back_stops_when_the_sets_changed_and_when_there_is_nothing_to_go_back_to(self):
        """Sets added after the accept (config.toml.prev and `previous` hold two), or a set removed (host.conf, pool.env
        and config.toml hold three): the window stops before its rename (ROLLBACK FAILED: the kept config differs in
        more than the image), so `back` never brings a set back or drops one. A pool that runs the previous image on all
        four sets already: a REFUSE, and no window."""
        for what in ('added', 'removed', 'already'):
            with self.subTest(what):
                g, _, _ = self.accepted()
                if what == 'added':
                    g.p.write(g.p.rpath('config.toml.prev'), only(g.before, {MAIN, SMALL}), 0o600)
                    g.state(lambda f: f.update(previous=dict.fromkeys((MAIN, SMALL), ref(OLD))))
                elif what == 'removed':
                    conf = g.p.read(g.p.path('host.conf'))
                    g.p.write(g.p.path('host.conf'), ''.join(l for l in conf.splitlines(True)
                                                             if not l.startswith('EXTRA2_')), 0o644)
                    g.p.pool_env(**NUMS)
                    many = 'concurrent = %d\n' % (NUMS['CONCURRENT'] + 2)
                    self.assertEqual(g.after.count(many), 1)
                    g.by_hand(only(g.after, set(ALL) - {EXTRA}).replace(many, 'concurrent = %d\n' % NUMS['CONCURRENT']))
                else:
                    g.by_hand(g.before)
                text, n = g.p.config(), len(g.p.closed())
                r = g.p.updater('back', FAM)
                self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
                if what != 'already':
                    self.assertEqual([s['stop'] for s in g.held()], ['ROLLBACK FAILED'])
                    self.assertIn('(sets or numbers changed since the switch)', r.stdout)
                else:
                    self.assertIn('already, its previous image: nothing to go back to', r.stdout)
                    self.assertEqual((len(g.p.closed()), g.held()), (n, []))
                self.assertEqual((g.p.config(), g.restarts()), (text, (1, 1, 0)))

    def test_an_extra_set_on_another_image_or_none_is_no_baseline(self):
        """The judged sets on OLD, the extra set on another image or with no image line (a hand edit, restarted): DUE says
        NO BASELINE, names each set's image and the step that ends it, and starts no window. That step done, the next
        pass switches V."""
        for other in (ref(NEW), None):
            with self.subTest(other=other):
                g = G4(self)
                g.by_hand(other_image(g.before, EXTRA, other))
                self.assertEqual(lines_of(g.p.config()).get(EXTRA), other)
                g.p.clock(plus=600)
                r = g.go()
                self.assertIn(NOT + 'STOP NO BASELINE: its sets (%s) do not name one image in config.toml (%s): put the image '
                              'the pool must run on the runner-image line of every set of %s, then restart runscaler'
                              % (', '.join((MAIN, SMALL, DOCKER, EXTRA)),
                                 ', '.join((ref(OLD), ref(OLD), ref(OLD), other or 'none')), g.p.rpath('config.toml')),
                              r.stdout)
                self.assertNotIn('runner-updater rebuild', r.stdout)
                self.assertEqual((g.ups(), g.restarts()), ([], (0, 0, 0)))
                g.by_hand(g.before)
                g.p.clock(plus=600)
                g.go()
                self.assertEqual((len(g.ups()), g.lines()), (1, dict.fromkeys(ALL, ref(NEW))))

    def test_no_idle_ends_when_all_four_sets_run_the_release_and_not_before(self):
        """V went in by hand, and a restart after it. All four sets on NEW: the pass drops the held NO IDLE of V. The
        extra set still on OLD, or with no image line: it stays."""
        for extra, gone in ((ref(NEW), True), (ref(OLD), False), (None, False)):
            with self.subTest(extra=extra):
                g = G4(self)
                g.by_hand(g.after if gone else other_image(g.after, EXTRA, extra))
                g.state(lambda f: f.update(stops=[stop('NO IDLE', V)]))
                g.p.clock(plus=600)
                r = g.go()
                self.assertEqual([s['stop'] for s in g.held()], [] if gone else ['NO IDLE'], r.stdout[-3000:])
                self.assertEqual('STOP NO IDLE (runner %s) is gone: ' % V in r.stdout, gone)
                self.assertEqual((g.ups(), g.restarts()), ([], (0, 0, 0)))

    def test_retry_reads_the_one_image_of_four_sets(self):
        """retry of a rolled back V that RUN_USER has no build record of: it names the build V waits for, so it read the
        pool's version from the four lines."""
        g = G4(self, built=False)
        g.go()
        with open(STATE) as f:
            st = json.load(f)
        st['families'][FAM] = dict(st['families'].get(FAM, {}), rejected=[V],
                                   stops=[stop('ROLLED BACK', V, set=MAIN, failures=[], connect_only=False, reason='planted')])
        g.p.write(STATE, json.dumps(st) + '\n', 0o600)
        r = g.p.updater('retry', FAM)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertIn("retry starts nothing, and DUE's next pass switches it once that record is there", r.stdout)

    def test_back_after_an_accept_puts_all_four_sets_back(self):
        """Within the 7 days, `runner-updater back hz-docker` does what the accept's line says it does."""
        g, _, _ = self.accepted()
        n = len(g.p.closed())
        r = g.p.updater('back', FAM)
        g.rolled_back(r, 'back', n)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr)
        self.assertEqual(g.held(), [])


@needs_container
class TheNoIdleClock(unittest.TestCase):
    def test_three_days_of_a_busy_pool_hold_no_idle(self):
        """E-2, E-11: each pass's `up` finds the pool busy and exits 3 (no journal): the pass exits 0 with "waits for
        idle (since T0)", `due` {V, T0}; at T0 + 3 days - 1 s it still waits; at T0 + 3 days: STOP NO IDLE of V, held,
        detail.digest D and the hand line `runner-updater switch-now hz-docker` (status prints it), exit 0; the next
        pass is held by it (DUE step 2: a newer release does not proceed alone past it)."""
        g = G(self, hz=BUSY)
        t0 = g.p.clock()
        r = g.go()
        self.assertIn(WAITS, r.stdout)
        self.assertEqual(g.fam()['due'], {'version': V, 'since': t0})
        self.assertEqual(g.ups(), [])
        for plus, held in ((NO_IDLE_S - 1, False), (NO_IDLE_S, True)):
            g.p.clock(now=t0 + plus)
            r = g.go()
            self.assertEqual(g.fam()['due'], {'version': V, 'since': t0})
            ni = g.held('NO IDLE')
            if not held:
                self.assertEqual(ni, [], r.stdout[-3000:])
                self.assertIn(WAITS, r.stdout)
                continue
            self.assertEqual(len(ni), 1, r.stdout[-3000:])
            self.assertEqual((ni[0]['version'], ni[0]['detail']['digest'], ni[0]['detail']['hand']),
                             (V, NEW, 'runner-updater switch-now hz-docker'))
            self.assertIn('runner-updater: pass: hz-docker holds STOP NO IDLE (runner %s): ' % V, r.stdout)
        self.assertIn('Next: `runner-updater switch-now hz-docker`', g.p.updater('status').stdout)
        g.p.clock(plus=600)
        r = g.go()
        self.assertIn(NOT + 'STOP NO IDLE (runner %s): a newer release does not proceed alone past it' % V, r.stdout)
        self.assertEqual(g.ups(), [])

    def test_off_days_count_and_a_newer_release_starts_the_clock_again(self):
        """E-2: `due` stays while the updater is OFF (those days count): a busy pass, `off`, 3 days, `on`, a busy pass:
        NO IDLE at once. The control: a newer release (eligible, built) at that pass: `due` {that version, now}, it
        waits, no NO IDLE."""
        for newer in (False, True):
            with self.subTest(newer=newer):
                g = G(self, hz=BUSY)
                t0 = g.p.clock()
                g.go()
                for cmd in ('off',):
                    self.assertEqual(g.p.updater(cmd).returncode, 0)
                g.p.clock(now=t0 + NO_IDLE_S)
                self.assertEqual(g.p.updater('on').returncode, 0)
                if newer:
                    g.p.gh.release('2.340.0', tarball('2.340.0'), latest=True, published=iso(t0 - 3 * DAY))
                    g.p.record('2.340.0', digest(40))
                    g.p.curl['served'] = g.p.curl['served'] + [digest(40)]
                now = g.p.clock()
                r = g.go()
                if newer:
                    self.assertEqual(g.fam()['due'], {'version': '2.340.0', 'since': now})
                    self.assertEqual(g.held('NO IDLE'), [], r.stdout[-3000:])
                    self.assertIn(WAITS.replace(V, '2.340.0'), r.stdout)   # the line names the version that waits
                else:
                    self.assertEqual(g.fam()['due'], {'version': V, 'since': t0})
                    self.assertEqual(len(g.held('NO IDLE')), 1, r.stdout[-3000:])

    def test_a_pass_while_a_cut_switch_waits_exits_1_and_one_with_no_journal_exits_0(self):
        """E-11: a due release on a busy pool keeps no journal: exit 0 "waits for idle". A CUT switch (killed right
        after its rename) whose RECOVER waits for idle keeps its journal: exit 1, and no second window."""
        g = G(self, hz=BUSY)
        self.assertIn(WAITS, g.go().stdout)
        c = cut(self, 'up', ('journal:renamed', 'kill'))      # a switch cut right after its rename
        c.p.curl['healthz'] = BUSY
        os.makedirs(Pool.STATE, mode=0o700, exist_ok=True)
        c.p.write(STATE, json.dumps({'format': 1, 'on': True, 'families': {}}) + '\n', 0o600)
        r = c.p.updater('pass')
        self.assertEqual(r.returncode, 1, r.stdout[-3000:] + r.stderr)
        self.assertIn('the switch waits for idle', r.stdout)
        self.assertEqual(c.p.window()[:len(c.cut)], c.cut, 'the journal stays open')
        self.assertEqual(c.p.closed(), [], 'no second window')


@needs_container
class TheTwoLevels(unittest.TestCase):
    def test_a_held_disk_is_cleared_at_10_percent_free_and_due_goes_on(self):
        """THE TWO LEVELS (i), before the facts: DISK held, df exactly 10 % free -> cleared in that pass, and DUE goes
        on to the switch (busy here: it waits for idle). The control: 10 % less 1 KiB -> DISK stays, DUE held at step
        2, no window."""
        for avail, cleared in ((BIG // 10, True), (BIG // 10 - 1, False)):
            with self.subTest(avail=avail):
                g = G(self, hz=BUSY, family={'stops': [stop('DISK', text='low')]})
                g.p.disk(BIG, avail)
                r = g.go()
                self.assertEqual(g.held('DISK') == [], cleared, r.stdout[-3000:])
                if cleared:
                    self.assertIn('runner-updater: pass: STOP DISK is cleared', r.stdout)
                    self.assertIn(WAITS, r.stdout)
                else:
                    self.assertIn(NOT + 'STOP DISK (no runner version)', r.stdout)
                    self.assertNotIn('pool-image.sh up --unattended', r.stdout)

    def test_disk_is_raised_only_when_a_release_is_due(self):
        """E-9 + r2 FOLD: df 10 % less 1 KiB and a due release: STOP DISK held (its text the free and the size, its
        hand line names /home/RUN_USER), no window, exit 0; exactly 10 %: the switch goes on (up's own check passes:
        one disk_ok). The control: the same disk with no release due (it is younger than 2 days): no DISK."""
        for avail, age, held in ((BIG // 10 - 1, 3 * DAY, True), (BIG // 10, 3 * DAY, False),
                                 (BIG // 10 - 1, DAY, False)):
            with self.subTest(avail=avail, age=age):
                g = G(self, age=age)
                g.p.disk(BIG, avail)
                r = g.go()
                d = g.held('DISK')
                self.assertEqual(len(d), 1 if held else 0, r.stdout[-3000:])
                if held:
                    self.assertIn('%d KiB free of %d' % (avail, BIG), d[0]['detail']['text'])
                    self.assertIn('free disk on /home/root', d[0]['detail']['hand'])
                    self.assertEqual(g.ups(), [])
                    self.assertIn('runner-updater: pass: hz-docker holds STOP DISK: ', r.stdout)
                elif age == 3 * DAY:
                    self.assertEqual(g.fam()['candidate']['version'], V, r.stdout[-3000:])

    def test_a_held_no_idle_ends_when_the_pool_runs_its_version_or_has_a_candidate(self):
        """THE TWO LEVELS (ii), before the facts: NO IDLE of V held; config.toml on V's image and runscaler restarted
        after that install (a hand switch: RUN_USER's record of the running image names V) -> gone in that pass, and DUE
        says "not newer". A candidate -> gone too. The control: the pool still on the older image -> it stays, and DUE
        holds at step 2. (An install with no restart after it: the next cell.)"""
        ni = stop('NO IDLE', V, text='3 days', digest=NEW, hand='runner-updater switch-now hz-docker')
        for why in ('the pool runs V', 'a candidate', 'an older image'):
            with self.subTest(why):
                fam = {'stops': [ni]}
                if why == 'a candidate':
                    fam['candidate'] = {'version': '2.338.9', 'lines': {MAIN: ref(OLD), SMALL: ref(OLD)},
                                        'closed_at': 1761955200}
                g = G(self, hz=BUSY, family=fam)
                if why == 'the pool runs V':
                    cfg = g.p.rpath('config.toml')
                    g.p.write(cfg, g.p.config().replace(ref(OLD), ref(NEW)), 0o600)
                    g.p.clock(plus=600)
                    g.p.act('restart')                      # the fake clock: a start after the install's second
                r = g.go()
                self.assertEqual(g.held('NO IDLE') == [], why != 'an older image', r.stdout[-3000:])
                if why == 'the pool runs V':
                    self.assertIn(NOT + 'release v%s is not newer than its runner %s' % (V, V), r.stdout)
                if why == 'an older image':
                    self.assertIn(NOT + 'STOP NO IDLE (runner %s)' % V, r.stdout)

    def test_a_held_no_idle_stays_until_runscaler_restarts_into_v(self):
        """B4a fix 1 (Codex r1 F1): NO IDLE of V held by real busy passes, no candidate; then a person's attended
        `pool-image.sh up V` (README "A new runner release", step 2, NO IDLE's hand path) cut between its install of
        config.toml (V's image) and its restart: the runscaler that runs started before that install, so the pool still
        runs the image before (config.toml's install counts nothing until a restart). The next pass keeps NO IDLE (its
        line says why), `due` {V, since} as it was, and it stops and starts nothing; DUE holds at step 2. So does a
        runscaler stopped after that install (no process: the safe side). The control: the same, then runscaler
        restarted after the install: that pass drops NO IDLE (DUE: not newer)."""
        for after in ('the install alone', 'runscaler stopped', 'control: restarted'):
            with self.subTest(after):
                restart = after.startswith('control')
                g = G(self, hz=BUSY)
                g.p.docker['versions'] = {ref(OLD): CUR + '\n', ref(NEW): V + '\n'}
                t0 = g.p.clock()
                g.go()
                g.p.clock(now=t0 + NO_IDLE_S)
                r = g.go()
                self.assertEqual(len(g.held('NO IDLE')), 1, r.stdout[-3000:])
                self.assertIsNone(g.fam().get('candidate'))
                g.p.hooks(('mv-done:config.toml', 'kill'))          # cut right after its install, before its restart
                r = g.p.unattended('up', V, prefix=())
                self.assertEqual(r.returncode, -9, r.stdout[-3000:] + r.stderr)
                g.p.hooks()
                self.assertIn('== 03-runscaler.sh real %s --image-only' % NEW, r.stdout)
                self.assertEqual(g.p.images(), [ref(NEW)] * 2)
                self.assertGreaterEqual(int(os.stat(g.p.rpath('config.toml')).st_mtime), g.p.unit_now()['start'],
                                        'the install came after the start of the runscaler that runs')
                if restart:
                    g.p.clock(plus=600)
                    g.p.act('restart')                      # the fake clock: a start after the install's second
                if after == 'runscaler stopped':
                    g.p.act('stop')                         # a person's plain stop: systemd shows no process
                g.p.clock(plus=600)
                g.p.write(g.p.path('logs', 'systemctl.log'), '')
                r = g.go()
                self.assertEqual((len(g.calls('stop')), len(g.calls('start')), len(g.calls('restart'))), (0, 0, 0))
                if restart:
                    self.assertEqual(g.held('NO IDLE'), [], r.stdout[-3000:])
                    self.assertIn('runner-updater: pass: STOP NO IDLE (runner %s) is gone: ' % V, r.stdout)
                    self.assertIn(NOT + 'release v%s is not newer than its runner %s' % (V, V), r.stdout)
                    continue
                self.assertEqual(len(g.held('NO IDLE')), 1, r.stdout[-3000:])
                self.assertEqual(g.fam()['due'], {'version': V, 'since': t0})
                self.assertIn('runner-updater: pass: STOP NO IDLE (runner %s) stays: config.toml names runner %s\'s '
                              'image, but runscaler has not started since its install (%s' % (
                                  V, V, 'no runscaler process' if after == 'runscaler stopped' else 'runscaler pid '),
                              r.stdout)
                self.assertIn(NOT + 'STOP NO IDLE (runner %s)' % V, r.stdout)
                self.assertEqual(g.ups(), [])

    def test_a_start_in_the_install_s_own_second_keeps_no_idle(self):
        """B4b item 9 (B4a review r2, Opus F1): the level's start-versus-install compare at its boundary. NO IDLE of V
        held by real busy passes; a person's attended `pool-image.sh up V` cut right after its install; runscaler's start
        planted at config.toml's install second: equal proves nothing (core.jq's "equal is NOT proven"): NO IDLE stays,
        and the line says why. The control: the start one second later drops it (DUE: not newer)."""
        for plus in (0, 1):
            with self.subTest(plus=plus):
                g = G(self, hz=BUSY)
                g.p.docker['versions'] = {ref(OLD): CUR + '\n', ref(NEW): V + '\n'}
                t0 = g.p.clock()
                g.go()
                g.p.clock(now=t0 + NO_IDLE_S)
                g.go()
                self.assertEqual(len(g.held('NO IDLE')), 1)
                g.p.curl['healthz'] = IDLE
                g.p.hooks(('mv-done:config.toml', 'kill'))
                r = g.p.unattended('up', V, prefix=())
                self.assertEqual(r.returncode, -9, r.stdout[-3000:] + r.stderr)
                g.p.hooks()
                m = int(os.stat(g.p.rpath('config.toml')).st_mtime)
                g.p.set_unit(start=m + plus)
                g.p.clock(plus=600)
                r = g.go()
                if plus:
                    self.assertEqual(g.held('NO IDLE'), [], r.stdout[-3000:])
                    self.assertIn(NOT + 'release v%s is not newer than its runner %s' % (V, V), r.stdout)
                else:
                    self.assertEqual(len(g.held('NO IDLE')), 1, r.stdout[-3000:])
                    self.assertIn('runner-updater: pass: STOP NO IDLE (runner %s) stays: ' % V, r.stdout)
                    self.assertIn('started at %d; config.toml installed at %d)' % (m, m), r.stdout)


@needs_container
class TheCoreStateCopy(unittest.TestCase):
    """E-14, the pass's side (B3 review r1: the copy has no freshness mark): `up` runs only after a successful run_core
    of the same locked pass, on its result. The small set reads not ready (all counts 0), the main set idle, so only an
    excuse could switch. A copy an older pass left (planted aged), one left while OFF (an OFF pass after it), and an
    aged entry of a set this host does not have each excuse nothing: the pass's own core state names no age, so `up`
    waits for idle. A pass that cannot write the copy (a folder in its place) starts no `up`. The control: the pass's
    own core state (the state's `core`, as earlier passes keep it) names the small set 25 h: excused, switched."""

    def test_only_this_pass_s_core_state_excuses(self):
        for why in ('an older pass', 'an off pass', 'another set', 'the copy cannot be written', 'control: its own'):
            with self.subTest(why):
                g = G(self, hz=healthz(**{SMALL: {'ready': False}}))
                now = g.p.clock()
                aged = {'format': 1, 'not_ready_since': {SMALL: now - 25 * 3600}}
                st = json.loads(g.p.read(STATE))
                if why in ('an older pass', 'an off pass'):
                    g.p.write(CORE_COPY, json.dumps(aged) + '\n', 0o600)
                if why == 'an off pass':
                    st['on'] = False
                    g.put(st)
                    self.assertEqual(g.p.updater('pass').returncode, 0)
                    st['on'] = True
                if why == 'another set':
                    st['core'] = {'format': 1, 'not_ready_since': {'linux-ci-other': now - 25 * 3600}}
                if why == 'control: its own':
                    st['core'] = aged
                g.put(st)
                if why == 'the copy cannot be written':
                    os.makedirs(CORE_COPY, mode=0o700)
                    r = g.go(rc=1)
                    self.assertIn('cannot copy the core', r.stdout)
                    self.assertEqual(g.ups(), [])
                    continue
                r = g.go()
                if why.startswith('control'):
                    self.assertEqual(g.fam()['candidate']['version'], V, r.stdout[-3000:])
                    self.assertIn('excused from readiness only', r.stdout)
                else:
                    self.assertIn(WAITS, r.stdout)
                    self.assertIn('not ready', r.stdout)
                    self.assertEqual(g.ups(), [])



class Text(unittest.TestCase):
    """The README's switch, as a person reads it (B4a item 12; every sentence a cell can read has a cell here, or in
    the cells named), the service's bound (E-13), and B3 review r1 Opus F1 (B4a item 13 (a)). Runs anywhere."""

    def test_the_readme_s_switch_section_and_its_stops(self):
        text = readme()
        upd = one(section(text, 'The updater: status, on, off, pass, build'))
        for s in ('`hz-docker is due for runner <version>`', '`hz-docker: the switch to runner <version> waits for idle (since <date>)`, exit 0',
                  'not ready for 24 hours is excused from readiness only', 'a pass that reads it ready starts it again',
                  'After 3 days of that (from the first pass that found it due, also while the updater was OFF or a '
                  'STOP held the family)', '`STOP NO IDLE` instead, with `runner-updater switch-now hz-docker`',
                  'it holds every later release too', '`STOP DISK`', 'free disk on `/home/<RUN_USER>`',
                  'never in a pass whose RECOVER started runscaler', '`switched hz-docker to <version>`',
                  '`accepted hz-docker`', '`STOP JOBS FAIL ON THE NEW IMAGE`', '`STOP NO EVIDENCE`',
                  'it first clears a `STOP DISK` once 10% of RUN_USER\'s filesystem is free',
                  'a `STOP NO IDLE` once the family has a candidate, or runscaler runs that release (or a newer one): '
                  'config.toml names its image and runscaler started after that file was installed (a hand switch ends '
                  'it too, once its restart is done; an install alone does not)',
                  'After an accept: the candidate is gone and `back` still restores the previous image until 7 days '
                  'after the accept', '`config.toml.prev` stays the rollback\'s config',
                  'the runner release it first found due and when (`due`)',
                  'The pass then holds or clears `STOP POOL DOWN` again, as its last step'):
            self.assertIn(s, upd)
        for s in ('would switch', 'would accept', 'would hold', 'switches nothing', 'takes no action'):
            self.assertNotIn(s, one(text))
        sw = one(section(text, "The updater's switch and rollback"))
        for s in ('`~/.local/state/runner-updater/pass/state.json`', 'RECOVER excuses none', '`--now`',
                  '`idle skipped`', '`--keep-prev`', '`windows/<id>.d/config.toml.backup`',
                  "the registry serves `config.toml.prev`'s image"):
            self.assertIn(s, sw)
        rb = one(section(text, 'The rollback, and what status shows of it'))
        for s in ('`STOP NO IDLE` names `runner-updater switch-now hz-docker`, which switches that release now',
                  'A `STOP NO IDLE` ends when runscaler runs that release: `switch-now`\'s window drops it, and so does a '
                  'release put in by hand at a quiet time', 'the first pass after that restart drops it',
                  'a config.toml installed without that restart (the step cut while it waits) keeps it',
                  '`systemctl --user enable runscaler`, then `systemctl --user restart runscaler` at idle',
                  '`systemctl --user enable --now runscaler`', 'its validate first'):
            self.assertIn(s, rb)
        up = one(section(text, 'Upgrading from a release before this one'))
        self.assertIn('An updater of an earlier release does not read that entry: on such a state every command of it '
                      'prints `WAIT` (exit 4) and changes nothing', up)

    def test_the_unfinished_window_s_backup_is_the_one_its_journal_names(self):
        """13 (a): step 3 names the file the journal's `backup` line names: config.toml.prev of a plain switch, the
        window folder's file of a switch whose journal has `keep-prev` (config.toml.prev is the earlier keep then), and
        of a rollback (the controls: a plain switch and a rollback keep their words)."""
        sec = one(section(readme(), 'An unfinished window the updater cannot end'))
        step3 = sec.split(' 3. ', 1)[1].split(' 4. ', 1)[0]
        for s in ('the file its `backup` line names', '`config.toml.prev` of a switch',
                  '`windows/<id>.d/config.toml.backup` of a switch whose journal has a `keep-prev` line',
                  '`config.toml.prev` is then the earlier keep: leave it as it is',
                  '`windows/<id>.d/config.toml.backup` of a rollback'):
            self.assertIn(s, step3)

    def test_the_install_line_drops_macos_s_extended_attributes(self):
        line = [l for l in readme().splitlines() if 'tar -C linux-docker' in l]
        self.assertEqual(len(line), 1)
        self.assertTrue(line[0].strip().startswith('COPYFILE_DISABLE=1 tar -C linux-docker --no-xattrs -cf - . '), line)

    def test_the_service_names_both_restart_sums(self):
        """E-13: a pass makes at most one restart, RECOVER's or one window's; the service's comment names both."""
        with open(os.path.join(REPO, 'linux-docker', 'config', 'runner-updater.service')) as f:
            svc = one(' '.join(l[2:] if l.startswith('# ') else l for l in f.read().splitlines()))
        for s in ('at most ONE restart of runscaler', "RECOVER's", "OR one window's: R1's rollback or DUE's switch",
                  'about 5310 s', 'TimeoutStartSec=2h'):
            self.assertIn(s, svc)


if __name__ == '__main__':
    unittest.main()
