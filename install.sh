#!/usr/bin/env bash
set -Eeuo pipefail
umask 022

# Reject retired roles before downloads, package changes, or panel auto-detection.
for option in "$@"; do
  case "$option" in
    --adguard-*|--youtube-*)
      echo 'Özel DNS ajanı kurulumu kaldırıldı. Mevcut ayarlar korundu.' >&2
      exit 2
      ;;
  esac
done

REPO="userrtm/userrtm-anyconnect-panel"
BRANCH="${USERRTM_INSTALL_REF:-v1.8.100}"
[[ "$BRANCH" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "Invalid update branch."; exit 1; }

if [[ $EUID -ne 0 ]]; then
  echo "Run as root, then execute: bash <(curl -fsSL https://raw.githubusercontent.com/${REPO}/${BRANCH}/install.sh)"
  exit 1
fi

command -v curl >/dev/null 2>&1 || { echo "curl is required."; exit 1; }
case "${LC_ALL:-${LC_MESSAGES:-${LANG:-en}}}" in
  tr*) source_error="Kurulum kaynağı doğrulanamadı. Kurulum durduruldu."
       python_error="Kurulum için Python 3 gerekli." ;;
  tk*) source_error="Gurnama çeşmesi tassyklanmady. Gurnama togtadyldy."
       python_error="Gurnamak üçin Python 3 gerek." ;;
  ru*) source_error="Источник установки не подтверждён. Установка остановлена."
       python_error="Для установки нужен Python 3." ;;
  *)   source_error="Could not verify the installation source. Installation stopped."
       python_error="Python 3 is required for installation." ;;
esac
[[ -x /usr/bin/python3 ]] || { echo "$python_error" >&2; exit 1; }

TMP_DIR="$(mktemp -d -t ocserv-panel.XXXXXX)"
cleanup() { rm -rf "$TMP_DIR"; }
trap cleanup EXIT

# This must run before *any* downloaded Python or shell code. Use the same
# published tag + successful main workflow policy as update_panel.py, but
# resolve a specific release so an interrupted setup never follows latest.
echo "Downloading UserrTM AnyConnect panel installer..."
if ! USERRTM_INSTALL_COMMIT="$(/usr/bin/python3 -I - "$REPO" "$BRANCH" "$TMP_DIR" "${1:-}" <<'PY'
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tarfile

repo, ref, destination, role = sys.argv[1:]
root = Path(destination)
state = Path('/var/lib/userrtm-panel-install.state')
sha = re.compile('[0-9a-f]{40}')
tag = re.compile(r'v(?:0|[1-9][0-9]{0,3})(?:[.](?:0|[1-9][0-9]{0,3})){2}')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(url, limit):
    cmd = ['curl', '-q', '-fsSL', '--proto', '=https', '--max-redirs', '0',
           '--retry', '2', '--connect-timeout', '15', '--max-time', '60', url]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as request:
        data = request.stdout.read(limit + 1)
        if len(data) > limit:
            request.kill()
            raise ValueError('Response too large.')
        require(request.wait() == 0, 'Could not verify installation source.')
    return data


def api(path):
    body = json.loads(read(f'https://api.github.com/repos/{repo}/{path}', 1024 * 1024))
    require(isinstance(body, dict), 'Invalid repository metadata.')
    return body


def commit(name):
    result = api('git/ref/' + name)
    obj = result.get('object')
    require(result.get('ref') == 'refs/' + name and isinstance(obj, dict)
            and obj.get('type') == 'commit' and sha.fullmatch(obj.get('sha', '')), 'Invalid Git reference.')
    return obj['sha']


