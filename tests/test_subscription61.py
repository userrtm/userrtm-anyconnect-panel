"""Exercise the customer landing pages with real CSS and no external network."""
from urllib.parse import urlsplit

import pytest

from test_personal59 import BASE, URL, private_web
from test_ui_browser import ROOT, browser, fits


HELP = {
    'tk': 'Bu abunalygy haýsy administratordan satyn alan bolsaňyz, şol administratora ýazyň.',
    'tr': 'Bu aboneliği hangi yöneticiden aldıysanız lütfen ona yazın.',
    'en': 'Please contact the administrator who provided your subscription.',
    'ru': 'Обратитесь к администратору, у которого вы приобрели подписку.',
}


def check_theme(page):
    assert page.locator('.portal-theme select').count() == 0
    assert page.locator('.portal-theme button').evaluate_all(
        'buttons => buttons.map(button => button.dataset.themeMode)') == ['auto', 'dark', 'light']

    def scheme(selected, effective):
        assert page.locator('.portal-theme [aria-pressed="true"]').get_attribute('data-theme-mode') == selected
        page.wait_for_function('s => getComputedStyle(document.body).colorScheme === s', arg=effective)

    scheme('auto', 'light')
    page.emulate_media(color_scheme='dark')
    scheme('auto', 'dark')
    page.locator('.portal-theme button[data-theme-mode="light"]').click()
    scheme('light', 'light')
    assert page.evaluate("localStorage.getItem('oc-setup-theme')") == 'light'
    page.reload()
    scheme('light', 'light')
    page.locator('.portal-theme button[data-theme-mode="dark"]').click()
    page.emulate_media(color_scheme='light')
    scheme('dark', 'dark')
    page.locator('.portal-theme button[data-theme-mode="auto"]').click()
    scheme('auto', 'light')
    page.emulate_media(color_scheme='dark')
    scheme('auto', 'dark')
    page.reload()
    scheme('auto', 'dark')


@pytest.mark.parametrize('width,height,lang,path', [
    (320, 780, 'ru', URL), (355, 582, 'tk', URL), (390, 780, 'tk', URL),
    (430, 780, 'tr', URL), (768, 780, 'en', URL), (390, 780, 'tk', '/setup'),
])
def test_customer_landing(browser, private_web, width, height, lang, path):
    _, client, data = private_web
    data.update(username='private_account_61', password='private_password_61', web_login_code='single_use_61')
    if width == 355:
        data.update(usage={'bytes': 999890000000, 'partial': True}, sessions=99, limit=100, complete=False)
    device = 'Android' if width == 355 else 'iPhone'
    page = browser.new_page(viewport={'width': width, 'height': height}, user_agent=device,
                            is_mobile=True, has_touch=True, color_scheme='light')
    page.set_default_timeout(4000)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def serve(route):
        target = urlsplit(route.request.url)
        if target.netloc != urlsplit(BASE).netloc or route.request.method != 'GET':
            errors.append('Unexpected external request or write')
            return route.abort()
        if target.path == '/static/style.css':
            return route.fulfill(path=ROOT/'static/style.css')
        response = client.get(target.path+'?'+target.query, base_url=BASE,
                              headers={'User-Agent': device, 'Accept-Language': lang})
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    page.context.route('**/*', serve)
    try:
        page.goto(BASE+path)
        assert page.locator('body').get_attribute('data-theme') == 'auto'
        assert page.locator('#setup-platform, .portal-guide').count() == 0
        choices = page.locator('.setup-app-choices a')
        assert [s.strip() for s in choices.all_inner_texts()] == [
            'Clavister OneConnect', 'Cisco Secure Client', 'OpenConnect']
        if width == 355:
            # Available viewport with the browser's top and bottom bars showing.
            assert page.evaluate('document.documentElement.scrollHeight <= innerHeight')
            heights = choices.evaluate_all('rows => rows.map(row => row.offsetHeight)')
            assert min(heights) >= 44 and max(heights) - min(heights) <= 1
            for selector in ('.setup-language summary', '#setup-support'):
                box = page.locator(selector).bounding_box()
                assert box and 0 <= box['y'] < box['y'] + box['height'] <= height
        if lang == 'tk' and path == URL:
            check_theme(page)
            assert page.evaluate('document.documentElement.scrollHeight <= innerHeight')
        fits(page)
        html = page.content()
        for field in ('username', 'password', 'web_login_code', 'profile_token'):
            assert data[field] not in html
        assert page.locator('.setup-brand img').count() == 1
        assert page.locator('.setup-app-choices img').count() == 3
        assert page.locator('.setup-brand img, .setup-app-choices img').evaluate_all(
            'icons => icons.every(img => img.naturalWidth > 0 && img.clientWidth > 0)')
        if path == URL:
            page.locator('.subscription-card summary').click()
            devices = page.locator('#subscription-devices')
            assert devices.is_visible() and 'SM-S931' in devices.inner_text()
            fits(page)
        else:
            assert page.locator('.subscription-card').count() == 0

        support = page.locator('button#setup-support')
        dialog = page.locator('dialog#setup-contact')
        assert not dialog.is_visible()
        support.click()
        assert dialog.is_visible() and HELP[lang] in dialog.inner_text()
        fits(page)
        page.keyboard.press('Escape')
        dialog.wait_for(state='hidden')
        support.click()
        dialog.locator('button').first.click()
        dialog.wait_for(state='hidden')
        assert page.url == BASE+path
        assert not errors
    finally:
        page.close()


def test_device_picker_changes_only_the_guide(browser, private_web):
    web, client, _ = private_web
    page = browser.new_page(viewport={'width': 360, 'height': 780}, user_agent='iPhone')
    page.set_default_timeout(4000)

    def serve(route):
        target = urlsplit(route.request.url)
        if target.path == '/static/style.css':
            return route.fulfill(path=ROOT/'static/style.css')
        response = client.get(target.path+'?'+target.query, base_url=BASE,
                              headers={'User-Agent': 'iPhone', 'Accept-Language': 'tk'}, follow_redirects=True)
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    page.route('**/*', serve)
    try:
        page.goto(BASE+URL)
        page.locator('.setup-app-oneconnect').click()
        assert page.locator('#setup-platform').input_value() == 'ios'
        page.locator('#setup-platform').select_option('android')
        page.wait_for_url(BASE+URL+'?client=oneconnect&platform=android')
        page.locator('.setup-language summary').click()
        page.locator('.setup-language a[lang="tr"]').click()
        assert page.locator('html').get_attribute('lang') == 'tr'
        assert page.locator('#setup-platform').input_value() == 'android'
        assert page.locator('a[href*="play.google.com"]').is_visible()
        assert page.locator('a[href*="apps.apple.com"]').count() == 0
        assert web.helper.call_args.args[0]['skip_web_login'] is True
        page.locator('.setup-change-app').click()
        assert page.locator('#setup-platform').count() == 0
        page.locator('.setup-app-oneconnect').click()
        assert page.locator('#setup-platform').input_value() == 'android'
        page.locator('#setup-platform').select_option('auto')
        page.wait_for_url(BASE+URL+'?client=oneconnect&platform=auto')
        assert page.locator('a[href*="apps.apple.com"]').is_visible()
    finally:
        page.close()
