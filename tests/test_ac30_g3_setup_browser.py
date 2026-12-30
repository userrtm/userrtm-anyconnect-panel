"""Mobile setup on localhost fixtures. Block all external and native navigation."""
from urllib.parse import urlsplit

from test_personal59 import BASE, URL, private_web
from test_ui_browser import ROOT, browser, pw


def test_native_launch_and_background_checks_are_independent(browser, private_web):
    _, client, _ = private_web
    page = browser.new_page(viewport={'width': 360, 'height': 800}, user_agent='Android',
                            is_mobile=True, has_touch=True)
    page.set_default_timeout(5000)
    pending = []
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def serve(route):
        parts = urlsplit(route.request.url)
        assert parts.netloc == urlsplit(BASE).netloc
        if parts.path == '/static/style.css':
            return route.fulfill(path=ROOT / 'static/style.css')
        assert parts.path == URL
        if parts.query == 'status=1':
            pending.append(route)
            return
        response = client.get(URL + '?' + parts.query, base_url=BASE, headers={'User-Agent': 'Android'})
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    page.route('**/*', serve)
    page.add_init_script("""Object.defineProperty(navigator, 'userAgentData', {value:{
        platform:'Android', getHighEntropyValues:()=>new Promise(()=>{})
    }});""")
    try:
        page.goto(BASE + URL + '?client=openconnect')
        # Catch at document level, after the app link handler but before native navigation.
        prevented = page.locator('.setup-connect-openconnect').evaluate("""link => {
            let blocked;
            document.addEventListener('click', event => {
                blocked = event.defaultPrevented;
                event.preventDefault();
            }, {once:true});
            link.click();
            return blocked;
        }""")
        assert prevented is False
        with page.expect_request(BASE + URL + '?status=1'):
            page.evaluate('void Promise.all([refreshSubscription(), refreshSubscription()])')
        pw.expect(page.locator('#setup-password')).to_be_visible()
        assert len(pending) == 1
        pending.pop().fulfill(status=404, body='')
        pw.expect(page.locator('#setup-password, .setup-connect')).to_have_count(0)
        page.evaluate('void refreshSubscription()')
        assert not pending and not errors
    finally:
        page.close()


def test_chooser_refreshes_only_the_card_when_visible(browser, private_web):
    _, client, _ = private_web
    page = browser.new_page(viewport={'width': 360, 'height': 800}, user_agent='Android',
                            is_mobile=True, has_touch=True)
    page.set_default_timeout(5000)
    try:
        # Returning to the landing page must not fetch another copy of the whole page.
        page.route('**/*', lambda route: route.abort())
        page.set_content(client.get(URL, base_url=BASE).text)
        page.evaluate("""() => {
            window.requests = 0;
            window.vis = 'hidden';
            Object.defineProperty(document, 'visibilityState', {get:()=>window.vis});
            window.fetch = () => {
                ++window.requests;
                return new Promise(resolve => {window.finish = resolve;});
            };
            document.dispatchEvent(new Event('visibilitychange'));
            if (window.requests) throw new Error('hidden request');
            window.vis = 'visible';
            document.dispatchEvent(new Event('visibilitychange'));
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
        assert page.evaluate('window.requests') == 1
        page.evaluate('window.finish({status:404})')
        pw.expect(page.locator('.setup-app-choice')).to_have_count(0)
        page.evaluate('void refreshSubscription()')
        assert page.evaluate('window.requests') == 1
    finally:
        page.close()
