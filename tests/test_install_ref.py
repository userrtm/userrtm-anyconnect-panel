"""Test the actual shell downloader with only the EUID check and network substituted."""
import pytest

from test_ac30_g6_source import SHA, bootstrap


@pytest.mark.parametrize('ref,ending,success', [
    ('v1.8.31', '/tar.gz/' + SHA, True),
    ('v1.8.30', '/tar.gz/' + SHA, False),
    ('f'*40, '/tar.gz/' + 'f'*40, True),
    ('main', '/tar.gz/' + SHA, True),
    ('../main', None, False),
])
def test_installer_refs(tmp_path, ref, ending, success):
    result, calls = bootstrap(tmp_path, ref)
    assert (result.returncode == 0) is success, result
    assert (tmp_path/'installed').exists() is success
    if success:
        assert (tmp_path/'installed').read_text() == '--panel ' + SHA
    if ending is not None:
        assert calls[-1].endswith(ending)
        if ref != SHA:
            name = 'heads/main' if ref == 'main' else 'tags/' + ref
            assert calls[0].endswith('/git/ref/' + name)
    else:
        assert not calls
