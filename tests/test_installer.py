import re
import runpy
from subprocess import CompletedProcess
from unittest.mock import patch
import unittest
from pathlib import Path


INSTALLER = Path(__file__).resolve().parents[1] / "scripts" / "install-core.sh"


class InstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = INSTALLER.read_text(encoding="utf-8")

    def test_installer_does_not_create_a_vpn_customer(self):
        self.assertNotIn("First VPN customer", self.source)
        self.assertIn('app.py bootstrap', self.source)
        self.assertIn('add VPN customers there', self.source)

    def test_sandbox_allows_privileged_helper_metadata_writes(self):
        panel = self.source.split('cat > /etc/systemd/system/ocserv-panel.service <<UNIT', 1)[1].split('\nUNIT', 1)[0]
        match = re.search(r"^ReadWritePaths=(.*)$", panel, re.MULTILINE)
        self.assertIsNotNone(match)
        writable = set(match.group(1).split())
        self.assertTrue({"/var/lib/ocserv-panel", "/etc/ocserv", "/etc/ocserv-panel", "/run"}.issubset(writable))

    def test_installer_aligns_vpn_auth_and_certificate_with_panel(self):
        self.assertIn('plain[passwd=/etc/ocserv/ocpasswd]', self.source)
        self.assertIn('fullchain.pem', self.source)
        self.assertIn('privkey.pem', self.source)
        self.assertIn('/etc/ocserv-panel/vpn-domain', self.source)

    def test_existing_server_is_migrated_to_full_tunnel(self):
        self.assertIn("lines.append('route = default')", self.source)
        self.assertIn('max-same-clients|route)', self.source)
        self.assertIn("['ocserv_configuration']", self.source)

    def test_preflight_detects_a_second_listener_even_with_allowed_ocserv(self):
        check = runpy.run_path(str(INSTALLER.with_name('install-preflight.py')))['check_port']
        listeners = 'LISTEN *:443 users:(("ocserv",pid=10,fd=1))'
        with patch('subprocess.run', return_value=CompletedProcess([], 0, stdout=listeners)) as run:
            check(443, 'tcp', owner='ocserv')
            run.return_value.stdout += '\nLISTEN [::]:443 users:(("nginx",pid=11,fd=1))'
            with self.assertRaisesRegex(ValueError, 'nginx'):
                check(443, 'tcp', owner='ocserv')
            run.return_value.stdout = 'UNCONN *:443'
            with self.assertRaisesRegex(ValueError, '443/UDP'):
                check(443, 'udp', owner='ocserv')

    def test_preflight_precedes_package_changes_and_preserves_panel_update_path(self):
        check = self.source.index('  check_panel\n')
        source_check = self.source.index('"$PREFLIGHT" panel-source')
        self.assertLess(self.source.index('install-preflight.py'), source_check)
        self.assertLess(source_check, self.source.index('apt-get'))
        end_of_upgrade = self.source.index('Existing panel updated.')
        self.assertLess(end_of_upgrade, check)
        self.assertLess(check, self.source.index('  apt-get ', end_of_upgrade))
        upgrade = self.source[:end_of_upgrade]
        self.assertLess(upgrade.index('if ! /usr/bin/python3 -I "$APP_SRC/update_panel.py" --check-crypto'),
                        upgrade.index('apt-get'))
        self.assertLess(upgrade.index('apt-get'), upgrade.rindex('--check-crypto'))
        self.assertLess(upgrade.rindex('--check-crypto'), upgrade.index('--local "$APP_SRC"'))

    def test_nat_uses_the_configured_vpn_pool(self):
        rules = INSTALLER.with_name("ocserv-nat").read_text(encoding="utf-8")
        self.assertIn('IPv4Network(network if', rules)
        self.assertIn('-s "$VPN_SUBNET" -o "$WAN_IF"', rules)
        self.assertIn('--clamp-mss-to-pmtu', rules)
        self.assertIn('systemctl restart ocserv-nat.service', self.source)


if __name__ == "__main__":
    unittest.main()
