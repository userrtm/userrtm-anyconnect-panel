"""Mobile setup checks using only rendered Flask fixtures and Chromium."""
import re
from urllib.parse import urlsplit

import pytest

from test_personal59 import BASE, URL, private_web
from test_ui_browser import ROOT, browser


@pytest.mark.parametrize('width,lang,scheme', [(375, 'tr', 'light'), (320, 'ru', 'dark'),
                                               (390, 'tk', 'dark'), (360, 'en', 'light')])
def test_subscription_mobile(browser, private_web, width, lang, scheme):
    web, client, data = private_web
    page = browser.new_page(viewport={'width': width, 'height': 720}, is_mobile=True, has_touch=True,
                            user_agent='iPhone', color_scheme=scheme)
    page.set_default_timeout(4000)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{
        window.attempted = text;
        if(!window.allowCopy) throw new Error('denied');
    }}})""")

    def serve(route):
        target = urlsplit(route.request.url)
        if target.path == '/static/style.css':
            route.fulfill(path=ROOT/'static/style.css')
            return
        response = client.get(target.path+'?'+target.query, base_url=BASE,
                              headers={'User-Agent': 'iPhone', 'Accept-Language': lang})
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    page.route('**/*', serve)
    try:
        page.goto(BASE+URL+'?client=cisco')
        assert page.locator('#subscription-state').get_attribute('data-state') == 'online'
        assert page.locator('#subscription-count').inner_text() == '1 / 2'
        assert page.locator('#setup-password').get_attribute('type') == 'password'
        assert page.locator('#setup-combined').bounding_box()['y'] < 525
        assert page.evaluate('document.body.scrollWidth <= innerWidth')
        mode = 'dark' if scheme == 'light' else 'light'
        page.locator(f'.portal-theme button[data-theme-mode="{mode}"]').click()
        assert page.locator('body').get_attribute('data-theme') == mode
        page.locator('#setup-reveal').click()
        assert page.locator('#setup-password').get_attribute('type') == 'text'
        page.locator('#setup-reveal').click()
        page.locator('#setup-combined').click()
        assert page.evaluate('window.attempted') == 'fixture'
        assert page.locator('.setup-steps').inner_text() == web.SETUP_CARD_COPY[lang]['manual']
        assert page.url == BASE+URL+'?client=cisco'
        page.evaluate('window.allowCopy = true')
        page.locator('#setup-copy-password').click()
        assert page.locator('.setup-account .setup-copy-status').inner_text() == web.SETUP_LANGUAGES[lang]['copied']
        page.locator('.subscription-card summary').click()
        assert page.evaluate('document.body.scrollWidth <= innerWidth')
        assert page.locator('#subscription-devices li').count() == 2
        if lang == 'tk':
            assert re.fullmatch(r'\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}',
                                page.locator('#subscription-activity').inner_text())
        data.update(sessions=0, devices=[])
        page.evaluate('refreshSubscription()')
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
