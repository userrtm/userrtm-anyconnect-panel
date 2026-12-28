#!/usr/bin/env bash
# Stage a release next to the distro package. This never selects the running daemon.
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
unset CDPATH BASH_ENV ENV TAR_OPTIONS
umask 077
version=1.6.1
digest=a4d9952852e6db7b2607af9187d34ce5559a4bf21873826a876a1c71ba6fa2af
base=/opt/userrtm-ocserv
prefix=$base/$version
die() { printf 'HATA • %s\n' "$*" >&2; exit 1; }
usage() {
    cat <<'HELP'
sudo bash scripts/prepare-ocserv-161.sh
sudo bash scripts/prepare-ocserv-161.sh --source /tmp/ocserv-1.6.1.tar.xz
sudo bash scripts/prepare-ocserv-161.sh --verify
sudo bash scripts/prepare-ocserv-161.sh --oneconnect [--source DOSYA | --verify]
sudo bash scripts/prepare-ocserv-161.sh --sleep [--source DOSYA | --verify]
sudo bash scripts/prepare-ocserv-161.sh --mobile [--source DOSYA | --verify]
sudo bash scripts/prepare-ocserv-161.sh --mobile-recovery [--source DOSYA | --verify]
sudo bash scripts/prepare-ocserv-161.sh --mobile-adaptive [--source DOSYA | --verify]
bash scripts/prepare-ocserv-161.sh --dependencies

Ubuntu 22.04, 24.04 veya 26.04 (amd64) ve systemd gerekir. --dependencies paketleri listeler, kurmaz.
Derleme için güvenlik güncellemeleri uygulanmış Python 3 (tarfile.data_filter) gerekir.
Kaynak özeti doğrulanır. Derleme ağ bağlantısı olmayan geçici kullanıcıyla
yapılır. /opt/userrtm-ocserv/1.6.1 hazırlanır. Çalışan VPN değiştirilmez.
--oneconnect ayrı /opt/userrtm-ocserv/1.6.1-oneconnect dizinini kullanır.
--sleep, OneConnect ve #808 düzeltmelerini /opt/userrtm-ocserv/1.6.1-sleep dizininde birleştirir.
--mobile, uyku ve video için ayrı /opt/userrtm-ocserv/1.6.1-mobile dizinini kullanır.
--mobile-recovery, iOS için tek yönlü DTLS kesintilerinde TLS geçişini sınar.
--mobile-adaptive, ayrı bir iOS denemesinde büyük DTLS paketlerini de kontrol eder.
HELP
}
if [[ ${1:-} == --oneconnect ]]; then
    prefix=$base/$version-oneconnect
    shift
elif [[ ${1:-} == --sleep ]]; then
    prefix=$base/$version-sleep
    shift
elif [[ ${1:-} == --mobile ]]; then
    prefix=$base/$version-mobile
    shift
elif [[ ${1:-} == --mobile-recovery ]]; then
    prefix=$base/$version-mobile-recovery
    shift
elif [[ ${1:-} == --mobile-adaptive ]]; then
    prefix=$base/$version-mobile-adaptive
    shift
fi
case "${1:-}" in
    --help|-h) usage; exit 0 ;;
    --dependencies)
        cat <<'PACKAGES'
