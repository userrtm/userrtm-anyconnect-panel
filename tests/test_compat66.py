"""Check the optional OneConnect build without a daemon or network."""
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import pytest


ROOT = Path(__file__).resolve().parents[1]
BUILD = (ROOT / 'scripts/prepare-ocserv-161.sh').read_text()
PATCH = BUILD.split("<<'ONECONNECT'\n", 1)[1].split('\nONECONNECT\n', 1)[0]
SANDBOX = BUILD.split("<<'BUILD'\n", 1)[1].split('\nBUILD\n', 1)[0]
UNPACK = SANDBOX.split('cd "$HOME"\n', 1)[1].split('if [[ $1 ==', 1)[0]
PACK = SANDBOX.split('cd "/tmp/stage$1"\n', 1)[1]


@pytest.mark.parametrize('bad_entry', [None, 'other/file', 'ocserv-1.6.1/../../outside', 'symlink'])
def test_sandbox_source_stream(tmp_path, bad_entry):
    source = io.BytesIO()
    with tarfile.open(fileobj=source, mode='w:xz') as archive:
        archive.addfile(tarfile.TarInfo('ocserv-1.6.1/meson.build'))
        if bad_entry == 'symlink':
            link = tarfile.TarInfo('ocserv-1.6.1/link')
            link.type = tarfile.SYMTYPE
            link.linkname = '../../outside'
            archive.addfile(link)
        elif bad_entry:
            archive.addfile(tarfile.TarInfo(bad_entry))
    result = subprocess.run(['bash', '-euc', UNPACK], cwd=tmp_path, input=source.getvalue(),
                            capture_output=True)
    if bad_entry:
        assert result.returncode != 0
        assert not (tmp_path / 'src/ocserv-1.6.1/link').is_symlink()
        assert not (tmp_path / 'outside').exists()
    else:
        assert result.returncode == 0, result.stderr
        assert (tmp_path / 'src/ocserv-1.6.1/meson.build').is_file()


def test_sandbox_output_stream(tmp_path):
    names = ['bin/occtl', 'bin/ocpasswd', 'sbin/ocserv', 'sbin/ocserv-worker', 'libexec/ocserv-fw']
    for name in names + ['sbin/extra', 'etc/ocserv.conf']:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'fixture')
    stream = subprocess.check_output(['bash', '-euc', PACK], cwd=tmp_path)
    with tarfile.open(fileobj=io.BytesIO(stream), mode='r:') as archive:
        assert archive.getnames() == names
        assert all(archive.extractfile(name).read() == b'fixture' for name in names)
    (tmp_path / names[0]).unlink()
    assert subprocess.run(['bash', '-euc', PACK], cwd=tmp_path, capture_output=True).returncode != 0


@pytest.mark.parametrize('arguments,variant', [
    ([], ''), (['--verify'], ''), (['--oneconnect'], '-oneconnect'),
    (['--oneconnect', '--verify'], '-oneconnect'),
    (['--oneconnect', '--source', __file__], '-oneconnect'),
])
def test_staging_prefix(arguments, variant):
    parser = BUILD.split('[[ $EUID == 0 ]]', 1)[0] + 'printf "%s" "$prefix"'
    prefix = subprocess.check_output(['bash', '-c', parser, 'test', *arguments], text=True)
    assert prefix == '/opt/userrtm-ocserv/1.6.1' + variant
    assert BUILD.index('sha256sum --strict -c') < BUILD.index("<<'BUILD'") < BUILD.index(PATCH)


def test_unknown_source_is_untouched(tmp_path):
    (tmp_path / 'src').mkdir()
    path = tmp_path / 'src/worker-auth.c'
    path.write_text('int get_auth_handler2(worker_st *ws,')
    result = subprocess.run([sys.executable, '-I', '-'], cwd=tmp_path, text=True,
                            input=PATCH, capture_output=True)
    assert result.returncode != 0 and 'worker-auth.c' in result.stderr
    assert path.read_text() == 'int get_auth_handler2(worker_st *ws,'


@pytest.mark.skipif(not shutil.which('cc'), reason='C compiler needed')
def test_compiled_selector_only_applies_to_oneconnect_plain(tmp_path):
    # Compile the exact selector from the build. The five-ingress suite
    # additionally runs the entire authentication flow with real workers.
    selector = PATCH.split("selector = r'''", 1)[1].split("'''", 1)[0]
    source = r'''
#include <assert.h>
#include <stddef.h>
#include <strings.h>
#define AUTH_TYPE_USERNAME_PASS (1 << 0)
#define AUTH_TYPE_PAM (1 << 1 | AUTH_TYPE_USERNAME_PASS)
#define AUTH_TYPE_PLAIN (1 << 2 | AUTH_TYPE_USERNAME_PASS)
#define AUTH_TYPE_CERTIFICATE (1 << 3)
#define AUTH_TYPE_OIDC (1 << 7)
typedef struct { int type; } auth_st;
typedef struct { struct { const char *user_agent; } req; auth_st *selected_auth; } worker_st;
''' + selector + r'''
int main(void)
{
    auth_st auth = { AUTH_TYPE_PLAIN };
    worker_st ws = { { "Clavister OneConnect VPN/3.6.5 (iOS)" }, &auth };
    assert(oneconnect_split_form(&ws));
    ws.req.user_agent = "Clavister OneConnect VPN";
    assert(oneconnect_split_form(&ws));
    ws.req.user_agent = "Clavister OneConnect VPNextra";
    assert(!oneconnect_split_form(&ws));
    ws.req.user_agent = "Cisco AnyConnect VPN Agent for Apple iOS";
    assert(!oneconnect_split_form(&ws));
    ws.req.user_agent = "OpenConnect VPN Agent";
    assert(!oneconnect_split_form(&ws));
    ws.req.user_agent = "";
    assert(!oneconnect_split_form(&ws));
    ws.req.user_agent = "clavister OneConnect/3.6.5";
    assert(oneconnect_split_form(&ws));
    auth.type = AUTH_TYPE_PAM;
    assert(!oneconnect_split_form(&ws));
    auth.type = AUTH_TYPE_OIDC;
    assert(!oneconnect_split_form(&ws));
    auth.type = AUTH_TYPE_PLAIN | AUTH_TYPE_CERTIFICATE;
    assert(!oneconnect_split_form(&ws));
    ws.selected_auth = NULL;
    assert(!oneconnect_split_form(&ws));
    return 0;
}
'''
    executable = tmp_path / 'selector'
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-O3', '-x', 'c', '-', '-o', executable],
                   text=True, input=source, check=True)
    subprocess.run([executable], check=True)
    assert b'Clavister OneConnect/' in executable.read_bytes()
