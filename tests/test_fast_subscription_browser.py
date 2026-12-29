"""Hold the account sample while the actual mobile app chooser is in use."""
from urllib.parse import urlsplit

import pytest

from test_personal59 import BASE, private_web, URL
from test_ui_browser import browser, pw, ROOT


@pytest.mark.parametrize('result', [200, 503, 404])
def test_app_picker_opens_independently_of_usage(browser, private_web, result):
    web, client, data = private_web
    page = browser.new_page(viewport={'width':360,'height':800}, user_agent='Android',
                            is_mobile=True, has_touch=True)
    held, errors = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    def serve(route):
        url = urlsplit(route.request.url)
        assert url.netloc == urlsplit(BASE).netloc and route.request.method == 'GET'
        if url.path == '/static/style.css':
            return route.fulfill(path=ROOT/'static/style.css')
        assert url.path == URL
        if url.query == 'status=1':
            held.append(route)
            return
        assert not url.query
        web.helper.return_value = dict(pending_usage=True, limit=2, expires_at=data['expires_at'])
        response = client.get(URL, base_url=BASE, headers={'Accept-Language':'tr'})
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)
    page.route('**/*', serve)
    try:
        with page.expect_request(BASE + URL + '?status=1'):
            page.goto(BASE+URL)
        choices = page.locator('.setup-app-choice')
        pw.expect(choices).to_have_count(2)
        pw.expect(choices.last).to_be_visible()
        assert len(held) == 1
        assert page.inner_text('#subscription-count') == '—/2'
        assert page.inner_text('#subscription-usage') == '—'
        assert page.inner_text('#subscription-time') not in ('', '—')
        assert 'fixture' not in page.content() and 'setup-password' not in page.content()
        response = web.setup_card(data, 'tr')
        held.pop().fulfill(status=result, json=response if result == 200 else {})
        if result == 200:
            pw.expect(page.locator('#subscription-count')).to_have_text('1/2')
            pw.expect(page.locator('#subscription-usage')).to_have_text(response['used'])
        elif result == 404:
            pw.expect(choices).to_have_count(0)
            pw.expect(page.locator('.setup-card')).to_have_text(web.SETUP_CARD_COPY['tr']['unavailable'])
        else:
            page.wait_for_load_state('networkidle')
            pw.expect(choices).to_have_count(2)
            assert page.inner_text('#subscription-count') == '—/2'
        assert not held and not errors
    finally:
        page.close()
