"""Exercise the customer landing pages with real CSS and no external network."""
from urllib.parse import urlsplit

import pytest

from test_personal59 import BASE, TOKEN, URL, private_web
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
        assert [s.strip() for s in choices.all_inner_texts()] == ['Cisco Secure Client', 'OpenConnect']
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
        assert page.locator('.setup-app-choices img').count() == 2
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


@pytest.mark.parametrize('path', [URL, '/setup'])
@pytest.mark.parametrize('lang', ['tk', 'ru', 'tr', 'en'])
def test_suspended_client_and_old_bookmarks_open_the_chooser(private_web, path, lang):
    web, client, data = private_web
    assert web.SETUP_CLIENTS == ('cisco', 'openconnect')
    data.update(username='private_account', password='private_pass', web_login_code='single-use-secret')
    if path == '/setup':
        web.helper.return_value = {key: data[key] for key in ('network', 'endpoints')}
    for device in ('iPhone', 'Android'):
        headers = {'User-Agent': device, 'Accept-Language': lang}
        for suffix in ('', '?client=oneconnect', '?client=oneconnect&retry=' + 'a' * 16):
            page = client.get(path + suffix, base_url=BASE, headers=headers)
            assert page.status_code == 200 and page.headers['Content-Language'] == lang
            assert 'oneconnect' not in page.text.lower() and 'id1565970099' not in page.text
            assert page.text.count('class="setup-app-choice ') == 2
            for app in ('cisco', 'openconnect'):
                assert f'href="{path}?client={app}"' in page.text
            for field in ('username', 'password', 'web_login_code', 'profile_token'):
                assert data[field] not in page.text
            assert ('class="subscription-card"' in page.text) == (path == URL)
            if path == URL:
                web.helper.assert_called_with(dict(op='customer_setup', token=TOKEN, include_usage=True,
                                                   skip_web_login=True))
            else:
                web.helper.assert_called_with({'op': 'profile'})
        changed = client.get(path + '?client=oneconnect&lang=' + lang, base_url=BASE, headers=headers)
        assert changed.status_code == 303 and changed.location == path


IOS_LINKS = {
    'cisco': ['https://apps.apple.com/app/id1135064690'],
    'openconnect': [],
}
PLAY = 'https://play.google.com/store/apps/details?id='
ANDROID_LINKS = {
    'cisco': [PLAY + 'com.cisco.anyconnect.vpn.android.avf'],
    'openconnect': [PLAY + 'com.github.digitalsoftwaresolutions.openconnect'],
}


@pytest.mark.parametrize('device,hint,links', [
    ('iPhone', '', IOS_LINKS), ('iPad', '', IOS_LINKS),
    ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) Mobile/15E148', '', IOS_LINKS),
    ('Mozilla/5.0 (Linux; Android 15)', '', ANDROID_LINKS),
    ('Mozilla/5.0', '"Android"', ANDROID_LINKS),
    ('Mozilla/5.0', '"iOS"', IOS_LINKS),
])
def test_store_selection_without_javascript(private_web, device, hint, links):
    _, client, _ = private_web
    headers = {'User-Agent': device, 'Sec-CH-UA-Platform': hint}
    stale = 'ios' if links == ANDROID_LINKS else 'android'
    for path in (URL, '/setup'):
        for app, expected in links.items():
            response = client.get(path, query_string={'client': app, 'platform': stale},
                                  base_url=BASE, headers=headers)
            assert response.status_code == 200
            html = response.get_data(as_text=True)
            assert 'oneconnect' not in html.lower()
            assert 'subscription-card' not in html and 'setup-summary' not in html
            assert 'setup-reveal' not in html and 'showPassword(' not in html
            assert ('id="setup-password"' in html) == (path == URL)
            assert 'setup-platform' not in html and 'platform=' + stale not in html
            assert html.count('class="setup-store ') == len(expected)
            for url in expected:
                assert f'href="{url}" rel="noreferrer"' in html
        response = client.get(path + '?client=cisco&platform=' + stale + '&lang=tk',
                              base_url=BASE, headers=headers)
        assert response.status_code == 303
        assert response.headers['Location'] == path + '?client=cisco'


MAC_UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/605.1.15'


@pytest.mark.parametrize('device,touch,expected', [
    ('iPhone', True, 'ios'), ('Android', True, 'android'),
    (MAC_UA, True, 'ios'), (MAC_UA, False, None), ('Windows NT', True, None),
])
def test_automatic_stores_and_preferences(browser, private_web, device, touch, expected):
    web, client, _ = private_web
    page = browser.new_page(viewport={'width': 360, 'height': 780}, user_agent=device, has_touch=touch)
    page.set_default_timeout(4000)
    if touch:
        page.add_init_script("Object.defineProperty(navigator,'maxTouchPoints',{value:5})")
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
                              headers={'User-Agent': device, 'Accept-Language': 'tk'}, follow_redirects=True)
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    page.route('**/*', serve)
    try:
        page.goto(BASE+URL+'?platform=android')
        page.locator('.portal-theme button[data-theme-mode="dark"]').click()
        for app in ('cisco', 'openconnect'):
            page.locator('.setup-app-'+app).click()
            assert page.url == BASE+URL+'?client='+app
            assert page.locator('#setup-platform, .portal-platform, .setup-card-header select').count() == 0
            assert page.locator('body').get_attribute('data-theme') == 'dark'
            stores = page.locator('a.setup-store')
            if expected == 'ios':
                links = IOS_LINKS[app]
            elif expected == 'android':
                links = ANDROID_LINKS[app]
            else:
                links = [] if app == 'openconnect' else IOS_LINKS[app] + ANDROID_LINKS[app]
            assert stores.evaluate_all('aa => aa.map(a => a.href)') == links
            assert stores.locator('strong').all_text_contents() == [
                'App Store' if 'apps.apple.com' in url else 'Google Play' for url in links]
            if app == 'cisco':
                page.locator('.setup-language summary').click()
                box = page.locator('.setup-language ul').bounding_box()
                assert box['x'] >= 0 and box['x'] + box['width'] <= 360
                page.locator('.setup-language a[lang="tr"]').click()
                assert stores.evaluate_all('aa => aa.map(a => a.href)') == links
                guides = page.locator('.setup-guide[data-platform][open]')
                assert guides.evaluate_all('els => els.map(el => el.dataset.platform)') == (
                    [expected] if expected else [])
            else:
                assert web.helper.call_args.args[0]['skip_web_login'] is True
            assert page.locator('html').get_attribute('lang') == 'tr'
            fits(page)
            page.locator('.setup-change-app').click()
            assert page.url == BASE+URL
        assert not errors
    finally:
        page.close()