def resolve(requested):
    saved = None
    if os.path.lexists(state):
        meta = state.lstat()
        require(role in ('', '--panel') and stat.S_ISREG(meta.st_mode) and meta.st_uid == os.geteuid()
                and stat.S_IMODE(meta.st_mode) == 0o600 and meta.st_nlink == 1 and meta.st_size <= 1024,
                'Unsafe or conflicting panel checkpoint.')
        _, saved, _, _ = state.read_text().splitlines()
        require(tag.fullmatch('v' + saved), 'Invalid checkpoint release.')
        if tag.fullmatch(requested):
            requested = 'v' + saved
    if tag.fullmatch(requested):
        revision = commit('tags/' + requested)
    else:
        require(requested not in ('.', '..'), 'Invalid source reference.')
        revision = requested if sha.fullmatch(requested) else commit('heads/' + requested)
    version = read(f'https://raw.githubusercontent.com/{repo}/{revision}/VERSION', 32).decode('ascii').strip()
    name = 'v' + version
    require(tag.fullmatch(name) and (saved is None or version == saved), 'Invalid source version.')
    if not tag.fullmatch(requested):
        require(commit('tags/' + name) == revision, 'Unpublished source reference.')
    else:
        require(name == requested, 'Release version mismatch.')
    release = api('releases/tags/' + name)
    require(release.get('tag_name') == name and release.get('target_commitish') in (revision, 'main')
            and release.get('draft') is False and release.get('prerelease') is False
            and release.get('published_at'), 'Unpublished release.')
    workflow = 'tunnel-validation.yml'
    runs = api(f'actions/workflows/{workflow}/runs?branch=main&event=push&head_sha={revision}&per_page=1').get('workflow_runs')
    expected = dict(event='push', head_branch='main', head_sha=revision, status='completed', conclusion='success')
    path = '.github/workflows/' + workflow
    require(isinstance(runs, list) and runs and isinstance(runs[0], dict)
            and runs[0].get('path') in (path, path + '@main', path + '@refs/heads/main', path + '@' + revision)
            and all(runs[0].get(k) == v for k, v in expected.items()), 'Missing successful main workflow.')
    return version, revision


def extract(version, revision):
    # Compare every file to GitHub's tree for the tested commit. No tar paths,
    # links, devices, executable bits or ownership are applied blindly as root.
    manifest = api(f'git/trees/{revision}?recursive=1')
    require(manifest.get('truncated') is False and isinstance(manifest.get('tree'), list), 'Incomplete tree.')
    files = {f['path']: f for f in manifest['tree'] if f['type'] != 'tree'}
    require({'VERSION', 'scripts/install-core.sh'} <= files.keys(), 'Missing installer files.')
    archive = read(f'https://codeload.github.com/{repo}/tar.gz/{revision}', 8 * 1024 * 1024)
    with gzip.GzipFile(fileobj=io.BytesIO(archive)) as gz:
        content = gz.read(32 * 1024 * 1024 + 1)
        require(len(content) <= 32 * 1024 * 1024, 'Source archive too large.')
    with tarfile.open(fileobj=io.BytesIO(content), mode='r:') as tar:
        for index, entry in enumerate(tar):
            prefix, _, path = entry.name.partition('/')
            require(index < 2048 and prefix == repo.split('/')[1] + '-' + revision
                    and not path.startswith('/') and '..' not in path.split('/'), 'Invalid source path.')
            if entry.isdir():
                continue
            item = files.pop(path, None)
            require(item and item['type'] == 'blob' and item['mode'] in ('100644', '100755')
                    and entry.isreg() and not entry.issparse() and 0 <= entry.size == item['size'] <= 8 * 1024 * 1024,
                    'Unexpected source file.')
            data = tar.extractfile(entry).read()
            git_id = hashlib.sha1(f'blob {len(data)}\0'.encode() + data, usedforsecurity=False).hexdigest()
            require(git_id == item['sha'], 'Source file differs from tested commit.')
            out = root / path
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open('xb') as stream:
                stream.write(data)
            out.chmod(0o755 if item['mode'] == '100755' else 0o644)
    require(not files and (root / 'VERSION').read_text().strip() == version, 'Incomplete or mismatched release.')


try:
    version, revision = resolve(ref)
    extract(version, revision)
    print(revision)
except (ValueError, KeyError, TypeError, OSError, EOFError, tarfile.TarError) as error:
    sys.exit(str(error))
PY
)"; then
  echo "$source_error" >&2
  exit 1
fi
export USERRTM_INSTALL_COMMIT
bash "$TMP_DIR/scripts/install-core.sh" "$@"
