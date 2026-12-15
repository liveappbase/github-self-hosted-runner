"""The systemd units of dvt-reaper (the D81 docker plan, A2b), linux-docker/config/: dvt-reaper.timer runs
dvt-reaper.service every minute (OnUnitActiveSec=1min), a oneshot of /usr/local/sbin/dvt-reaper with
TimeoutStartSec=30s; dvt-check.socket listens on /run/dvt-check.sock, root:RS_USER 0660 (RS_USER: the host config's,
filled in by the root change's render: @RS_USER@ here), Accept=yes, MaxConnections=4; dvt-check@.service runs
`dvt-reaper --check` on the connection (stdin and stdout), RuntimeMaxSec=5. Text cells; portable."""
import os
import unittest

from tests.hetzner.support import REPO

CONFIG = os.path.join(REPO, 'linux-docker', 'config')


def unit(name):
    """{section: [(key, value)]} of a unit file"""
    out, sec = {}, None
    with open(os.path.join(CONFIG, name)) as f:
        for line in f.read().splitlines():
            if not line or line.startswith('#'):
                continue
            if line.startswith('['):
                sec = line.strip('[]')
                out.setdefault(sec, [])
                continue
            k, v = line.split('=', 1)
            out[sec].append((k, v))
    return out


def has(u, sec, key, value):
    return (key, value) in u.get(sec, [])


class Units(unittest.TestCase):
    def test_the_timer_runs_the_pass_every_minute(self):
        u = unit('dvt-reaper.timer')
        self.assertTrue(has(u, 'Timer', 'OnUnitActiveSec', '1min'), u)
        self.assertTrue(has(u, 'Timer', 'OnBootSec', '1min'), u)
        self.assertTrue(has(u, 'Timer', 'Unit', 'dvt-reaper.service'), u)
        self.assertTrue(has(u, 'Install', 'WantedBy', 'timers.target'), u)

    def test_the_pass_is_a_oneshot_of_30_s_at_most(self):
        u = unit('dvt-reaper.service')
        self.assertTrue(has(u, 'Service', 'Type', 'oneshot'), u)
        self.assertTrue(has(u, 'Service', 'ExecStart', '/usr/bin/python3 -I /usr/local/sbin/dvt-reaper'), u)
        self.assertTrue(has(u, 'Service', 'TimeoutStartSec', '30s'), u)
        self.assertNotIn('User', dict(u['Service']))

    def test_the_check_socket(self):
        u = unit('dvt-check.socket')
        for k, v in (('ListenStream', '/run/dvt-check.sock'), ('SocketUser', 'root'), ('SocketGroup', '@RS_USER@'),
                     ('SocketMode', '0660'), ('Accept', 'yes'), ('MaxConnections', '4')):
            self.assertTrue(has(u, 'Socket', k, v), (k, v, u))
        self.assertTrue(has(u, 'Install', 'WantedBy', 'sockets.target'), u)

    def test_the_check_service_runs_on_the_connection_for_5_s_at_most(self):
        u = unit('dvt-check@.service')
        for k, v in (('ExecStart', '/usr/bin/python3 -I /usr/local/sbin/dvt-reaper --check'), ('StandardInput', 'socket'),
                     ('StandardOutput', 'socket'), ('StandardError', 'journal'), ('RuntimeMaxSec', '5')):
            self.assertTrue(has(u, 'Service', k, v), (k, v, u))
        self.assertNotIn('User', dict(u['Service']))

    def test_a_check_that_ended_badly_leaves_no_unit_loaded(self):
        """each connection is its own instance: one killed at 5 s, or refused, would stay loaded as failed"""
        u = unit('dvt-check@.service')
        self.assertTrue(has(u, 'Unit', 'CollectMode', 'inactive-or-failed'), u)



class NoShebang(unittest.TestCase):
    def test_the_python_programs_of_linux_docker_have_no_shebang_and_are_not_executable(self):
        """release-check's syntax rule parses any other #! script with sh -n (tools/release-check, syntax): the
        python3 programs of linux-docker/ follow tools/run-tests, a comment first and run as `python3 -I FILE`; not
        executable, so no one runs one as sh."""
        for rel in ('sbin/dvt-reaper', 'bin/budget-check', 'setup/d81-root'):
            p = os.path.join(REPO, 'linux-docker', rel)
            with open(p) as f:
                first = f.readline()
            self.assertTrue(first.startswith('# ') and not first.startswith('#!'), (rel, first))
            self.assertEqual(os.stat(p).st_mode & 0o111, 0, rel)


if __name__ == '__main__':
    unittest.main()
