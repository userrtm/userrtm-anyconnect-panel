"""Web administration UI for an ocserv server."""
import hmac
import base64
import json
import os
import re
import secrets
import sqlite3
import subprocess
import time
import unicodedata
import xml.etree.ElementTree as ET
from functools import lru_cache, wraps
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit
from urllib.error import URLError

from flask import Flask, Response, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from update_panel import latest_release, read_status, version_number

DB_PATH = Path(os.environ.get("PANEL_DB", "/var/lib/ocserv-panel/panel.db"))
HELPER = "/usr/local/sbin/ocserv-panel-helper"
USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
VERSION_FILE = Path(__file__).with_name("VERSION")
PANEL_VERSION = VERSION_FILE.read_text(encoding="utf-8").strip() if VERSION_FILE.is_file() else "dev"
SETUP_APP_LOGOS = {
    "openconnect": f"/static/openconnect-icon.png?v={PANEL_VERSION}",
    "cisco": f"/static/cisco-secure-client-icon.png?v={PANEL_VERSION}",
}
SETUP_LANGUAGE_COOKIE = "oc_setup_language"
SETUP_CONNECTION_NAME = "UserrTM Servers"
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; "
    "img-src 'self' data:; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
)
SETUP_LANGUAGES = {
    "ru": {
        "name": "Русский",
        "language": "Язык",
        "download": "Скачать в",
        "title": "Настройка AnyConnect",
        "connect": "Подключиться через AnyConnect",
        "connect_label": "Подключиться",
        "steps": "Нажмите «Подключиться» и войдите со своими данными VPN.",
        "steps_personal": "Скопируйте пароль, нажмите «Подключиться» и вставьте пароль в AnyConnect.",
        "steps_web_login": "Нажмите «Подключиться» и подтвердите вход в AnyConnect. Код будет заполнен автоматически.",
        "account": "Данные для входа в VPN",
        "username": "Имя пользователя",
        "copy_username": "Копировать",
        "username_copied": "Имя пользователя скопировано.",
        "username_selected": "Имя пользователя выделено. Скопируйте его вручную.",
        "copy_username_aria": "Скопировать имя пользователя",
        "password": "Пароль VPN",
        "copy_password": "Скопировать пароль",
        "copied": "Пароль скопирован. Вставьте его в AnyConnect.",
        "copy_manually": "Пароль выделен. Скопируйте его вручную.",
        "password_not_saved": "Пароль не сохранён",
        "missing_password": "Попросите поставщика услуги выдать новую личную ссылку с паролем VPN.",
        "help_title": "Помощь с подключением",
        "android_settings": "Откройте Cisco Secure Client, нажмите меню ⋮ и выберите «Настройки».",
        "ios_settings": "Откройте Cisco Secure Client и нажмите «Настройки» внизу экрана.",
        "external_control": "В разделе «Внешнее управление» выберите «Подсказка».",
        "retry": "Вернитесь на эту страницу, нажмите «Подключиться» и подтвердите запрос AnyConnect.",
        "manual_connection": "Ручная настройка",
        "edit_server": "В Cisco Secure Client откройте «Подключения», добавьте или измените подключение и вставьте адрес выше в поле «Адрес сервера».",
        "server_address": "Адрес VPN-сервера",
        "copy_server": "Скопировать адрес",
        "server_copied": "Адрес сервера скопирован.",
        "server_selected": "Адрес сервера выделен. Скопируйте его вручную.",
        "xml_options": "Профиль XML",
        "import_xml": "Импортировать XML",
        "download_xml": "Скачать XML",
        "device_model_note": "Если браузер поддерживает эту функцию, модель телефона будет передана панели для отображения в списке устройств.",
            "unavailable": "Страница настройки сейчас недоступна. Обратитесь к поставщику услуги.",
    },
    "en": {
        "name": "English",
        "language": "Language",
        "download": "Download on",
        "title": "AnyConnect setup",
        "connect": "Connect with AnyConnect",
        "connect_label": "Connect",
        "steps": "Tap Connect and sign in with your VPN credentials.",
        "steps_personal": "Copy your password, tap Connect, then paste it into AnyConnect.",
        "steps_web_login": "Tap Connect, then confirm in AnyConnect. The one-time code is filled in automatically.",
        "account": "VPN login details",
        "username": "Username",
        "copy_username": "Copy",
        "username_copied": "Username copied.",
        "username_selected": "Username selected. Copy it manually.",
        "copy_username_aria": "Copy username",
        "password": "VPN password",
        "copy_password": "Copy password",
        "copied": "Password copied. Paste it into AnyConnect.",
        "copy_manually": "Password selected. Copy it manually.",
        "password_not_saved": "Password not saved",
        "missing_password": "Ask your service provider for a new personal link with your VPN password.",
        "help_title": "Connection help",
        "android_settings": "Open Cisco Secure Client, tap the ⋮ menu and choose Settings.",
        "ios_settings": "Open Cisco Secure Client and tap Settings at the bottom of the screen.",
        "external_control": "Under External Control, choose Prompt.",
        "retry": "Return to this page, tap Connect and approve the AnyConnect prompt.",
        "manual_connection": "Manual setup",
        "edit_server": "In Cisco Secure Client, open Connections, add or edit a connection and paste the address above into Server Address.",
        "server_address": "VPN server address",
        "copy_server": "Copy address",
        "server_copied": "Server address copied.",
        "server_selected": "Server address selected. Copy it manually.",
        "xml_options": "XML profile",
        "import_xml": "Import XML",
        "download_xml": "Download XML",
        "device_model_note": "If your browser supports it, your phone model is sent to the panel to show in the device list.",
        "unavailable": "The setup page is currently unavailable. Contact your service provider.",
    },
    "tr": {
        "name": "Türkçe",
        "language": "Dil",
        "download": "İndir",
        "title": "AnyConnect kurulumu",
        "connect": "AnyConnect’e bağlan",
        "connect_label": "Bağlan",
        "steps": "Bağlan’a dokun ve VPN bilgilerinle giriş yap.",
        "steps_personal": "Parolayı kopyala, Bağlan’a dokun ve parolanı AnyConnect’te yapıştır.",
        "steps_web_login": "Bağlan’a dokun ve AnyConnect’te onayla. Giriş kodu otomatik doldurulur.",
        "account": "VPN giriş bilgileri",
        "username": "Kullanıcı adı",
        "copy_username": "Kopyala",
        "username_copied": "Kullanıcı adı kopyalandı.",
        "username_selected": "Kullanıcı adı seçildi. Elle kopyalayabilirsin.",
        "copy_username_aria": "Kullanıcı adını kopyala",
        "password": "VPN parolası",
        "copy_password": "Parolayı kopyala",
        "copied": "Parola kopyalandı. AnyConnect’e yapıştırabilirsin.",
        "copy_manually": "Parola seçildi. Elle kopyalayabilirsin.",
        "password_not_saved": "Parola kaydı yok",
        "missing_password": "Hizmet sağlayıcından VPN parolanı içeren yeni bir kişisel link iste.",
        "help_title": "Bağlantı yardımı",
        "android_settings": "Cisco Secure Client’ı aç, ⋮ menüsüne dokun ve Ayarlar’ı seç.",
        "ios_settings": "Cisco Secure Client’ı aç ve ekranın altındaki Ayarlar sekmesine dokun.",
        "external_control": "Dış Denetim (External Control) altında Sor (Prompt) seçeneğini seç.",
        "retry": "Bu sayfaya dön, Bağlan’a dokun ve AnyConnect’in uyarısını onayla.",
        "manual_connection": "Elle bağlantı ayarları",
        "edit_server": "Cisco Secure Client’ta Bağlantılar bölümünden bağlantı ekle veya düzenle. Yukarıdaki adresi Sunucu Adresi alanına yapıştır.",
        "server_address": "VPN sunucu adresi",
        "copy_server": "Adresi kopyala",
        "server_copied": "Sunucu adresi kopyalandı.",
        "server_selected": "Sunucu adresi seçildi. Elle kopyalayabilirsin.",
        "xml_options": "XML profili",
        "import_xml": "XML’yi içe aktar",
        "download_xml": "XML’yi indir",
        "device_model_note": "Tarayıcı destekliyorsa telefon modeli, cihaz listesinde görünmesi için panele bildirilir.",
        "unavailable": "Kurulum sayfası şu anda kullanılamıyor. Hizmet sağlayıcınla iletişime geç.",
    },
    "tk": {
        "name": "Türkmençe",
        "language": "Dil",
        "download": "Ýükläp al",
        "title": "AnyConnect gurnamasy",
        "connect": "AnyConnect-e birik",
        "connect_label": "Birik",
        "steps": "«Birik» düwmesine bas we VPN maglumatlaryň bilen gir.",
        "steps_personal": "Paroly göçür, «Birik» düwmesine bas we paroly AnyConnect-e goý.",
        "steps_web_login": "«Birik» düwmesine bas we AnyConnect-de tassykla. Giriş kody awtomatik doldurylýar.",
        "account": "VPN-e giriş maglumatlary",
        "username": "Ulanyjy ady",
        "copy_username": "Göçür",
        "username_copied": "Ulanyjy ady göçürildi.",
        "username_selected": "Ulanyjy ady saýlandy. Ony el bilen göçür.",
        "copy_username_aria": "Ulanyjy adyny göçür",
        "password": "VPN paroly",
        "copy_password": "Paroly göçür",
        "copied": "Parol göçürildi. Ony AnyConnect-e goýup bilersiň.",
        "copy_manually": "Parol saýlandy. Ony el bilen göçürip bilersiň.",
        "password_not_saved": "Parol ýazylmandyr",
        "missing_password": "Hyzmat üpjün edijiňden VPN parolyň görkezilýän täze şahsy salgy sora.",
        "help_title": "Birikmek boýunça kömek",
        "android_settings": "Cisco Secure Client-i aç, ⋮ menýusyna bas we Sazlamalary (Settings) saýla.",
        "ios_settings": "Cisco Secure Client-i aç we ekranyň aşagyndaky Sazlamalar (Settings) bölümine bas.",
        "external_control": "Daşarky dolandyryş (External Control) bölüminde Sora (Prompt) saýla.",
        "retry": "Şu sahypa dolan, «Birik» düwmesine bas we AnyConnect-iň haýyşyny tassykla.",
        "manual_connection": "El bilen sazlamak",
        "edit_server": "Cisco Secure Client-de Birikmeler (Connections) bölümine gir, birikme goş ýa-da üýtget. Ýokardaky salgyny Serwer salgysy (Server Address) meýdanyna goý.",
        "server_address": "VPN serweriniň salgysy",
        "copy_server": "Salgyny göçür",
        "server_copied": "Serwer salgysy göçürildi.",
        "server_selected": "Serwer salgysy saýlandy. Ony el bilen göçür.",
        "xml_options": "XML profili",
        "import_xml": "XML profilini goş",
        "download_xml": "XML faýlyny ýükle",
        "device_model_note": "Brauzer goldaýan bolsa, telefon modeli enjamlar sanawynda görkezilmegi üçin panele iberilýär.",
        "unavailable": "Gurnama sahypasy häzir elýeterli däl. Hyzmat üpjün edijiň bilen habarlaş.",
    },
}

