"""Mobile setup checks using only rendered Flask fixtures and Chromium."""
import re
from urllib.parse import urlsplit

import pytest

from test_personal59 import BASE, TOKEN, URL, private_web
from test_ui_browser import ROOT, browser


@pytest.mark.parametrize('width,lang,scheme', [(375, 'tr', 'light'), (320, 'ru', 'dark'),
                                               (390, 'tk', 'dark'), (360, 'en', 'light')])
def test_subscription_mobile(browser, private_web, width, lang, scheme):
    web, client, data = private_web
    page = browser.new_page(viewport={'width': width, 'height': 720}, is_mobile=True, has_touch=True,
                            user_agent='iPhone', color_scheme=scheme)
    page.set_default_timeout(4000)
    errors, status_methods = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{
        window.attempted = text;
        if(!window.allowCopy) throw new Error('denied');
    }}});
    const schedule = window.setTimeout;
    window.setTimeout = (fn, delay, ...args) => {
        if (fn.name === 'refreshSubscription' && delay === 30000) window.validityTimer = fn;
        return schedule(fn, delay, ...args);
    };""")

    def serve(route):
        target = urlsplit(route.request.url)
        if target.netloc != urlsplit(BASE).netloc or route.request.method not in ('GET', 'HEAD'):
            errors.append('Unexpected external request or write')
            return route.abort()
        if target.query == 'status=1':
            status_methods.append(route.request.method)
        if target.path == '/static/style.css':
            route.fulfill(path=ROOT/'static/style.css')
            return
        response = client.open(target.path+'?'+target.query, method=route.request.method, base_url=BASE,
                               headers={'User-Agent': 'iPhone', 'Accept-Language': lang})
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    page.route('**/*', serve)
    try:
        for app in ('cisco', 'openconnect'):
            page.goto(BASE + URL + '?client=' + app)
            assert page.locator('.setup-summary, .subscription-card, #subscription-state, #subscription-time, '
                                '#subscription-usage, #subscription-count, #subscription-devices').count() == 0
            assert 'SM-S931' not in page.content()
            assert page.locator('#setup-reveal, .setup-eye-line').count() == 0
            password = page.locator('#setup-password')
            assert password.is_visible() and password.input_value() == data['password']
            assert password.evaluate("el => el.readOnly && el.type === 'text' && el.autocomplete === 'off'")
            assert page.evaluate('document.body.scrollWidth <= innerWidth')
            mode = 'dark' if scheme == 'light' else 'light'
            page.locator(f'.portal-theme button[data-theme-mode="{mode}"]').click()
            assert page.locator('body').get_attribute('data-theme') == mode
            if app == 'cisco':
                assert page.locator('#setup-combined').bounding_box()['y'] < 525
                page.locator('#setup-combined').click()
                assert page.evaluate('window.attempted') == data['password']
                assert page.locator('.setup-steps').inner_text() == web.SETUP_CARD_COPY[lang]['manual']
                assert page.url == BASE + URL + '?client=cisco'
            # Clipboard access denied: make the already visible password selectable by hand.
            page.locator('#setup-copy-password').click()
            assert password.evaluate(
                'el => document.activeElement === el && el.selectionStart === 0 && el.selectionEnd === el.value.length')
            page.evaluate('window.allowCopy = true')
            page.locator('#setup-copy-password').click()
            assert page.locator('.setup-account .setup-copy-status').inner_text() == web.SETUP_LANGUAGES[lang]['copied']
            assert page.evaluate('window.attempted') == data['password']
            assert password.get_attribute('type') == 'text'
            # Visible credentials must still disappear if the token is revoked.
            page.evaluate('window.validityTimer()')
            assert status_methods[-1] == 'HEAD'
            web.helper.assert_called_with({'op': 'customer_status', 'token': TOKEN, 'check_only': True})
            assert password.is_visible()
            web.helper.side_effect = web.CustomerProfileNotFound()
            page.evaluate('refreshSubscription()')
            assert status_methods[-1] == 'HEAD' and password.count() == 0
            assert page.locator('.setup-card').inner_text() == web.SETUP_CARD_COPY[lang]['unavailable']
            web.helper.side_effect = None

        page.goto(BASE + URL)
        assert page.locator('#subscription-state').get_attribute('data-state') == 'online'
        assert page.locator('#subscription-count').inner_text() == '1/2'
        page.locator('.subscription-card summary').click()
        assert page.evaluate('document.body.scrollWidth <= innerWidth')
        assert page.locator('#subscription-devices li').count() == 2
        if lang == 'tk':
            assert re.fullmatch(r'\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}',
                                page.locator('#subscription-activity').inner_text())
        data.update(sessions=0, devices=[])
        page.evaluate('refreshSubscription()')
        assert status_methods[-1] == 'GET'
        assert page.locator('#subscription-state').get_attribute('data-state') == 'offline'
        web.helper.side_effect = RuntimeError('busy')
        page.evaluate('refreshSubscription()')
        assert page.locator('#subscription-state').get_attribute('data-state') == 'unknown'
        assert page.locator('#subscription-usage').inner_text() == '—'
        web.helper.side_effect = web.CustomerProfileNotFound()
        page.evaluate('refreshSubscription()')
        assert page.locator('#setup-password').count() == 0
        assert page.locator('.setup-card').inner_text() == web.SETUP_CARD_COPY[lang]['unavailable']
        assert not errors
    finally:
        page.close()
