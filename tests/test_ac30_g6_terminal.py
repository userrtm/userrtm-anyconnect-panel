"""Private menu lab. Synthetic certificates and accounts, no real system services."""
import json
import os
import pty
import shutil
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
VPN, OLD, SUB = 'vpn.example.test', 'old.example.test', 'sub.example.test'


class Terminal(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = self.home = Path(temp.name)
        self.trace = home / 'trace'
        self.trace.touch()
        self.token = home / 'api-token'
        self.token.write_text('a' * 64 + '\n')
        (home / 'vpn-domain').write_text(VPN)
        (home / 'ocserv-panel.service').write_text('ExecStart=gunicorn --bind 0.0.0.0:8443 app:app\n')
        (home / 'network.json').write_text(json.dumps({
            'subscription_base_url': 'https://name:hidden@sub.example.test:8443/private?key=hidden'}))
        # Never run the real helper, updater commands, Certbot, occtl or systemctl.
        helper = home / 'ocserv-panel-helper'
        helper.write_text("""#!/bin/bash
if [[ $1 == --acme-email ]]; then echo test@example.test; exit; fi
cat >/dev/null
echo 'save' >>trace
if [[ $(grep -c ^save trace) == 1 ]]; then
  echo "{\\"ok\\":false,\\"error\\":\\"$ERROR\\"}"
  exit 1
fi
echo '{"ok":true,"data":{"message":"saved"}}'
""")
        helper.chmod(0o700)
        (home / 'update_panel.py').write_text("""
import os, sys
from pathlib import Path
assert sys.argv[1:] == ['--renew-certificate', 'vpn.example.test']
assert Path(os.environ['RENEWED_LINEAGE']) == Path.cwd() / 'vpn.example.test'
with open('trace', 'a') as f:
    print('renew', file=f)
sys.exit(int(os.environ.get('RENEW_FAIL', '0')))
""")
        self.script = (ROOT / 'scripts/any-menu.sh').read_text().split('uninstall_panel()')[0]
        self.script = self.script.replace('if [[ $EUID -ne 0 ]]', 'if false')
        for prefix in ('/etc/ocserv-panel', '/etc/systemd/system', '/var/lib/ocserv-panel',
                       '/etc/letsencrypt/live', '/usr/local/sbin', '/opt/ocserv-panel',
                       '/etc/letsencrypt/renewal-hooks/deploy'):
            self.script = self.script.replace(prefix, str(home))
        self.script += """
systemctl() { echo "systemctl $*" >>trace; echo active; }
ss() { return 0; }
chown() { return "${CHOWN_FAIL:-0}"; }
install() { :; }
certbot() {
  echo "certbot $*" >>trace
  [[ -z ${CERTBOT_FAIL:-} ]] || return 1
  cp expanded/fullchain.pem vpn.example.test/
  [[ -n ${BAD_KEY:-} ]] || cp expanded/privkey.pem vpn.example.test/
}
"""
        for name, body in [('occtl', 'echo occtl >>trace; echo "$SESSIONS"; exit "${OCCTL_FAIL:-0}"'),
                           ('ocserv-panel-sync-cert', 'echo direct-sync >>trace')]:
            path = home / name
            path.write_text('#!/bin/bash\n' + body + '\n')
            path.chmod(0o700)

    def certs(self):
        for folder, names in [(VPN, (VPN, OLD)), ('expanded', (VPN, OLD, SUB))]:
            directory = self.home / folder
            directory.mkdir()
            subprocess.run(['openssl', 'req', '-new', '-x509', '-newkey', 'ec',
                            '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-nodes', '-days', '1',
                            '-keyout', 'privkey.pem', '-out', 'fullchain.pem', '-subj', f'/CN={VPN}',
                            '-addext', 'subjectAltName=' + ','.join('DNS:' + n for n in names)],
                           check=True, capture_output=True, cwd=directory)
        shutil.copytree(self.home / VPN, self.home / 'tls')
        (self.home / 'ca.pem').write_bytes((self.home / 'expanded/fullchain.pem').read_bytes())

    def call(self, operation, answers='', **env):
        script = self.home / 'test.sh'
        script.write_text(self.script + '\n' + operation + '\n')
        return subprocess.run(['bash', str(script)], input=answers, capture_output=True,
                              cwd=self.home, text=True, timeout=8,
                              env=dict(PATH=str(self.home) + ':/usr/sbin:/usr/bin:/bin',
                                       SSL_CERT_FILE=str(self.home / 'ca.pem'), SESSIONS='[]',
                                       ERROR='Could not verify this subscription URL. Use a valid HTTPS certificate.') | env)

    def test_hide_and_rotate(self):
        self.assertNotIn(self.token.read_text().strip(), self.call('show_api_token', 'SHOW\n').stdout)
        r = self.call('rotate_api_token', 'ROTATE\n')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotEqual(self.token.read_text().strip(), 'a' * 64)
        self.assertEqual(self.token.stat().st_mode & 0o777, 0o640)
        self.assertNotIn(self.token.read_text().strip(), r.stdout + r.stderr)

    def test_reveal_requires_explicit_tty_confirmation(self):
        script = self.home / 'test.sh'
        script.write_text(self.script + '\nshow_api_token\n')
        for answer in ['\n', 'SHOW\n']:
            with self.subTest(answer=answer):
                master, slave = pty.openpty()
                try:
                    with subprocess.Popen(['bash', str(script)], cwd=self.home, stdin=slave,
                                          stdout=slave, stderr=slave) as proc:
                        os.write(master, answer.encode())
                        self.assertEqual(proc.wait(timeout=4), 0)
                        output = os.read(master, 8192).decode()
                    self.assertEqual(self.token.read_text().strip() in output, answer == 'SHOW\n')
                finally:
                    os.close(master)
                    os.close(slave)

    def test_ownership_failure_preserves_previous_token(self):
        old = self.token.read_bytes()
        result = self.call('rotate_api_token', 'ROTATE\n', CHOWN_FAIL='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.token.read_bytes(), old)

    def test_status_omits_private_link(self):
        status = self.call('show_status')
        self.assertNotIn('hidden', status.stdout)
        self.assertNotIn('/private', status.stdout)

    def expand(self, host=SUB, **env):
        return self.call(f'ensure_subscription_cert https://{host}:8443 || exit 1', **env)

    def test_busy_or_unreadable_session_inventory_blocks_expansion(self):
        self.certs()
        for state in [{'SESSIONS': '[{"State":"connected"}]'}, {'SESSIONS': 'invalid'},
                      {'SESSIONS': '{}'}, {'OCCTL_FAIL': '1'}]:
            with self.subTest(state=state):
                self.assertNotEqual(self.expand(**state).returncode, 0)
                self.assertNotIn('certbot', self.trace.read_text())
                self.assertNotIn('renew', self.trace.read_text())

    def test_expand_keeps_other_names_uses_managed_hook_once(self):
        self.certs()
        result = self.expand()
        self.assertEqual(result.returncode, 0, result.stderr)
        log = self.trace.read_text()
        self.assertIn('--no-directory-hooks', log)
        for name in (OLD, VPN, SUB):
            self.assertIn('-d ' + name, log)
        self.assertEqual(log.splitlines().count('renew'), 1)
        self.assertNotIn('restart', log)
        self.assertNotIn('direct-sync', log)

    def test_noop_existing_name(self):
        self.certs()
        self.assertEqual(self.expand(OLD).returncode, 0)
        self.assertNotIn('certbot', self.trace.read_text())
        self.assertNotIn('renew', self.trace.read_text())

    def test_failure_stops_before_activation(self):
        self.certs()
        for reason in ('CERTBOT_FAIL', 'BAD_KEY'):
            with self.subTest(reason=reason):
                self.assertNotEqual(self.expand(**{reason: '1'}).returncode, 0)
                self.assertNotIn('renew', self.trace.read_text())
                self.assertNotIn('restart', self.trace.read_text())

    def test_failed_activation_does_not_save_network_again(self):
        self.certs()
        self.call('save_network || true', f'{VPN}\n\n\n\n\nhttps://{SUB}:8443\ne\n', RENEW_FAIL='1')
        self.assertIn('renew', self.trace.read_text())
        self.assertEqual(self.trace.read_text().splitlines().count('save'), 1)

    def test_retry_after_interrupted_sync_does_not_repeat_acme(self):
        self.certs()
        self.assertNotEqual(self.expand(RENEW_FAIL='1').returncode, 0)
        self.trace.write_text('')
        self.assertEqual(self.expand().returncode, 0)
        self.assertIn('renew', self.trace.read_text())
        self.assertNotIn('certbot', self.trace.read_text())

    def test_only_managed_nginx_hook_reloads_after_success(self):
        self.certs()
        (self.home / 'restart-ocserv-services').write_text(
            '#!/bin/sh\nset -eu\n/usr/bin/python3 -I ' + str(self.home) +
            '/update_panel.py --renew-certificate ' + VPN +
            '\nif systemctl is-active --quiet nginx.service; then systemctl reload nginx.service; fi\n')
        self.assertEqual(self.expand().returncode, 0)
        self.assertIn('systemctl reload nginx.service', self.trace.read_text())
        self.assertNotIn('restart', self.trace.read_text())

    def test_subscription_save_retries_once_only_after_activation(self):
        self.certs()
        result = self.call('save_network || exit 1', f'{VPN}\n\n\n\n\nhttps://{SUB}:8443\ne\n')
        self.assertEqual(result.returncode, 0)
        self.assertIn('saved', result.stdout)
        self.assertEqual(self.trace.read_text().splitlines()[-2:], ['renew', 'save'])

    def test_unrelated_save_error_never_requests_cert(self):
        self.certs()
        self.call('save_network || true', f'{VPN}\n\n\n\n\nhttps://{SUB}:8443\ne\n',
                  ERROR='Choose a configured primary or backup VPN endpoint.')
        self.assertEqual(self.trace.read_text(), 'save\n')

    def test_four_languages(self):
        for i, lang in enumerate(('tr', 'en', 'ru', 'tk')):
            with self.subTest(lang=lang):
                self.assertEqual(self.call('say 0 1 2 3', LANG=lang).stdout, f'{i}\n')


if __name__ == '__main__':
    unittest.main()