SETUP_CLIENT_COPY = {
    "tr": {
        "choose_title": "VPN uygulamanı seç",
        "choose_hint": "Bağlantı için kullanacağın uygulamayı seç.",
        "openconnect": "OpenConnect",
        "cisco": "Cisco Secure Client",
        "choose": "Uygulamayı seç",
        "change_app": "Geri dön",
        "openconnect_title": "OpenConnect kurulumu",
        "openconnect_steps": "Bağlan’a dokun. Yeni sunucu profili OpenConnect’e eklenir. Yeni domain için ilk bağlantıda kullanıcı adı ve parolanı bir kez gir; uygulama bu sunucu için kaydeder.",
        "openconnect_download": "Google Play’den indir",
        "openconnect_note": "Sunucu adresi panelde değişirse bu düğme güncel adresle yeni bir profil açar. Eski profil silinmez.",
    },
    "tk": {
        "choose_title": "VPN programyny saýla",
        "choose_hint": "Birikmek üçin ulanjak programmaňy saýla.",
        "openconnect": "OpenConnect",
        "cisco": "Cisco Secure Client",
        "choose": "Programmany saýla",
        "change_app": "Yza dolan",
        "openconnect_title": "OpenConnect sazlamasy",
        "openconnect_steps": "«Birik» düwmesine bas. Täze serwer profili OpenConnect-e goşular. Täze domen üçin ilkinji gezek ulanyjy adyňy we parolyňy giriz; programma olary şol serwer üçin saklar.",
        "openconnect_download": "Google Play-den ýükläp al",
        "openconnect_note": "Panelde serwer salgysy üýtgese, bu düwme täze salgy bilen täze profil açar. Köne profil pozulmaz.",
    },
    "ru": {
        "choose_title": "Выберите VPN-приложение",
        "choose_hint": "Выберите приложение для подключения.",
        "openconnect": "OpenConnect",
        "cisco": "Cisco Secure Client",
        "choose": "Выбрать приложение",
        "change_app": "Назад",
        "openconnect_title": "Настройка OpenConnect",
        "openconnect_steps": "Нажмите «Подключиться». Новый профиль сервера добавится в OpenConnect. При первом подключении к новому домену введите имя пользователя и пароль один раз; приложение сохранит их для этого сервера.",
        "openconnect_download": "Скачать в Google Play",
        "openconnect_note": "Если адрес сервера изменится в панели, кнопка откроет новый профиль с актуальным адресом. Старый профиль останется.",
    },
    "en": {
        "choose_title": "Choose your VPN app",
        "choose_hint": "Select the app you want to use to connect.",
        "openconnect": "OpenConnect",
        "cisco": "Cisco Secure Client",
        "choose": "Choose app",
        "change_app": "Go back",
        "openconnect_title": "OpenConnect setup",
        "openconnect_steps": "Tap Connect. The new server profile is added to OpenConnect. Enter your username and password once when using a new domain; the app saves them for that server.",
        "openconnect_download": "Get it on Google Play",
        "openconnect_note": "If the server address changes in the panel, this button opens a new profile with the current address. The old profile stays.",
    },
}