ca-certificates curl xz-utils python3 systemd util-linux build-essential meson ninja-build pkg-config
libgnutls28-dev libev-dev libreadline-dev libtasn1-bin libtasn1-6-dev libpam0g-dev
liblz4-dev libseccomp-dev libsystemd-dev libnl-route-3-dev libprotobuf-c-dev libtalloc-dev
protobuf-c-compiler gperf gnutls-bin libhttp-parser-dev nettle-dev libcrypt-dev ipcalc-ng gawk
PACKAGES
        exit 0 ;;
    --verify) [[ $# == 1 ]] || exit 2 ;;
    --source) [[ $# == 2 && -f $2 && ! -L $2 ]] || die 'Kaynak arşivini kontrol edin.' ;;
    '') [[ $# == 0 ]] || exit 2 ;;
    *) usage >&2; exit 2 ;;
esac
[[ $EUID == 0 ]] || die 'sudo ile çalıştırın.'
python3 -I - <<'PLATFORM'
import platform

release = platform.freedesktop_os_release()
if (release.get('ID') != 'ubuntu' or release.get('VERSION_ID') not in ('22.04', '24.04', '26.04')
        or platform.machine() != 'x86_64'):
    raise SystemExit('Ubuntu 22.04, 24.04 veya 26.04 (amd64) gerekir.')
PLATFORM
secure_dir() {
    [[ -d $1 && ! -L $1 && $(stat -c %u "$1") == 0 ]] &&
        (( (8#$(stat -c %a "$1") & 0022) == 0 )) || die "Güvensiz veya eksik dizin $1"
}

# Accept exactly five files from the build. Do not copy upstream configuration,
# service units or install hooks into any system path. Ignore archive metadata.
bundle() {
    python3 -I - "$@" <<'PY'
import hashlib
from pathlib import Path
import stat
import sys
import tarfile

root = Path(sys.argv[1])
files = ('bin/occtl', 'bin/ocpasswd', 'sbin/ocserv', 'sbin/ocserv-worker', 'libexec/ocserv-fw')
manifest = root / 'SHA256SUMS'
limit = 32 * 1024 * 1024

def require(ok, name):
    if not ok:
        raise SystemExit('Geçersiz derleme dosyası • ' + str(name))

if len(sys.argv) == 3:
    root.mkdir(mode=0o700)
    for dirname in ('bin', 'sbin', 'libexec'):
        (root / dirname).mkdir()
        (root / dirname).chmod(0o755)
    with tarfile.open(sys.argv[2], 'r:') as src:
        for member in src:
            name = member.name
            require(name in files and member.isreg() and 0 < member.size <= limit, name)
            with (root / name).open('xb') as out:
                out.write(src.extractfile(member).read())
            (root / name).chmod(0o755)
    root.chmod(0o755)

def check(path, kind, mode):
    info = path.lstat()
    require(kind(info.st_mode) and info.st_uid == 0 and stat.S_IMODE(info.st_mode) == mode, path)
    if kind is stat.S_ISREG:
        require(info.st_nlink == 1 and 0 < info.st_size <= limit, path)

for dirname in ('', 'bin', 'sbin', 'libexec'):
    check(root / dirname, stat.S_ISDIR, 0o755)
lines = []
for name in files:
    path = root / name
    check(path, stat.S_ISREG, 0o755)
    data = path.read_bytes()
    require(data.startswith(b'\x7fELF') or (name == 'libexec/ocserv-fw' and data.startswith(b'#!')), path)
    lines.append(hashlib.sha256(data).hexdigest() + '  ' + name + '\n')
if len(sys.argv) == 3:
    with manifest.open('x') as out:
        out.writelines(lines)
    manifest.chmod(0o644)
check(manifest, stat.S_ISREG, 0o644)
require(manifest.read_bytes() == ''.join(lines).encode(), manifest)
require(set(p.relative_to(root).as_posix() for p in root.rglob('*')) ==
        set(files) | {'bin', 'sbin', 'libexec', 'SHA256SUMS'}, root)
PY
}
verify() {
    local reported
    bundle "$1"
    if [[ $prefix == "$base/$version-oneconnect" || $prefix == "$base/$version-sleep" || $prefix == "$base/$version-mobile" || $prefix == "$base/$version-mobile-recovery" || $prefix == "$base/$version-mobile-adaptive" ]]; then
        grep -aFq 'Clavister OneConnect/' "$1/sbin/ocserv-worker" ||
            die 'OneConnect uyumluluk derlemesi bulunamadı.'
    fi
    if [[ $prefix == "$base/$version-sleep" || $prefix == "$base/$version-mobile" || $prefix == "$base/$version-mobile-recovery" || $prefix == "$base/$version-mobile-adaptive" ]]; then
        python3 -I - "$1/sbin/ocserv-worker" <<'CHECK808'
from pathlib import Path
import sys

worker = Path(sys.argv[1]).read_bytes()
if b'X-CSTP-TCP-Keepalive: false\r\n' not in worker or b'X-CSTP-TCP-Keepalive: true' in worker:
    raise SystemExit('ocserv-worker içinde #808 düzeltmesi doğrulanamadı.')
CHECK808
    fi
    if [[ $prefix == "$base/$version-mobile" || $prefix == "$base/$version-mobile-recovery" || $prefix == "$base/$version-mobile-adaptive" ]]; then
        grep -aFq 'mobile CSTP grace and DTLS fallback active' "$1/sbin/ocserv-worker" ||
            die 'Mobil oturum derlemesi bulunamadı.'
    fi
    if [[ $prefix == "$base/$version-mobile-recovery" || $prefix == "$base/$version-mobile-adaptive" ]]; then
        grep -aFq 'iOS DTLS downlink checks active' "$1/sbin/ocserv-worker" ||
            die 'iOS bağlantı denetimi bulunamadı.'
    fi
    if [[ $prefix == "$base/$version-mobile-adaptive" ]]; then
        grep -aFq 'iOS adaptive DTLS size checks active' "$1/sbin/ocserv-worker" ||
            die 'iOS paket boyutu denetimi bulunamadı.'
        grep -aFq 'iOS adaptive video checks v77' "$1/sbin/ocserv-worker" ||
            die 'iOS video denetimi bulunamadı.'
    fi
    reported=$("$1/sbin/ocserv" --version 2>&1) || die 'ocserv çalıştırılamadı.'
    grep -Eq '^OpenConnect VPN Server 1\.6\.1([[:space:]]|$)' <<<"$reported" || die 'Beklenmeyen ocserv sürümü.'
}
secure_dir /opt
if [[ ! -e $base && ! -L $base && ${1:-} != --verify ]]; then
    mkdir -m 755 "$base"
fi
secure_dir "$base"
exec 9<"$base"
flock -n 9 || die 'Başka bir derleme devam ediyor.'
if [[ -e $prefix || -L $prefix || ${1:-} == --verify ]]; then
    secure_dir "$prefix"
    verify "$prefix"
    echo "Doğrulandı • $prefix"
    exit 0
fi
for tool in systemd-run meson ninja pkg-config gcc make python3 sha256sum; do
    command -v "$tool" >/dev/null || die "$tool eksik. --dependencies listesini kontrol edin."
done
# Jammy's original Python lacks the safe extraction filter. Prebuilt bundle
# verification never extracts source, so only gate a new source build.
python3 -I -c 'import tarfile, sys; sys.exit(not callable(getattr(tarfile, "data_filter", None)))' ||
    die 'Güvenli kaynak açma desteği eksik. Ubuntu güvenlik güncellemelerini ve Python 3 güncellemelerini kurun.'
[[ -d /run/systemd/system ]] || die 'Çalışan bir systemd gerekli.'
pkg-config --exists libsystemd libseccomp && [[ -f /usr/include/security/pam_appl.h ]] ||
    die 'libsystemd-dev, libseccomp-dev ve libpam0g-dev gereklidir.'
work=$(mktemp -d "$base/.build.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
source_file=$work/source.tar.xz
if [[ ${1:-} == --source ]]; then
    cp -- "$2" "$source_file"
else
    fetch() {
        curl -q --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 15 --max-time 180 \
            -fsSL "$1" -o "$source_file"
    }
    fetch "https://www.infradead.org/ocserv/download/ocserv-$version.tar.xz" ||
        fetch "https://archive.ubuntu.com/ubuntu/pool/universe/o/ocserv/ocserv_${version}.orig.tar.xz" ||
        fetch "https://distfiles.alpinelinux.org/distfiles/edge/ocserv-$version.tar.xz"
fi
printf '%s  %s\n' "$digest" "$source_file" | sha256sum --strict -c - || die 'Kaynak özeti uyuşmuyor.'

# Only stdin and stdout cross the sandbox. The compiler has neither root access
# nor a writable path to the live installation. The entire transient unit must
# exit successfully before the fixed list of binaries is accepted.
builder=$(cat <<'BUILD'
set -euo pipefail
[[ $EUID -ne 0 ]]
umask 022
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
export HOME=/tmp/build
mkdir "$HOME"
cd "$HOME"
# Keep archive I/O inside the sandbox without relying on the system tar
# executable or relaxing its syscall restrictions on newer Ubuntu versions.
python3 -I -c '
import sys, tarfile
from pathlib import Path

licenses = []
def source_filter(member, destination):
    root = "ocserv-1.6.1"
    if (member.name != root and not member.name.startswith(root + "/")) or (
            member.name == root and not member.isdir()) or ".." in member.name.split("/"):
        raise SystemExit("Beklenmeyen ocserv kaynak dizini.")
    # Python 3.10 on Jammy interprets the upstream CCAN relative
    # license links from the wrong base. Never extract a link. Materialize
    # these license texts from the regular files in the verified source.
    parts = member.name.split("/")
    if (member.issym() and len(parts) == 5 and parts[1:3] == ["src", "ccan"]
            and parts[3].isidentifier() and parts[4] == "LICENSE"
            and member.linkname in ("../licenses/CC0", "../licenses/LGPL-2.1", "../licenses/BSD-MIT")):
        licenses.append((parts[3], member.linkname.rsplit("/", 1)[1]))
        return None
    if not (member.isdir() or member.isreg()):
        raise SystemExit("Beklenmeyen ocserv kaynak dosyası.")
    return tarfile.data_filter(member, destination)

with tarfile.open(fileobj=sys.stdin.buffer, mode="r|xz") as archive:
    archive.extractall("src", filter=source_filter)
ccan = Path("src/ocserv-1.6.1/src/ccan")
for component, license_name in licenses:
    with (ccan / component / "LICENSE").open("xb") as out:
        out.write((ccan / "licenses" / license_name).read_bytes())
'
cd src/ocserv-1.6.1
test -f meson.build
if [[ $1 == /opt/userrtm-ocserv/1.6.1-oneconnect || $1 == /opt/userrtm-ocserv/1.6.1-sleep || $1 == /opt/userrtm-ocserv/1.6.1-mobile || $1 == /opt/userrtm-ocserv/1.6.1-mobile-recovery || $1 == /opt/userrtm-ocserv/1.6.1-mobile-adaptive ]]; then
    # Restrict the old two-form exchange to OneConnect using plain auth.
    # Keep upstream sec-mod, cookie, password and retry handling intact.
    python3 -I - <<'ONECONNECT'
import hashlib
from pathlib import Path

source = Path('src/worker-auth.c')
data = source.read_bytes()
if hashlib.sha256(data).hexdigest() != 'f80f13d047876f5cbd9110fb933a83ed45e7a2706478999b0dea8bc277a67217':
    raise SystemExit('Beklenmeyen ocserv 1.6.1 worker-auth.c')
code = data.decode()

def replace(old, new, count=1):
    global code
    if code.count(old) != count:
        raise SystemExit('OneConnect değişikliği kaynakla eşleşmedi.')
    code = code.replace(old, new)

selector = r'''static int oneconnect_split_form(const worker_st *ws)
{
	const char *ua = ws->req.user_agent;
	static const char vpn[] = "Clavister OneConnect VPN";
	static const char short_name[] = "Clavister OneConnect/";
	const size_t len = sizeof(vpn) - 1;

	if (ws->selected_auth == NULL ||
	    ws->selected_auth->type != (AUTH_TYPE_PLAIN | AUTH_TYPE_USERNAME_PASS))
		return 0;
	return (strncasecmp(ua, vpn, len) == 0 &&
		(ua[len] == '\0' || ua[len] == '/' || ua[len] == ' ')) ||
	       strncasecmp(ua, short_name, sizeof(short_name) - 1) == 0;
}

'''
declaration = 'int get_auth_handler2(worker_st *ws,'
replace(declaration, selector + declaration)
# cstp_puts uses sizeof on its argument. Both calls must pass literals.
header = r'ret = cstp_puts(ws, "Content-Type: text/xml; charset=utf-8\r\n");'
replace(header, r'''if (oneconnect_split_form(ws))
		ret = cstp_puts(ws, "Content-Type: text/xml\r\n");
	else
		''' + header, count=2)
replace('pmsg = "Please enter your username and password.";',
        '''pmsg = oneconnect_split_form(ws) ? "Please enter your username." :
				"Please enter your username and password.";''')
field = '''			ret = str_append_str(&str,
					     OC_LOGIN_FORM_INPUT_PASSWORD);
			if (ret < 0) {
				ret = -1;
				goto cleanup;
			}'''
replace(field + '\n\t\t}', '''			if (!oneconnect_split_form(ws)) {
				ret = str_append_str(&str, OC_LOGIN_FORM_INPUT_PASSWORD);
				if (ret < 0) {
					ret = -1;
					goto cleanup;
				}
			}
		}''')
# Let the existing S_AUTH_REQ form send the password challenge to the
# client instead of parsing a password from the username-only request.
replace('if (username != NULL) {',
        'if (username != NULL && !oneconnect_split_form(ws)) {')
source.write_bytes(code.encode())
ONECONNECT
fi
if [[ $1 == /opt/userrtm-ocserv/1.6.1-sleep || $1 == /opt/userrtm-ocserv/1.6.1-mobile || $1 == /opt/userrtm-ocserv/1.6.1-mobile-recovery || $1 == /opt/userrtm-ocserv/1.6.1-mobile-adaptive ]]; then
    # Backport the functional change from ocserv #808, upstream commit
    # 113d1e1fdb8ea61d8dcd7c64db50f89d7069d002. Do not change DPD or CSTP keepalive timers.
    python3 -I - <<'SLEEP808'
import hashlib
from pathlib import Path

auth = Path('src/worker-auth.c').read_bytes()
if hashlib.sha256(auth).hexdigest() != '8c3146d02c940c25c98f1d6efe207cb7d3276883c12b6749e51618e7f12879d7':
    raise SystemExit('OneConnect parola düzeltmesi doğrulanamadı.')
source = Path('src/worker-vpn.c')
data = source.read_bytes()
if hashlib.sha256(data).hexdigest() != '82d671b4e914824c572a158a0df7eddc89f602cfb386addd0171e3038a9903a3':
    raise SystemExit('Beklenmeyen ocserv 1.6.1 worker-vpn.c')
updated = data.replace(b'X-CSTP-TCP-Keepalive: true', b'X-CSTP-TCP-Keepalive: false', 1)
if hashlib.sha256(updated).hexdigest() != 'b78ca07cf0cefed8354902e489a70c9f7e2771e442808a8ef675609d1db08d2e':
    raise SystemExit('#808 değişikliği doğrulanamadı.')
source.write_bytes(updated)
SLEEP808
fi
if [[ $1 == /opt/userrtm-ocserv/1.6.1-mobile || $1 == /opt/userrtm-ocserv/1.6.1-mobile-recovery || $1 == /opt/userrtm-ocserv/1.6.1-mobile-adaptive ]]; then
    python3 -I - <<'MOBILE68'
import hashlib
from pathlib import Path

source = Path('src/worker-vpn.c')
data = source.read_bytes()
if hashlib.sha256(data).hexdigest() != 'b78ca07cf0cefed8354902e489a70c9f7e2771e442808a8ef675609d1db08d2e':
    raise SystemExit('Beklenmeyen #808 tabanı.')
code = data.decode()

def replace(old, new):
    global code
    if code.count(old) != 1:
        raise SystemExit('Mobil oturum değişikliği kaynakla eşleşmedi.')
    code = code.replace(old, new)

# One VPN connection per worker. Do not mark the client as iOS for any
# authentication, route, IPv6 or device-limit decision. CONNECT is authoritative.
policy = r'''/* Mobile transport, one authenticated tunnel in this worker. */
static bool mobile_link;
static time_t mobile_last_probe;

static bool mobile_client(bool ios, const char *platform, const char *ua)
{
	static const char vpn[] = "Clavister OneConnect VPN";
	static const char short_name[] = "Clavister OneConnect/";
	const size_t n = sizeof(vpn) - 1;

	if (ios)
		return true;
	if (platform[0] != '\0')
		return false;
	return (strncasecmp(ua, vpn, n) == 0 &&
		(ua[n] == '\0' || ua[n] == '/' || ua[n] == ' ')) ||
	       strncasecmp(ua, short_name, sizeof(short_name) - 1) == 0;
}

/* Probe the control path before the original timeout. Only the server's
 * application-level grace changes. Never fabricate replies or advance the
 * last-receive timestamp. Socket errors and explicit timeouts still apply. */
static bool mobile_timing(unsigned int dpd)
{
	return mobile_link && (dpd == 90 || dpd == 300);
}

static bool control_probe_due(time_t now, time_t last, unsigned int dpd)
{
	if (!mobile_timing(dpd))
		return dpd > 0 && now - last > DPD_TRIES * dpd;
	return now - last >= 60 && now - mobile_last_probe >= 60;
}

static unsigned int control_deadline(unsigned int dpd)
{
	return mobile_timing(dpd) ? 3600U : DPD_MAX_TRIES * dpd;
}

static unsigned int downlink_timeout(unsigned int configured)
{
	return mobile_link && configured == 25 ? 4 : configured;
}

'''
replace('static int terminate;', policy + 'static int terminate;')
replace('/* Connected. Turn of the alarm */', '''mobile_link = mobile_client(req->is_ios, req->devplatform, req->user_agent);
	mobile_last_probe = 0;
	if (mobile_link)
		oclog(ws, LOG_DEBUG, "mobile CSTP grace and DTLS fallback active");

	/* Connected. Turn of the alarm */''')
replace('if (dpd > 0 && now - ws->last_msg_tcp > DPD_TRIES * dpd) {',
        '''if (control_probe_due(now, ws->last_msg_tcp, dpd)) {
		if (mobile_timing(dpd))
			mobile_last_probe = now;''')
replace('if (now - ws->last_msg_tcp > DPD_MAX_TRIES * dpd) {',
        'if (now - ws->last_msg_tcp > control_deadline(dpd)) {')
replace('ws->udp_recv_time + WSRCONFIG(ws)->switch_to_tcp_timeout)',
        'ws->udp_recv_time + downlink_timeout(WSRCONFIG(ws)->switch_to_tcp_timeout))')
updated = code.encode()
if hashlib.sha256(updated).hexdigest() != '3416f4c794f7b76a1183b918d96a6ef887b91403ddf856dc078b3c24806eacb8':
    raise SystemExit('Mobil oturum düzeltmesi doğrulanamadı.')
source.write_bytes(updated)
MOBILE68
fi
if [[ $1 == /opt/userrtm-ocserv/1.6.1-mobile-recovery || $1 == /opt/userrtm-ocserv/1.6.1-mobile-adaptive ]]; then
    python3 -I - <<'DOWNLINK72'
import hashlib
from pathlib import Path

source = Path('src/worker-vpn.c')
data = source.read_bytes()
if hashlib.sha256(data).hexdigest() != '3416f4c794f7b76a1183b918d96a6ef887b91403ddf856dc078b3c24806eacb8':
    raise SystemExit('Beklenmeyen mobil oturum sürümü.')
code = data.decode()

def replace(old, new):
    global code
    if code.count(old) != 1:
        raise SystemExit('iOS bağlantı denetimi kaynakla eşleşmedi.')
    code = code.replace(old, new)

policy = r'''/* Per authenticated worker. Receiving upload traffic does not prove that
 * the current UDP route can carry data back to a sleeping phone. */
static struct {
	bool enabled, waiting, fallback;
	time_t confirmed, sent;
} ios_path;

static void ios_reset(time_t now)
{
	ios_path.confirmed = ios_path.sent = now;
	ios_path.waiting = ios_path.fallback = false;
}

static void ios_reply(time_t now, unsigned int type)
{
	if (ios_path.waiting && type == AC_PKT_DPD_RESP &&
	    now >= ios_path.sent && now - ios_path.sent <= 4) {
		ios_path.confirmed = now;
		ios_path.waiting = ios_path.fallback = false;
	}
}

/* Called only on demand from the TUN downlink. No new timer or idle traffic.
 * A fresh handshake or a recent DTLS DPD reply establishes the return path.
 * After an idle interval send the first payload on CSTP while checking UDP. */
static void ios_downlink(worker_st *ws, time_t now)
{
	struct dtls_st *dtls = DTLS_ACTIVE(ws);
	const unsigned char probe = AC_PKT_DPD_OUT;
	int ret;

	if (!ios_path.enabled || (dtls->udp_state != UP_ACTIVE &&
				  dtls->udp_state != UP_INACTIVE))
		return;
	if (now < ios_path.confirmed || now - ios_path.confirmed >= 7) {
		ios_path.fallback = true;
		dtls->udp_state = UP_INACTIVE;
	}
	if (now >= ios_path.sent && now - ios_path.sent < 3)
		return;

	ios_path.sent = now;
	ret = dtls_send(dtls, &probe, sizeof(probe));
	ios_path.waiting = ret == 1;
	if (!ios_path.waiting && !dtls_fail(ws, dtls, "send", ret)) {
		ios_path.fallback = true;
		dtls->udp_state = UP_INACTIVE;
	}
}

'''
replace('static int test_for_tcp_health_probe(struct worker_st *ws);',
        policy + 'static int test_for_tcp_health_probe(struct worker_st *ws);')
replace('ws->dtls_active_session = 0;', '''ios_path.enabled = req->is_ios && mobile_timing(ws->user_config->dpd) &&
		WSRCONFIG(ws)->switch_to_tcp_timeout == 25;
	if (ios_path.enabled)
		oclog(ws, LOG_DEBUG, "iOS DTLS downlink checks active");

	ws->dtls_active_session = 0;''')
replace('''			/* where we receive any DTLS UDP packet we reset the state
			 * to active */
			dtls->udp_state = UP_ACTIVE;''', '''			/* Only an authenticated response on the current DTLS
			 * session can release a one-way fallback. */
			if (ios_path.enabled && dtls == DTLS_ACTIVE(ws)) {
				ios_reply(tnow->tv_sec, data.data[0]);
				dtls->udp_state = ios_path.fallback ? UP_INACTIVE : UP_ACTIVE;
			} else {
				dtls->udp_state = UP_ACTIVE;
			}''')
replace('''			oclog(ws, LOG_DEBUG, "DTLS rehandshake completed");''',
        '''			ios_reset(tnow->tv_sec);
			oclog(ws, LOG_DEBUG, "DTLS rehandshake completed");''')
replace('ws->dtls_active_session++;', '''ws->dtls_active_session++;
			ios_reset(tnow->tv_sec);''')
replace('if (WSRCONFIG(ws)->switch_to_tcp_timeout &&',
        '''ios_downlink(ws, tnow->tv_sec);
	if (WSRCONFIG(ws)->switch_to_tcp_timeout &&''')
updated = code.encode()
if hashlib.sha256(updated).hexdigest() != '75ef2ed76a410aab18cb8b22d01bee4f7f67e1fe73efe1c15c6cd9569ceed5b2':
    raise SystemExit('iOS tek yönlü aktarım denetimi doğrulanamadı.')
source.write_bytes(updated)
DOWNLINK72
fi
if [[ $1 == /opt/userrtm-ocserv/1.6.1-mobile-adaptive ]]; then
    python3 -I - <<'ADAPTIVE73'
import hashlib
from pathlib import Path

source = Path('src/worker-vpn.c')
data = source.read_bytes()
if hashlib.sha256(data).hexdigest() != '75ef2ed76a410aab18cb8b22d01bee4f7f67e1fe73efe1c15c6cd9569ceed5b2':
    raise SystemExit('Beklenmeyen iOS kurtarma sürümü.')
code = data.decode()

def replace(old, new):
    global code
    if code.count(old) != 1:
        raise SystemExit('Paket boyutu denetimi kaynakla eşleşmedi.')
    code = code.replace(old, new)

policy = r'''/* One authenticated worker per client. Keep both advertised MTUs intact.
 * Derive a temporary DTLS payload ceiling from paired downlink samples.
 * No payload inspection, idle traffic, or change to non-iOS sessions. */
enum { IOS_BASE_DATA = 1200, IOS_MAX_DATA = 1500 };
enum ios_pair { IOS_COMPARE, IOS_CONTROL, IOS_REVERSE, IOS_MIDDLE };
static struct {
	unsigned full, target, misses, passes, mid_passes, short_replies;
	enum ios_pair pair;
	bool pending, base_ok, full_ok, limited;
	time_t sent;
} ios_sizes;
static uint32_t ios_serial;

static void ios_sizes_reset(void)
{
	memset(&ios_sizes, 0, sizeof(ios_sizes));
}

/* Called before ios_reply on authenticated records of the active socket.
 * Reserve the first short response for an outstanding ordinary DPD. Some
 * peers return only the type byte even for padded requests. Never treat a
 * single such response as proof that a particular size made it through. */
static void ios_size_reply(time_t now, const uint8_t *data, size_t len)
{
	if (!ios_sizes.pending || now < ios_sizes.sent || now - ios_sizes.sent > 3 ||
	    !len || data[0] != AC_PKT_DPD_RESP)
		return;
	if (len == 1) {
		if (!ios_path.waiting && ios_sizes.short_replies < 3)
			++ios_sizes.short_replies;
		return;
	}
	if ((len != IOS_BASE_DATA + 1 && len != ios_sizes.target + 1) ||
	    memcmp(data + 1, &ios_serial, sizeof(ios_serial)) != 0 ||
	    data[5] != (len == IOS_BASE_DATA + 1 ? 1 : 2))
		return;
	for (size_t i = 6; i < len; ++i)
		if (data[i] != 0)
			return;
	if (len == IOS_BASE_DATA + 1)
		ios_sizes.base_ok = true;
	else
		ios_sizes.full_ok = true;
}

static unsigned ios_middle(void)
{
	return IOS_BASE_DATA + (ios_sizes.full - IOS_BASE_DATA) / 2;
}

static bool ios_divert(unsigned payload)
{
	return ios_sizes.limited &&
	       payload > (ios_sizes.mid_passes == 2 ? ios_middle() : IOS_BASE_DATA);
}

/* Full echoes identify a probe by serial, tag and length. With type-only
 * replies, demand a contrast: one of two, BOTH controls of the smaller
 * size, then one of two in reverse order. A peer that always rate-limits
 * paired DPD or ignores padded requests cannot establish that pattern. */
static enum ios_pair ios_sample(void)
{
	bool tagged = ios_sizes.base_ok || ios_sizes.full_ok;
	bool success = tagged ? ios_sizes.full_ok : ios_sizes.short_replies == 2;
	bool partial = tagged ? ios_sizes.base_ok : ios_sizes.short_replies == 1;
	bool limited = ios_sizes.limited;

	if (ios_sizes.pair == IOS_CONTROL)
		return !tagged && success ? IOS_REVERSE : IOS_COMPARE;
	if (ios_sizes.pair == IOS_MIDDLE) {
		if (success) {
			if (ios_sizes.mid_passes < 2)
				++ios_sizes.mid_passes;
		} else {
			ios_sizes.mid_passes = 0;
		}
		return IOS_COMPARE;
	}

	if (success) {
		ios_sizes.misses = 0;
		if (ios_sizes.passes < 2)
			++ios_sizes.passes;
		if (ios_sizes.passes == 2) {
			ios_sizes.limited = false;
			ios_sizes.mid_passes = 0;
		}
	} else if (partial) {
		ios_sizes.passes = 0;
		if (!tagged && !limited) {
			ios_sizes.misses = 0;
			if (ios_sizes.pair != IOS_REVERSE)
				return IOS_CONTROL;
			ios_sizes.misses = 2;
		} else if (ios_sizes.misses < 2) {
			++ios_sizes.misses;
		}
		if (ios_sizes.misses == 2)
			ios_sizes.limited = true;
		/* Once limited, alternate a midpoint with the full-size check.
		 * Re-enable intermediate sizes only after two good samples. */
		if (limited && ios_middle() > IOS_BASE_DATA)
			return IOS_MIDDLE;
	} else {
		/* Indeterminate, including no padded replies. Complete downlink
		 * failure is handled independently by the ordinary DPD. */
		ios_sizes.misses = ios_sizes.passes = ios_sizes.mid_passes = 0;
		ios_sizes.limited = false;
	}
	return IOS_COMPARE;
}

/* This is called only for admitted downlink data. No idle probes. */
static bool ios_large_tls(worker_st *ws, time_t now, unsigned payload)
{
	struct dtls_st *dtls = DTLS_ACTIVE(ws);
	enum ios_pair next = IOS_COMPARE;
	unsigned full;
	if (!ios_path.enabled || payload <= IOS_BASE_DATA)
		return false;
	full = DATA_MTU(ws, ws->link_mtu);
	if (ios_path.fallback || dtls->udp_state != UP_ACTIVE ||
	    full <= IOS_BASE_DATA || full > IOS_MAX_DATA) {
		ios_sizes_reset();
		return false;
	}
	if (ios_sizes.full != full || now < ios_sizes.sent ||
	    now - ios_sizes.sent > 15)
		ios_sizes_reset();
	/* Type-only peers need an extra control round. Allow two seconds
	 * per comparison, still requiring two distinct full-size misses. */
	if (ios_sizes.full && now - ios_sizes.sent < (ios_sizes.short_replies ? 2 : 3))
		return ios_divert(payload);
	if (ios_sizes.pending) {
		next = ios_sample();
		ios_sizes.pending = false;
	}
	if (ios_sizes.full && next == IOS_COMPARE && !ios_sizes.misses &&
	    !ios_sizes.limited && now - ios_sizes.sent < 12)
		return false;

	ios_sizes.full = full;
	ios_sizes.pair = next;
	ios_sizes.target = next == IOS_CONTROL ? IOS_BASE_DATA :
			   (next == IOS_MIDDLE ? ios_middle() : full);
	ios_sizes.sent = now;
	ios_sizes.base_ok = ios_sizes.full_ok = false;
	ios_sizes.short_replies = 0;
	++ios_serial;
	uint8_t probe[IOS_MAX_DATA + 1] = {AC_PKT_DPD_OUT};
	memcpy(probe + 1, &ios_serial, sizeof(ios_serial));
	for (int i = 0; i < 2; ++i) {
		int tag = next == IOS_REVERSE ? 2 - i : 1 + i;
		int size = (tag == 1 ? IOS_BASE_DATA : ios_sizes.target) + 1;
		probe[5] = tag;
		int ret = dtls_send(dtls, probe, size);
		if (ret != size) {
			if (ret != GNUTLS_E_LARGE_PACKET)
				dtls_fail(ws, dtls, "send", ret);
			ios_sizes.misses = ios_sizes.passes = 0;
			return ios_divert(payload);
		}
	}
	ios_sizes.pending = true;
	return ios_divert(payload);
}

'''
replace('static void ios_reset(time_t now)\n{', policy + 'static void ios_reset(time_t now)\n{\n\tios_sizes_reset();')
replace('ios_reply(tnow->tv_sec, data.data[0]);', '''ios_size_reply(tnow->tv_sec, data.data, data.size);
				if (data.size == 1)
					ios_reply(tnow->tv_sec, data.data[0]);''')
# The upstream worker verifies a record on a replacement UDP socket before
# dtls_set_socket() is called. A ClientHello on the candidate slot has
# UP_SETUP and must not affect the current path.
rebind = '''static void ios_rebind(struct dtls_st *dtls)
{
	if (!ios_path.enabled || (dtls->udp_state != UP_ACTIVE &&
				  dtls->udp_state != UP_INACTIVE))
		return;
	ios_sizes_reset();
	ios_path.waiting = false;
	ios_path.fallback = true;
	ios_path.sent = 0;
	dtls->udp_state = UP_INACTIVE;
}

'''
anchor = 'void dtls_set_socket(struct dtls_st *dtls, int fd, UdpFdMsg *msg)'
replace(anchor, rebind + anchor)
anchor = 'int watching = ev_is_active(&dtls->io);'
replace(anchor, anchor + '\n\tios_rebind(dtls);')
replace('tls_retry = 0;', 'tls_retry = ios_large_tls(ws, tnow->tv_sec, dtls_to_send.size);')
replace('''if (DTLS_ACTIVE(ws)->udp_state == UP_ACTIVE) {
			ws->tun_bytes_out += dtls_to_send.size;''', '''if (DTLS_ACTIVE(ws)->udp_state == UP_ACTIVE && !tls_retry) {
			ws->tun_bytes_out += dtls_to_send.size;''')
replace('oclog(ws, LOG_DEBUG, "iOS DTLS downlink checks active");',
        '''oclog(ws, LOG_DEBUG, "iOS DTLS downlink checks active");
	if (ios_path.enabled)
		oclog(ws, LOG_DEBUG, "iOS adaptive DTLS size checks active");
	if (ios_path.enabled)
		oclog(ws, LOG_DEBUG, "iOS adaptive video checks v77");''')
updated = code.encode()
if hashlib.sha256(updated).hexdigest() != 'a69add839a075a6a2b1683d5f910b85849568abb3f6258df10b6ddeea926911b':
    raise SystemExit('iOS boyut denetimi doğrulanamadı.')
source.write_bytes(updated)
ADAPTIVE73
fi
if [[ $1 != /opt/userrtm-ocserv/1.6.1 ]]; then
    # In a non-blocking handshake, incoming packets alone cannot reliably
    # drive retransmission. Service the timeout reported by the DTLS library
    # in the existing worker loop, only while establishing a new UDP path.
    python3 -I - <<'RETRY76'
import hashlib
from pathlib import Path

source = Path("src/worker-vpn.c")
data = source.read_bytes()
expected = {
    '82d671b4e914824c572a158a0df7eddc89f602cfb386addd0171e3038a9903a3':
        '1dc8106ec9b17980a7b3f7980cb81d4aae3171373ad5fd395c272fc06a16179d',
    'b78ca07cf0cefed8354902e489a70c9f7e2771e442808a8ef675609d1db08d2e':
        '408dec26192bfc7bcb0bdf9f12733ad4d4b1d065d108e2e3ee38bb13b646be8a',
    '3416f4c794f7b76a1183b918d96a6ef887b91403ddf856dc078b3c24806eacb8':
        '1d8c9af6ca9d645ece531a399c219f970563798df3b3ab732e4c56d3a173f5be',
    '75ef2ed76a410aab18cb8b22d01bee4f7f67e1fe73efe1c15c6cd9569ceed5b2':
        '9b454e1dbd5795add8ab69ea2c898646a2143db8a77ab25a239d81f8a6062684',
    'a69add839a075a6a2b1683d5f910b85849568abb3f6258df10b6ddeea926911b':
        'cd408f79f4153d09c3d54af54e3ee484e0cef20288184fac07cf4bf21848c242',
}
digest = hashlib.sha256(data).hexdigest()
if digest not in expected:
    raise SystemExit("Beklenmeyen DTLS zamanlayıcı tabanı.")
code = data.decode()

def replace(old, new):
    global code
    if code.count(old) != 1:
        raise SystemExit("DTLS zamanlayıcısının konumu doğrulanamadı.")
    code = code.replace(old, new)

replace("ev_timer period_check_watcher;",
        "ev_timer period_check_watcher;\nstatic ev_timer dtls_retry_watcher;")
handler = r"""
/* Each worker owns a single candidate UDP slot. Never advance an already
 * established channel or retain a pointer to a previous GnuTLS session. */
static void dtls_retry_cb(EV_P_ ev_timer *w, int revents)
{
	struct worker_st *ws = ev_userdata(loop);
	struct dtls_st *next = DTLS_INACTIVE(ws);
	struct timespec now;
	if (next->udp_state != UP_HANDSHAKE || !next->dtls_session)
		return;
	gettime(&now);
	oclog(ws, LOG_DEBUG, "DTLS timer fired");
	dtls_mainloop(ws, next, &now);
}

static void dtls_schedule_retry(struct worker_st *ws, struct dtls_st *next)
{
	unsigned ms;
	if (next != DTLS_INACTIVE(ws))
		return;
	ev_timer_stop(worker_loop, &dtls_retry_watcher);
	if (next->udp_state != UP_HANDSHAKE || !next->dtls_session)
		return;
	ms = gnutls_dtls_get_timeout(next->dtls_session);
	/* A due timer should not cause a tight loop. Never change the
	 * library's own retransmission intervals or total timeout. */
	if (ms < 50)
		ms = 50;
	if (ms > 2000)
		ms = 2000;
	ev_timer_set(&dtls_retry_watcher, ms / 1000.0, 0.);
	ev_timer_start(worker_loop, &dtls_retry_watcher);
}

"""
anchor = "/* Returns 1 if a DTLS record was read"
replace(anchor, handler + anchor)
anchor = "ret = gnutls_handshake(dtls->dtls_session);"
replace(anchor, anchor + r"""
		if (dtls == DTLS_INACTIVE(ws)) {
			ev_timer_stop(worker_loop, &dtls_retry_watcher);
			if (ret == GNUTLS_E_AGAIN || ret == GNUTLS_E_INTERRUPTED)
				dtls_schedule_retry(ws, dtls);
		}""")
anchor = "ev_init(&period_check_watcher, periodic_check_watcher_cb);"
replace(anchor, "ev_timer_init(&dtls_retry_watcher, dtls_retry_cb, 0., 0.);\n\t" + anchor)
result = code.encode()
if hashlib.sha256(result).hexdigest() != expected[digest]:
    raise SystemExit("DTLS zamanlayıcısı doğrulanamadı.")
source.write_bytes(result)
RETRY76
fi
# Match the portable upstream build on a clean Ubuntu guest. A system
# talloc development package may require a newer symbol version than the
# runtime library on the node. Use both pinned source copies from ocserv.
meson setup build -Dlocal-talloc=true -Dlocal-protobuf=true --prefix="$1" --sysconfdir=/etc --localstatedir=/var --libexecdir=libexec \
    --buildtype=release --wrap-mode=nodownload >&2
meson compile -C build -j 2 >&2
DESTDIR=/tmp/stage meson install --no-rebuild -C build >&2
cd "/tmp/stage$1"
python3 -I -c '
import sys, tarfile
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
    for name in ("bin/occtl", "bin/ocpasswd", "sbin/ocserv", "sbin/ocserv-worker", "libexec/ocserv-fw"):
        archive.add(name, recursive=False)
'
BUILD
)
# Jammy's systemd 249 has no option to disable environment expansion in
# ExecStart. Keep the builder literal on all releases and leave stdin solely
# for the verified source archive. The decoded script runs inside the sandbox.
encoded=$(printf '%s' "$builder" | base64 -w0)
systemd-run --quiet --wait --collect --pipe --service-type=exec \
    -p DynamicUser=yes -p PrivateTmp=yes -p PrivateNetwork=yes -p NoNewPrivileges=yes \
    -p ProtectSystem=strict -p ProtectHome=yes -p Nice=15 -p RuntimeMaxSec=900 \
    /usr/bin/python3 -I -c 'import base64, os, sys
os.execv("/bin/bash", ["bash", "-c", base64.b64decode(sys.argv[1], validate=True), "build", sys.argv[2]])' \
    "$encoded" "$prefix" <"$source_file" >"$work/programs.tar"
bundle "$work/tree" "$work/programs.tar"
verify "$work/tree"
mv -T -- "$work/tree" "$prefix"
echo "Hazır • $prefix • Çalışan VPN değiştirilmedi."
