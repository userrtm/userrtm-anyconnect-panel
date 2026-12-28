"""Run preflight with machine-readable OS fields in a temporary root."""
import pytest

from test_panel_install78 import DOMAINS, lab


@pytest.mark.parametrize('series, arch, supported', [
    ('22.04', 'amd64', True), ('24.04', 'amd64', True), ('26.04', 'amd64', True),
    ('26.04', 'arm64', False), ('26.10', 'amd64', False),
])
def test_version_and_arch_before_changes(lab, series, arch, supported):
    (lab.root / 'etc/os-release').write_text(f'ID="ubuntu"\nVERSION_ID="{series}"\n')
    dpkg = lab.root / 'bin/dpkg'
    dpkg.write_text('#!/bin/bash\n[[ "$1" == --print-architecture ]] || exit 1\necho ' + arch + '\n')
    dpkg.chmod(0o755)
    result = lab.run(DOMAINS, 'apt', fresh=True)
    assert result.returncode == 31
    assert f'Ubuntu {series} / {arch}' in result.stdout
    assert ('outside the tested' in result.stderr) != supported


def test_derivative_is_not_reported_as_ubuntu(lab):
    (lab.root / 'etc/os-release').write_text('ID=other\nID_LIKE="ubuntu debian"\nVERSION_ID="24.04"\n')
    result = lab.run(DOMAINS, fresh=True)
    assert result.returncode == 1 and 'Ubuntu only' in result.stdout
    assert not lab.state.exists()