app = Flask(__name__)
secret_path = Path("/etc/ocserv-panel/secret_key")
app.secret_key = secret_path.read_text().strip() if secret_path.exists() else os.environ.get("PANEL_SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("Set /etc/ocserv-panel/secret_key before starting the panel.")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_SAMESITE="Strict",
    PERMANENT_SESSION_LIFETIME=3600,
    MAX_CONTENT_LENGTH=66 * 1024 * 1024,
)


class CustomerProfileNotFound(LookupError):
    """A customer profile URL is unknown, disabled, deleted, or expired."""


class SubscriptionNotConfigured(ValueError):
    """Customer creation requires a configured public subscription URL."""


def db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE IF NOT EXISTS admins (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS login_attempts (ip TEXT PRIMARY KEY, failures INTEGER NOT NULL, locked_until REAL NOT NULL, updated_at REAL NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS admin_events (id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL, created_at REAL NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS setup_device_reports (username TEXT PRIMARY KEY, model TEXT NOT NULL, platform TEXT NOT NULL, reported_at REAL NOT NULL)")
    con.commit()
    return con


EVENT_LABELS = {
    "repair_nat": "VPN bağlantı ayarları onarıldı",
    "start_update": "Panel güncellemesi başlatıldı",
    "add_user": "Müşteri oluşturuldu",
    "delete_user": "Müşteri silindi",
    "disable_user": "Müşteri durduruldu",
    "disconnect_user_sessions": "Müşteri oturumunu kapatma istendi",
    "enable_user": "Müşteri etkinleştirildi",
    "set_expiry": "Abonelik süresi güncellendi",
    "reset_password": "VPN parolası yenilendi",
    "save_dns": "DNS ayarları değiştirildi",
    "repair_dns": "VPN DNS ayarları düzeltildi",
    "repair_whatsapp_dns": "WhatsApp medya DNS’i kontrol edildi",
    "default_dns": "Varsayılan VPN DNS adresleri uygulandı",
    "save_dns_routing": "Platform bazlı DNS yönlendirmesi güncellendi",
    "configure_telegram_backup": "Telegram yedekleme ayarları güncellendi",
    "send_panel_backup": "Panel yedeği Telegram’a gönderildi",
    "restore_panel_backup": "Panel yedeği geri yüklendi",
    "restart": "VPN servisi yeniden başlatıldı",
    "save_network": "Abonelik ve VPN uçları güncellendi",
    "add_node": "VPN sunucusu kaydedildi",
    "remove_node": "VPN sunucusu kaldırıldı",
    "queue_node_update": "VPN sunucusu güncellemesi istendi",
    "tunnel_enroll": "VPN tünel girişi kaydedildi",
    "tunnel_route": "VPN tünel çıkışı değiştirildi",
    "route_nodes": "Aktif ve yedek VPN sunucuları güncellendi",
}


def record_event(payload):
    op = payload.get("op")
    label = EVENT_LABELS.get(op)
    if not label:
        return
    username = payload.get("username", "")
    detail = f"Kullanıcı: {username}" if username else ""
    if op == "queue_node_update":
        detail = f"VPN sunucusu {payload['id']} · v{payload['version']}"
    if op == "set_expiry":
        days = payload.get("days")
        detail += f" · Süre: {'sınırsız' if days in (None, '') else str(days) + ' gün'}"
    con = db()
    try:
        con.execute("INSERT INTO admin_events(actor,action,detail,created_at) VALUES(?,?,?,?)", (session.get("admin", "admin"), label, detail, time.time()))
        con.commit()
    finally:
        con.close()


def recent_events(limit=50):
    con = db()
    try:
        rows = con.execute("SELECT actor,action,detail,created_at FROM admin_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]
    finally:
        con.close()


def helper(payload):
    p = subprocess.run(
        ["sudo", "-n", HELPER], input=json.dumps(payload), text=True,
        capture_output=True, timeout=240 if payload.get("op") == "restore_panel_backup" else 45,
    )
    try:
        data = json.loads(p.stdout)
    except (ValueError, TypeError):
        raise RuntimeError((p.stderr or p.stdout or "The privileged helper returned an invalid response.").strip())
    if p.returncode or not data.get("ok"):
        message = data.get("error", "Operation failed.")
        if payload.get("op") in {"customer_profile", "customer_setup"} and message in {
            "Profile not found.",
            "Profile is inactive or expired.",
        }:
            raise CustomerProfileNotFound(message)
        raise RuntimeError(message)
    result = data["data"]
    if payload.get("op") != "state":
        try:
            record_event(payload)
        except sqlite3.Error:
            app.logger.exception("Could not record panel activity")
    return result


def csrf_token():
    token = session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf"] = token
    return token


@app.before_request
def protect_posts():
    if request.path.startswith("/api/v1/") or request.endpoint in {"api_sync_node", "api_node_usage", "api_tunnel_sync", "report_setup_device"}:
        return None
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        expected = session.get("csrf", "")
        supplied = request.headers.get("X-CSRF-Token", "")
        if request.method == "POST" and not supplied:
            supplied = request.form.get("csrf", "")
        if not expected or not supplied.isascii() or not secrets.compare_digest(expected, supplied):
            if request.endpoint == "login_post":
                return redirect(url_for("login", retry=1), code=303)
            if request.endpoint == "logout":
                return redirect(url_for("index"), code=303)
            return jsonify(code="invalid_csrf", error="Invalid request token. Reload the page and try again."), 400


@app.after_request
def security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
    if request.is_secure:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    if request.path.startswith("/api/") or request.endpoint in {"index", "login", "login_post", "logout"}:
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
    if request.endpoint == "setup_page":
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    return response


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            return jsonify(error="Please sign in again."), 401
        return fn(*args, **kwargs)
    return wrapped


def api_token_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        try:
            expected = API_TOKEN_FILE.read_text(encoding="utf-8").strip()
        except OSError:
            expected = ""
        supplied = request.headers.get("Authorization", "")
        if supplied.startswith("Bearer "):
            supplied = supplied[7:].strip()
        else:
            supplied = ""
        if not expected or not supplied or not secrets.compare_digest(supplied, expected):
            return jsonify(error="Invalid API token."), 401
        return fn(*args, **kwargs)
    return wrapped


def required_subscription_base():
    base = helper({"op": "network"})["subscription_base_url"]
    if not base:
        raise SubscriptionNotConfigured
    return base


def customer_profile_url(token, base):
    return f"{base}/customer-profile/{token}.xml"


def shared_profile_url(base):
    return f"{base}/profile.xml" if base else ""


def setup_url(base, token=None):
    return f"{base}/setup" + (f"/{token}" if token else "") if base else ""


def add_customer_profile_urls(state):
    base = state.get("settings", {}).get("subscription_base_url")
    users = state.get("users", [])
    usernames = [user.get("username") for user in users if user.get("username")]
    reports = {}
    if usernames:
        con = db()
        try:
            placeholders = ",".join("?" for _ in usernames)
            rows = con.execute(
                f"SELECT username,model,platform FROM setup_device_reports WHERE username IN ({placeholders}) AND reported_at>=?",
                (*usernames, time.time() - 30 * 86400),
            ).fetchall()
            reports = {row["username"]: row for row in rows}
        finally:
            con.close()
    for user in state.get("users", []):
        token = user.get("profile_token")
        if base and token:
            user["profile_url"] = customer_profile_url(token, base)
        report = reports.get(user.get("username"))
        if report:
            user["setup_device_model"] = report["model"]
            user["setup_device_platform"] = report["platform"]


def json_body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValueError("Request body must be a JSON object.")
    return body


def api_operation(payload):
    try:
        return jsonify(helper(payload))
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        return jsonify(error=str(exc)), 400


@app.get("/")
def index():
    if not session.get("admin"):
        return redirect(url_for("login"))
    return render_template("index.html", csrf=csrf_token(), username=session["admin"], panel_version=PANEL_VERSION)


@app.get("/login")
def login():
    if session.get("admin"):
        return redirect(url_for("index"))
    error = "Giriş sayfası yenilendi. Lütfen tekrar giriş yapın." if request.args.get("retry") == "1" else None
    return render_template("login.html", csrf=csrf_token(), panel_version=PANEL_VERSION, error=error)


@app.get("/profile.xml")
def client_profile():
    """Serve Cisco Secure Client connection and reconnect preferences."""
    challenge = request.args.get("verify_subscription")
    if challenge is not None:
        headers = {"Cache-Control": "no-store, private"}
        if not re.fullmatch(r"[a-f0-9]{32}", challenge):
            return Response("", status=400, headers=headers)
        key = app.secret_key.encode() if isinstance(app.secret_key, str) else app.secret_key
        proof = hmac.new(key, b"subscription-origin:" + challenge.encode(), sha256).hexdigest()
        return Response(proof, mimetype="text/plain", headers=headers)
    try:
        details = helper({"op": "profile"})
        return profile_response(details, "UserrTM-AnyConnect.xml", cache_control="no-store")
    except (RuntimeError, KeyError, TypeError, ValueError, OSError, subprocess.TimeoutExpired):
        app.logger.exception("Unable to serve shared profile")
        return Response("Profile temporarily unavailable.", status=503, mimetype="text/plain", headers={"Cache-Control": "no-store"})


def vpn_server_address(endpoint):
    host = endpoint["host"]
    port = int(endpoint.get("port", 443))
    address = f"[{host}]" if ":" in host and not host.startswith("[") else host
    return address if port == 443 else f"{address}:{port}"


def build_profile(endpoints):
    namespace = "http://schemas.xmlsoap.org/encoding/"
    ET.register_namespace("", namespace)
    root = ET.Element(f"{{{namespace}}}AnyConnectProfile")
    initialization = ET.SubElement(root, f"{{{namespace}}}ClientInitialization")
    reconnect = ET.SubElement(initialization, f"{{{namespace}}}AutoReconnect", UserControllable="false")
    reconnect.text = "true"
    ET.SubElement(reconnect, f"{{{namespace}}}AutoReconnectBehavior",
                  UserControllable="false").text = "ReconnectAfterResume"
    servers = ET.SubElement(root, f"{{{namespace}}}ServerList")
    for endpoint in endpoints:
        entry = ET.SubElement(servers, f"{{{namespace}}}HostEntry")
        ET.SubElement(entry, f"{{{namespace}}}HostName").text = endpoint.get("name") or endpoint["host"]
        ET.SubElement(entry, f"{{{namespace}}}HostAddress").text = vpn_server_address(endpoint)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8")


def profile_response(details, filename, *, cache_control):
    body = build_profile(details["endpoints"])
    disposition = "attachment" if request.args.get("download") == "1" else "inline"
    return Response(body, mimetype="application/xml", headers={
        "Cache-Control": cache_control,
        "Content-Disposition": f'{disposition}; filename="{filename}"',
    })


@app.get("/customer-profile/<token>.xml")
def customer_profile(token):
    """Serve a private, revocable Cisco Secure Client profile URL per customer."""
    try:
        details = helper({"op": "customer_profile", "token": token})
        return profile_response(details, f'{details["username"]}.xml', cache_control="no-store, private")
    except CustomerProfileNotFound:
        return Response("Profile not found or inactive.", status=404, mimetype="text/plain", headers={"Cache-Control": "no-store"})
    except (RuntimeError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        app.logger.exception("Unable to serve customer profile")
        return Response("Profile temporarily unavailable.", status=503, mimetype="text/plain", headers={"Cache-Control": "no-store"})


def setup_language():
    choice = request.cookies.get(SETUP_LANGUAGE_COOKIE)
    if choice in SETUP_LANGUAGES:
        return choice
    for tag, priority in request.accept_languages:
        code = tag.lower().split("-", 1)[0]
        if priority > 0 and code in SETUP_LANGUAGES:
            return code
    return "tr"


def setup_platform():
    user_agent = request.user_agent.string.lower()
    if "android" in user_agent:
        return "android"
    if any(device in user_agent for device in ("iphone", "ipad", "ipod")):
        return "ios"
    return None


@app.get("/setup", defaults={"token": None})
@app.get("/setup/<token>")
def setup_page(token):
    choice = request.args.get("lang")
    if choice in SETUP_LANGUAGES:
        client = request.args.get("client")
        response = redirect(url_for("setup_page", token=token, client=client), code=303)
        response.set_cookie(SETUP_LANGUAGE_COOKIE, choice, max_age=31536000, path="/setup",
                            secure=True, httponly=True, samesite="Lax")
        return response
    language = setup_language()
    platform = setup_platform()
    selected_client = request.args.get("client")
    if selected_client not in {"cisco", "openconnect"}:
        selected_client = None
    status = 200
    content = {}
    try:
        details = helper({"op": "customer_setup", "token": token} if token else {"op": "profile"})
        base = details["network"]["subscription_base_url"]
        if not base:
            raise SubscriptionNotConfigured()
        profile = customer_profile_url(details["profile_token"], base) if token else shared_profile_url(base)
        server = vpn_server_address(details["endpoints"][0])
        username = details.get("username") if token else None
        # Cisco only creates a connection when its name is unique.
        server_code = sha256(server.encode()).hexdigest()[:8].upper()
        connect = {"name": f"{SETUP_CONNECTION_NAME} {server_code}", "host": server}
        if username:
            connect["prefill_username"] = username
        web_login_code = details.get("web_login_code") if username else None
        if web_login_code:
            connect["prefill_password"] = web_login_code
        content = {
            "username": username,
            "password": details.get("password") if username else None,
            "server": server,
            "standby_servers": [vpn_server_address(item) for item in details["endpoints"][1:]],
            "profile": profile,
            "openconnect_uri": f"openconnect://{server}",
            "import_uri": "anyconnect:import?" + urlencode({"type": "profile", "uri": profile}),
            "connect_uri": "anyconnect:connect?" + urlencode(connect, quote_via=quote),
            "web_login_refresh_seconds": details.get("web_login_refresh_seconds") if web_login_code else None,
        }
    except CustomerProfileNotFound:
        status = 404
    except (RuntimeError, IndexError, KeyError, TypeError, ValueError, OSError, subprocess.TimeoutExpired):
        app.logger.exception("Unable to serve the VPN setup page")
        status = 503
    nonce = secrets.token_urlsafe(24) if content else None
    response = Response(render_template("login.html", setup=content, panel_version=PANEL_VERSION,
                                        setup_language=language, setup_copy=SETUP_LANGUAGES[language],
                                        setup_client_copy=SETUP_CLIENT_COPY[language],
                                        setup_languages=SETUP_LANGUAGES, setup_copy_nonce=nonce,
                                        setup_app_logos=SETUP_APP_LOGOS,
                                        setup_platform=platform, setup_selected_client=selected_client),
                        status=status, mimetype="text/html", headers={"Content-Language": language})
    if nonce:
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY.replace(
            "script-src 'self';", f"script-src 'self' 'nonce-{nonce}';")
    return response


@app.post("/setup/<token>/device-info")
def report_setup_device(token):
    origin = request.headers.get("Origin", "")
    try:
        origin_parts = urlsplit(origin)
    except ValueError:
        origin_parts = None
    if not origin_parts or origin_parts.scheme != "https" or origin_parts.netloc != request.host:
        return "", 403
    try:
        body = json_body()
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    raw_model = body.get("model")
    if not isinstance(raw_model, str):
        return "", 400
    model = "".join(char for char in unicodedata.normalize("NFKC", raw_model).strip() if char.isprintable())[:80]
    platform = body.get("platform")
    if not model or platform not in {"Android", "iOS"}:
        return "", 400
    try:
        details = helper({"op": "customer_setup", "token": token})
        username = details.get("username")
        if not isinstance(username, str) or not USERNAME_RE.fullmatch(username):
            return "", 404
        con = db()
        try:
            con.execute(
                "INSERT INTO setup_device_reports(username,model,platform,reported_at) VALUES(?,?,?,?) "
                "ON CONFLICT(username) DO UPDATE SET model=excluded.model,platform=excluded.platform,reported_at=excluded.reported_at",
                (username, model, platform, time.time()),
            )
            con.commit()
        finally:
            con.close()
    except (CustomerProfileNotFound, RuntimeError, OSError, subprocess.TimeoutExpired, sqlite3.Error):
        return "", 404
    return "", 204


@app.post("/login")
def login_post():
    now = time.time()
    ip = request.remote_addr or "unknown"
    con = db()
    con.execute("DELETE FROM login_attempts WHERE updated_at < ?", (now - 86400,))
    state = con.execute("SELECT failures,locked_until FROM login_attempts WHERE ip=?", (ip,)).fetchone()
    if state and state["locked_until"] > now:
        con.close()
        return render_template("login.html", csrf=csrf_token(), panel_version=PANEL_VERSION,
                               error="Çok fazla deneme. 15 dakika sonra tekrar deneyin."), 429
    username = request.form.get("username", "")[:32]
    password = request.form.get("password", "")[:256]
    row = con.execute("SELECT username,password_hash FROM admins WHERE username=?", (username,)).fetchone()
    if row and check_password_hash(row["password_hash"], password):
        con.execute("DELETE FROM login_attempts WHERE ip=?", (ip,))
        con.commit()
        con.close()
        session.clear()
        session["admin"] = username
        session["csrf"] = secrets.token_urlsafe(32)
        session.permanent = True
        return redirect(url_for("index"))
    failures = (state["failures"] if state else 0) + 1
    locked_until = now + 900 if failures >= 5 else 0
    con.execute("INSERT INTO login_attempts(ip,failures,locked_until,updated_at) VALUES(?,?,?,?) ON CONFLICT(ip) DO UPDATE SET failures=excluded.failures,locked_until=excluded.locked_until,updated_at=excluded.updated_at", (ip, 0 if locked_until else failures, locked_until, now))
    con.commit()
    con.close()
    return render_template("login.html", csrf=csrf_token(), panel_version=PANEL_VERSION,
                           error="Kullanıcı adı veya şifre yanlış."), 401


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/api/state")
@login_required
def api_state():
    try:
        result = helper({"op": "state"})
        add_customer_profile_urls(result)
        base = result.get("settings", {}).get("subscription_base_url")
        result["shared_profile_url"] = shared_profile_url(base)
        result["shared_setup_url"] = setup_url(base)
        for user in result.get("users", []):
            token = user.pop("setup_token", None)
            if base and token:
                user["setup_url"] = setup_url(base, token)
        result["events"] = recent_events()
        return jsonify(result)
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired, sqlite3.Error) as exc:
        return jsonify(error=str(exc)), 400


@app.get("/api/customers")
@login_required
def api_customers():
    """Return only customer records so the live list can sync without full state reloads."""
    try:
        result = helper({"op": "customers"})
        add_customer_profile_urls(result)
        base = result.get("settings", {}).get("subscription_base_url")
        for user in result.get("users", []):
            token = user.pop("setup_token", None)
            if base and token:
                user["setup_url"] = setup_url(base, token)
        response = jsonify(result)
        response.headers["Cache-Control"] = "no-store, private"
        return response
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired, sqlite3.Error) as exc:
        return jsonify(error=str(exc)), 400


@app.get("/_local_health")
def local_health():
    if request.remote_addr not in ("127.0.0.1", "::1"):
        return "", 404
    return jsonify(version=PANEL_VERSION)


@app.get("/api/telemetry")
@login_required
def api_telemetry():
    return api_operation({"op": "telemetry"})


@app.get("/api/maintenance")
@login_required
def api_maintenance():
    return api_operation({"op": "maintenance_state"})


@app.post("/api/dns/test")
@login_required
def api_test_dns():
    try:
        body = json_body()
        return api_operation({"op": "test_dns", "dns": body.get("dns", [])})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/dns/routing")
@login_required
def api_save_dns_routing():
    try:
        body = json_body()
        body.pop("op", None)
        return api_operation({"op": "save_dns_routing", **body})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/backups/configure")
@login_required
def api_configure_backup():
    try:
        body = json_body()
        return api_operation({"op": "configure_telegram_backup", "token": body.get("token", ""),
                              "chat_id": body.get("chat_id", ""), "interval": body.get("interval", "off")})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/backups/send")
@login_required
def api_send_backup():
    return api_operation({"op": "send_panel_backup"})


@app.post("/api/backups/restore")
@login_required
def api_restore_backup():
    upload = request.files.get("backup")
    if upload is None or not upload.filename or not upload.filename.lower().endswith(".zip"):
        return jsonify(error="Choose a panel backup ZIP file."), 400
    content = upload.stream.read(48 * 1024 * 1024 + 1)
    if len(content) > 48 * 1024 * 1024:
        return jsonify(error="Backup ZIP must be smaller than 48 MB."), 400
    try:
        encoded = base64.b64encode(content).decode("ascii")
        return api_operation({"op": "restore_panel_backup", "archive_b64": encoded})
    except (ValueError, OSError) as exc:
        return jsonify(error=str(exc)), 400


@app.get("/api/versions/snapshots")
@login_required
def api_version_snapshots():
    return api_operation({"op": "version_snapshots"})


@app.post("/api/versions/rollback")
@login_required
def api_version_rollback():
    try:
        body = json_body()
        return api_operation({"op": "rollback_snapshot", "snapshot_id": body.get("snapshot_id", "")})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.get("/api/diagnostics")
@login_required
def api_diagnostics():
    target = request.args.get("target")
    return api_operation({"op": "diagnostics", "target": target} if target else {"op": "diagnostics"})


@app.get("/api/diagnostics/targets")
@login_required
def api_diagnostic_targets():
    return api_operation({"op": "diagnostic_targets"})


@app.route("/api/diagnostics/tunnel-speed", methods=["GET", "POST"])
@login_required
def api_tunnel_speed():
    if not request.is_secure:
        return jsonify(error="Tunnel diagnostics require HTTPS."), 403
    gateway = request.args.get("gateway")
    if not gateway:
        return jsonify(error="Choose a VPN gateway."), 400
    return api_operation({"op": "tunnel_speed_start" if request.method == "POST" else "tunnel_speed_status",
                          "gateway": gateway})


@app.post("/api/diagnostics/repair")
@login_required
def api_repair_diagnostics():
    return api_operation({"op": "repair_nat"})


@app.post("/api/diagnostics/repair-dns")
@login_required
def api_repair_dns():
    return api_operation({"op": "repair_dns"})


@app.post("/api/diagnostics/repair-whatsapp-dns")
@login_required
def api_repair_whatsapp_dns():
    return api_operation({"op": "repair_whatsapp_dns"})


@app.post("/api/dns/defaults")
@login_required
def api_default_dns():
    return api_operation({"op": "default_dns"})


@app.get("/api/update/status")
@login_required
def api_update_progress():
    return jsonify(current=PANEL_VERSION, status=read_status())


@lru_cache(maxsize=2)
def available_release(interval):
    try:
        latest = latest_release()
    except (URLError, ValueError, OSError):
        latest = None
    return latest, int(time.time())


@app.get("/api/update")
@login_required
def api_update_status():
    if request.args.get("refresh") == "1":
        available_release.cache_clear()
    latest, checked_at = available_release(int(time.time() // 300))
    return jsonify(
        current=PANEL_VERSION,
        latest=latest,
        available=bool(latest and VERSION_FILE.is_file() and version_number(latest) > version_number(PANEL_VERSION)),
        status=read_status(),
        checked_at=checked_at,
    )


@app.post("/api/update")
@login_required
def api_start_update():
    return api_operation({"op": "start_update"})


@app.get("/api/v1/health")
@api_token_required
def api_v1_health():
    try:
        state = helper({"op": "state"})
        return jsonify({
            "ok": True,
            "version": PANEL_VERSION,
            "service": state.get("service", {}),
            "endpoints": state.get("settings", {}).get("endpoints", []),
            "active_endpoint": state.get("settings", {}).get("active_endpoint", "primary"),
        })
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        return jsonify(error=str(exc)), 400


@app.get("/api/v1/network")
@api_token_required
def api_v1_network():
    try:
        state = helper({"op": "state"})
        settings = state.get("settings", {})
        return jsonify({key: settings.get(key) for key in (
            "primary_host", "primary_port", "backup_host", "backup_port",
            "active_endpoint", "subscription_base_url", "endpoints",
        )})
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/v1/network")
@api_token_required
def api_v1_save_network():
    try:
        body = json_body()
        body.pop("op", None)
        return jsonify(helper({"op": "save_network", **body}))
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        return jsonify(error=str(exc)), 400


@app.get("/api/v1/customers")
@api_token_required
def api_v1_customers():
    try:
        state = helper({"op": "state"})
        add_customer_profile_urls(state)
        fields = ("username", "status", "expires_at", "created_at", "max_same_clients")
        users = []
        for user in state.get("users", []):
            item = {key: user.get(key) for key in fields}
            if "profile_url" in user:
                item["profile_url"] = user["profile_url"]
            users.append(item)
        return jsonify({"customers": users})
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/v1/customers")
@api_token_required
def api_v1_add_customer():
    try:
        body = json_body()
        username = body.get("username", "")
        password = body.get("password", "")
        if not isinstance(username, str) or not USERNAME_RE.fullmatch(username):
            raise ValueError("Username must use 1–32 letters, numbers, underscore or hyphen.")
        if not isinstance(password, str) or not password or len(password) > 128 or "\n" in password or "\r" in password:
            raise ValueError("VPN password must be non-empty and at most 128 characters.")
        base = required_subscription_base()
        created = helper({
            "op": "add_user", "username": username, "password": password,
            **({"expires_at": body.get("expires_at")} if "expires_at" in body else {"days": body.get("days")}),
            "max_same_clients": body.get("max_same_clients", 1),
        })
        return jsonify({
            "username": username,
            "message": created.get("message", "Customer added."),
            "profile_url": customer_profile_url(created["profile_token"], base),
            "profile_token": created["profile_token"],
        }), 201
    except SubscriptionNotConfigured:
        return jsonify(error="Set the primary subscription URL before creating a customer.", code="subscription_not_configured"), 409
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
        return jsonify(error=str(exc)), 400


@app.delete("/api/v1/customers/<username>")
@api_token_required
def api_v1_delete_customer(username):
    return api_operation({"op": "delete_user", "username": username})


@app.post("/api/v1/customers/<username>/status")
@api_token_required
def api_v1_customer_status(username):
    try:
        active = json_body().get("active")
        if not isinstance(active, bool):
            raise ValueError("active must be true or false.")
        return api_operation({"op": "enable_user" if active else "disable_user", "username": username})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/v1/customers/<username>/expiry")
@api_token_required
def api_v1_customer_expiry(username):
    try:
        body = json_body()
        if "expires_at" in body:
            expires_at = body.get("expires_at")
            if expires_at is not None and (not isinstance(expires_at, int) or isinstance(expires_at, bool)):
                raise ValueError("expires_at must be an integer timestamp or null for unlimited.")
            return api_operation({"op": "set_expiry", "username": username, "expires_at": expires_at})
        days = body.get("days")
        if days is not None and days != "" and (not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 3650):
            raise ValueError("days must be 1–3650 or null for unlimited.")
        return api_operation({"op": "set_expiry", "username": username, "days": days})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/v1/customers/<username>/limit")
@api_token_required
def api_v1_customer_limit(username):
    try:
        limit = json_body().get("max_same_clients")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 4:
            raise ValueError("max_same_clients must be between 1 and 4.")
        return api_operation({"op": "set_limit", "username": username, "max_same_clients": limit})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/v1/customers/<username>/password")
@api_token_required
def api_v1_customer_password(username):
    try:
        password = json_body().get("password", "")
        if not isinstance(password, str) or not password or len(password) > 128 or "\n" in password or "\r" in password:
            raise ValueError("VPN password must be non-empty and at most 128 characters.")
        return api_operation({"op": "reset_password", "username": username, "password": password})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/users")
@login_required
def api_add_user():
    try:
        body = json_body()
        username = body.get("username", "")
        if not isinstance(username, str) or not USERNAME_RE.fullmatch(username):
            raise ValueError("Kullanıcı adı 1–32 karakter olmalı; harf, rakam, _ ve - kullanın.")
        password = body.get("password", "")
        if not isinstance(password, str) or not password or len(password) > 128 or '\n' in password or '\r' in password:
            raise ValueError("VPN şifresi boş olamaz; en fazla 128 karakter olabilir.")
        base = required_subscription_base()
        created = helper({
            "op": "add_user", "username": username, "password": password,
            **({"expires_at": body.get("expires_at")} if "expires_at" in body else {"days": body.get("days")}),
            "max_same_clients": body.get("max_same_clients", 1),
        })
        created["profile_url"] = customer_profile_url(created["profile_token"], base)
        created["shared_profile_url"] = shared_profile_url(base)
        token = created.pop("setup_token", None)
        if token:
            created["setup_url"] = setup_url(base, token)
        return jsonify(created), 201
    except SubscriptionNotConfigured:
        return jsonify(error="Müşteri oluşturmadan önce ana abonelik adresini kaydet.", code="subscription_not_configured"), 409
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
        return jsonify(error=str(exc)), 400


@app.delete("/api/users/<username>")
@login_required
def api_delete_user(username):
    return api_operation({"op": "delete_user", "username": username})


@app.post("/api/users/<username>/status")
@login_required
def api_user_status(username):
    try:
        body = json_body()
        if not isinstance(body.get("active"), bool):
            raise ValueError("active alanı true veya false olmalı.")
        return api_operation({"op": "enable_user" if body["active"] else "disable_user", "username": username})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/users/<username>/disconnect")
@login_required
def api_user_disconnect(username):
    return api_operation({"op": "disconnect_user_sessions", "username": username})


@app.post("/api/users/<username>/limit")
@login_required
def api_user_limit(username):
    try:
        body = json_body()
        limit = body.get("max_same_clients")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 4:
            raise ValueError("Eşzamanlı cihaz sınırı 1–4 arasında olmalı.")
        return api_operation({"op": "set_limit", "username": username, "max_same_clients": limit})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/users/<username>/expiry")
@login_required
def api_user_expiry(username):
    try:
        body = json_body()
        if "expires_at" in body:
            expires_at = body.get("expires_at")
            if expires_at is not None and (not isinstance(expires_at, int) or isinstance(expires_at, bool)):
                raise ValueError("Bitiş tarihi geçerli değil.")
            return api_operation({"op": "set_expiry", "username": username, "expires_at": expires_at})
        days = body.get("days")
        if days is not None and days != "" and (not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 3650):
            raise ValueError("Süre 1–3650 gün arasında veya sınırsız olmalı.")
        return api_operation({"op": "set_expiry", "username": username, "days": days})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/users/<username>/password")
@login_required
def api_user_password(username):
    try:
        body = json_body()
        password = body.get("password", "")
        if not isinstance(password, str) or not password or len(password) > 128 or '\n' in password or '\r' in password:
            raise ValueError("VPN şifresi boş olamaz; en fazla 128 karakter olabilir.")
        return api_operation({"op": "reset_password", "username": username, "password": password})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/admin/password")
@login_required
def api_admin_password():
    try:
        body = json_body()
        current, new = body.get("current", ""), body.get("new", "")
        if not isinstance(current, str) or not isinstance(new, str) or not new or len(new) > 256 or '\n' in new or '\r' in new:
            raise ValueError("Yeni panel şifresi boş olamaz; en fazla 256 karakter olabilir.")
        con = db()
        try:
            row = con.execute("SELECT password_hash FROM admins WHERE username=?", (session["admin"],)).fetchone()
            if not row or not check_password_hash(row["password_hash"], current):
                raise ValueError("Mevcut panel şifresi hatalı.")
            con.execute("UPDATE admins SET password_hash=? WHERE username=?", (generate_password_hash(new), session["admin"]))
            con.commit()
        finally:
            con.close()
        session.clear()
        return jsonify(message="Şifre değiştirildi. Güvenlik için yeniden giriş yapın.", logout=True)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/dns")
@login_required
def api_dns():
    try:
        body = json_body()
        return api_operation({"op": "save_dns", "dns": body.get("dns", [])})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/profile-settings")
@login_required
def api_profile_settings():
    try:
        body = json_body()
        body.pop("op", None)
        result = helper({"op": "save_network", **body})
        return jsonify(result)
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        return jsonify(error=str(exc)), 400


@app.get("/api/tunnel")
@login_required
def api_tunnel():
    return api_operation({"op": "tunnel_status", "gateway": request.args.get("gateway")})


@app.post("/api/tunnel/<operation>")
@login_required
def api_tunnel_admin(operation):
    if not request.is_secure:
        return jsonify(error="Tunnel administration requires HTTPS."), 403
    operations = {"enroll": ("domain", "automatic", "public_ip"), "key": ("gateway",),
                  "route": ("gateway", "target", "address", "public_key"), "remove": ("gateway", "force")}
    if operation not in operations:
        return "", 404
    try:
        body = json_body()
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return api_operation({"op": f"tunnel_{operation}", **{key: body.get(key) for key in operations[operation]}})


@app.post("/api/tunnel/sync")
def api_tunnel_sync():
    match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", request.headers.get("Authorization", ""))
    if not request.is_secure or not match:
        return jsonify(error="Invalid gateway credentials."), 401
    if not request.content_length or request.content_length > 4096:
        return jsonify(error="Invalid gateway report."), 400
    request.max_content_length = 4096
    try:
        body = json_body()
        report = {key: body.get(key) for key in ("applied", "attempt", "error", "peer_config", "wireguard_key", "forwarding_ready")}
        if "checks" in body:
            report["checks"] = body["checks"]
        if "speed_result" in body:
            report["speed_result"] = body["speed_result"]
        result = helper({"op": "tunnel_sync", "key": match[1], **report})
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError):
        return jsonify(error="Gateway synchronization unavailable."), 503
    if result is None:
        return jsonify(error="Invalid gateway credentials."), 401
    return jsonify(result)


@app.get("/api/nodes")
@login_required
def api_nodes():
    return api_operation({"op": "nodes"})


@app.post("/api/nodes")
@login_required
def api_add_node():
    try:
        body = json_body()
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return api_operation({"op": "add_node", **{key: body.get(key) for key in ("name", "host", "port")}})


@app.delete("/api/nodes/<node_id>")
@login_required
def api_remove_node(node_id):
    return api_operation({"op": "remove_node", "id": node_id})


@app.post("/api/nodes/<node_id>/key")
@login_required
def api_node_key(node_id):
    if not request.is_secure:
        return jsonify(error="Node keys require HTTPS."), 403
    return api_operation({"op": "reveal_node_key", "id": node_id})


@app.post("/api/nodes/<node_id>/key/recover")
@login_required
def api_recover_node_key(node_id):
    if not request.is_secure:
        return jsonify(error="Node keys require HTTPS."), 403
    return api_operation({"op": "recover_node_key", "id": node_id})


@app.post("/api/nodes/<node_id>/update")
@login_required
def api_queue_node_update(node_id):
    if not request.is_secure:
        return jsonify(error="Node updates require HTTPS."), 403
    try:
        target = json_body().get("version")
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    version, _ = available_release(int(time.time() // 300))
    if not version:
        return jsonify(error="The published node release could not be checked. Try again from Panel update."), 503
    if target != version:
        return jsonify(error="The published release has changed. Check for updates again."), 409
    return api_operation({"op": "queue_node_update", "id": node_id, "version": version})


@app.post("/api/nodes/routing")
@login_required
def api_route_nodes():
    try:
        body = json_body()
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return api_operation({"op": "route_nodes", "active": body.get("active"), "standby": body.get("standby")})


@app.post("/api/nodes/sync")
def api_sync_node():
    return node_agent_operation("sync_node", 1024)


@app.post("/api/nodes/usage")
def api_node_usage():
    return node_agent_operation("node_usage", 1024 * 1024)


def node_agent_operation(operation, max_size):
    auth = request.headers.get("Authorization", "")
    match = re.fullmatch(r"Bearer ([a-f0-9]{24}\.[A-Za-z0-9_-]{43})", auth)
    if not request.is_secure or not match:
        return jsonify(error="Invalid node credentials."), 401
    if not request.content_length or request.content_length > max_size:
        return jsonify(error="Invalid node report."), 400
    request.max_content_length = max_size
    try:
        body = json_body()
        fields = {name: body.get(name) for name in ("revision", "certificate_expires", "vpn_ready", "telemetry",
                                                     "checks", "version", "update_status")}
        payload = fields if operation == "sync_node" else {"usage": body}
        result = helper({"op": operation, "key": match[1], **payload})
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired):
        return jsonify(error="Node synchronization is temporarily unavailable."), 503
    if result is None:
        return jsonify(error="Invalid node credentials."), 401
    return jsonify(result)


@app.post("/api/restart")
@login_required
def api_restart():
    return api_operation({"op": "restart"})


@app.post("/api/check")
@login_required
def api_check():
    return api_operation({"op": "check"})


def bootstrap():
    import getpass
    username = input("Panel admin username: ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,32}", username):
        raise SystemExit("Use 3–32 letters, numbers, underscore or hyphen.")
    password = getpass.getpass("Panel admin password (any non-empty password): ")
    if not password or len(password) > 256 or '\n' in password or '\r' in password:
        raise SystemExit("Password must be non-empty and at most 256 characters.")
    con = db()
    try:
        con.execute("INSERT INTO admins(username,password_hash) VALUES(?,?) ON CONFLICT(username) DO UPDATE SET password_hash=excluded.password_hash", (username, generate_password_hash(password)))
        con.commit()
    finally:
        con.close()
    print("Admin account saved.")


if __name__ == "__main__" and len(os.sys.argv) > 1 and os.sys.argv[1] == "bootstrap":
    bootstrap()

