"""Use the real subscription template offline. Do not launch an external app."""
from urllib.parse import parse_qs, urlsplit

import pytest

from test_oneconnect60 import oneconnect_web
from test_personal59 import BASE, URL, private_web
from test_ui_browser import ROOT, browser


@pytest.mark.parametrize('width,lang,device,scheme', [
    (375, 'tr', 'iPhone', 'light'), (320, 'ru', 'iPhone', 'dark'),
    (390, 'tk', 'iPad', 'dark'), (360, 'en', 'Android', 'light'),
])
def test_oneconnect_mobile(browser, oneconnect_web, width, lang, device, scheme):
    web, client, data = oneconnect_web
    data.update(username='private_account', password='safe&<test>%', web_login_code='single-use',
                web_login_refresh_seconds=75, endpoints=[dict(host='vpn.example.test', port=8443)])
    page = browser.new_page(viewport={'width': width, 'height': 720}, is_mobile=True, has_touch=True,
                            user_agent=device, color_scheme=scheme)
    page.set_default_timeout(4000)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{
        writeText:async text => {
            if (window.denyCopy) throw new Error('denied');
            window.copied = text;
        }
    }})""")

    def serve(route):
        target = urlsplit(route.request.url)
        if target.netloc != urlsplit(BASE).netloc or route.request.method not in ('GET', 'HEAD'):
            errors.append('Unexpected external request or write')
            return route.abort()
        if target.path == '/static/style.css':
            return route.fulfill(path=ROOT/'static/style.css')
        response = client.open(target.path+'?'+target.query, method=route.request.method, base_url=BASE,
                              headers={'User-Agent': device, 'Accept-Language': lang})
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    page.route('**/*', serve)
    try:
        page.goto(BASE+URL)
        choices = page.locator('.setup-app-choices a')
        assert choices.count() == 3
        assert page.evaluate('document.body.scrollWidth <= innerWidth')
        choice = page.locator('.setup-app-oneconnect')
        assert 'OneConnect' in choice.inner_text()
        choice.click()
        assert parse_qs(urlsplit(page.url).query) == {'client': ['oneconnect']}
        assert page.locator('html').get_attribute('lang') == lang
        assert 'OneConnect' in page.locator('h1').inner_text()
        assert page.locator('#subscription-count, .subscription-card, #setup-reveal').count() == 0
        assert page.locator('a[href^="anyconnect:"],a[href^="openconnect:"],[data-openconnect]').count() == 0
        assert web.SETUP_LANGUAGES[lang]['external_control'] not in page.locator('body').text_content()
        store = 'play.google.com' if device == 'Android' else 'apps.apple.com'
        app_id = 'com.clavister.oneconnect' if device == 'Android' else 'id1565970099'
        assert page.locator(f'a[href^="https://{store}/"][href*="{app_id}"]').is_visible()

        add = page.locator('#oneconnect-add')
        assert add.is_visible() and add.bounding_box()['y'] < 600
        uri = add.get_attribute('href')
        assert uri == web.oneconnect_profile(data['endpoints'][0])['uri']
        assert page.locator('.one-keychain').is_visible() == (device != 'Android')
        assert page.evaluate('typeof window.copied === "undefined"')
        # Cancel only the browser's external handoff after the app's normal click handler ran.
        add.evaluate("""el => el.addEventListener('click', e => {
            window.nativeTap = !e.defaultPrevented;
            e.preventDefault();
        }, {once: true})""")
        add.click()
        assert page.evaluate('window.nativeTap && window.copied') == data['username']
        assert add.get_attribute('href') == uri
        assert page.evaluate('document.body.scrollWidth <= innerWidth')

        assert page.locator('#setup-password').get_attribute('type') == 'text'
        for field in ('username', 'password'):
            page.locator(f'[data-copy="setup-{field}"]').click()
            assert page.evaluate('window.copied') == data[field]
        assert page.locator('#setup-password').get_attribute('type') == 'text'
        page.evaluate('window.denyCopy = true')
        page.locator('#setup-copy-password').click()
        assert page.locator('#setup-password').evaluate(
            'el => document.activeElement === el && el.selectionStart === 0 && el.selectionEnd === el.value.length')
        page.evaluate('window.denyCopy = false')
        manual = page.locator('#setup-server-address')
        if not manual.is_visible():
            page.locator('details:not([open])').filter(has=manual).locator('summary').click()
        assert manual.input_value() == 'vpn.example.test'
        page.locator('[data-copy="setup-server-address"]').click()
        assert page.evaluate('window.copied') == 'vpn.example.test'
        image = page.locator('#oneconnect-qr img')
        assert image.get_attribute('src') is None
        page.locator('#oneconnect-qr summary').click()
        image.wait_for(state='visible')
        assert image.get_attribute('src') == page.evaluate("""uri => {
            const qr = panelQr(0, 'M');
            qr.addData(uri);
            qr.make();
            return qr.createDataURL(6, 24);
        }""", uri)
        assert page.evaluate('document.body.scrollWidth <= innerWidth')
        web.helper.side_effect = web.CustomerProfileNotFound()
        page.evaluate('refreshSubscription()')
        assert page.locator('#oneconnect-add, #setup-password').count() == 0
        assert page.locator('.setup-card').inner_text() == web.SETUP_CARD_COPY[lang]['unavailable']
        assert not errors
    finally:
        page.close()
