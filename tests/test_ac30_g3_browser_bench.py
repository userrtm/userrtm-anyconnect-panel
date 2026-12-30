"""Opt-in browser timings. Run as a script with --before ../before --output ../browser.

No live HTTP or VPN services. The harness times actual dashboard events and forced
layout in Chromium, excluding network, fixture generation, paint and animations.
"""
import argparse
import json
import math
import os
import statistics
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit


MOCK = r"""(() => {
  localStorage.setItem('oc-customer-refresh', '0');
  localStorage.setItem('oc-customer-page-size', '25');
  const count = __SIZE__;
  const node_directory = Array.from({length: 12}, (_, i) => ({
    id: String(i).padStart(24, '0'), name: 'Server ' + i,
    host: 'server' + i + '.example.test', ready: true, eligible: true, registered_at: i
  }));
  const tunnel_policy = {revision:'a'.repeat(64), hook_ready:true, gateways:[
    {id:'east', domain:'east.example.test', ready:true, managed:true, eligible:true}
  ]};
  const usage = {};
  const users = Array.from({length:count}, (_, index) => {
    const i = index * 7919 % count;
    const username = 'acct' + String(i).padStart(6,'0');
    if (!(i%100)) usage[username] = {sessions:1, download:10000, upload:500};
    return {username, created_at:1700000000-i, expires_at:2100000000-i,
      group:i%4 ? 'Standard' : 'VIP', status:'active', max_same_clients:2, tunnel:'east',
      profile_token:String(i).padStart(43,'0'), favorite_id:String(i).padStart(64,'0')};
  });
  // Keep the 100k bootstrap fixture in memory once. No timing includes initial JSON transfer.
  const snapshot = extra => {
    const response = new Response(null, {headers:extra});
    response.json = async () => ({users, tunnel_policy, node_directory,
      settings:{domain:'panel.example.test', auth_file_exists:true}, service:{active:'active'}});
    return response;
  };
  window.bench = {unchanged:0, releases:0, unexpected:[]};
  const headers = {'ETag':'"g3"', 'Content-Type':'application/json'};
  window.fetch = async (path, opts={}) => {
    const read = new Headers(opts.headers);
    if ((opts.method || 'GET') !== 'GET') bench.unexpected.push(path);
    else if (path === '/api/state') {
      return snapshot({'X-Customer-ETag':headers.ETag});
    } else if (path === '/api/customers') {
      if (read.get('If-None-Match') === headers.ETag) {
        bench.unchanged++;
        return new Response(null, {status:304, headers});
      }
      return snapshot(headers);
    } else if (path === '/api/telemetry') {
      return Response.json({server_time:Date.now()/1000, users:usage, available:true, recording:true});
    } else if (path === '/api/update') return Response.json({available:false});
    else if (path === '/api/nodes/access' && read.has('X-Customer-Ref')) {
      const favorite_id = read.get('X-Customer-Ref');
      const username = 'acct' + favorite_id.slice(-6);
      return new Promise(resolve => {
        bench.release = () => {
          delete bench.release;
          bench.releases++;
          resolve(Response.json({revision:'c'.repeat(64), nodes:node_directory,
            customers:[{username,favorite_id,nodes:[],tunnels:['east'],general:false}]}));
        };
      });
    } else bench.unexpected.push(path);
    return Response.json({}, {status:400});
  };
})();"""

RUN = r"""async i => {
  const check = (v, msg) => {if (!v) throw new Error(msg);};
  const layout = () => document.body.getBoundingClientRect();
  const measure = f => {
    layout();
    const start = performance.now();
    f();
    layout();
    return performance.now() - start;
  };
  const search = (el, text) => {
    el.value = text;
    el.dispatchEvent(new Event('input'));
  };
  const pause = ms => new Promise(resolve => setTimeout(resolve,ms));
  const t = {};
  const input = $('#customer-search');
  // Time a new sort and empty DOM, then exercise the loaded snapshot's normal page cache.
  const users = cachedState.users.slice();
  $('#users-body').replaceChildren();
  t.list = measure(() => renderUsers(users));
  t.search = measure(() => search(input, 'Standard'));
  t.page = measure(() => goToCustomerPage(2));
  const row = $('#users-body').children[6];
  check(customerPage === 2 && customerRows.get(row).group === 'Standard', 'filter/page');
  row.scrollIntoView({block:'center',behavior:'instant'});
  t.row = measure(() => row.querySelector('summary').click());
  check(row.open && row.querySelector('.customer-expanded').getClientRects().length, 'toolbar');
  const toggle = row.querySelector('[data-menu-toggle]');
  toggle.click();
  t.access = measure(() => row.querySelector('[data-action=server-access]').click());
  const editor = row.querySelector('.customer-access');
  const save = editor.querySelector('[data-access-save]');
  const filter = editor.querySelector('input[type=search]');
  const list = editor.querySelector('.customer-access-list');
  check(bench.release && save.disabled && list.children.length === 13, 'unverified access');
  search(filter, 'Server');
  if (!i) await pause(250);
  check(save.disabled && list.children.length === 12, 'delayed verification');
  bench.release();
  for (let step=0; step<100 && save.disabled; step++) await pause(1);
  check(!save.disabled && filter.value === 'Server', 'verified access');
  const chosen = list.querySelector('input');
  chosen.click();
  list.scrollTop = 42;
  const top = list.scrollTop;
  const y = window.scrollY;
  await refreshTelemetry();
  check(top > 0 && list.scrollTop === top && window.scrollY === y &&
        input.value === 'Standard' && filter.value === 'Server' &&
        chosen.isConnected && chosen.checked && row.open, 'draft/scroll');
  editor.querySelector('[data-access-cancel]').click();
  toggle.click();
  const previous = bench.unchanged;
  const start = performance.now();
  const [synced, live] = await Promise.all([syncCustomers(), refreshTelemetry()]);
  layout();
  t.refresh = performance.now() - start;
  check(synced && live && bench.unchanged === previous+1 && row.open &&
        row.isConnected && input.value === 'Standard' && window.scrollY === y, '304/scroll');
  $('.nav-link[href="#logs"]').click();
  $('#panel-menu summary').click();
  t.menu = measure(() => $('.nav-link[href="#customers"]').click());
  check(document.body.dataset.view === 'customers' &&
        document.documentElement.scrollWidth <= innerWidth, 'menu/layout');
  search(input, '');
  check(!bench.unexpected.length && bench.releases === i+1, JSON.stringify(bench));
  return t;
}"""


@contextmanager
def dashboard(browser, root, size, width):
    from jinja2 import Environment, FileSystemLoader

    html = Environment(loader=FileSystemLoader(root / "templates"), autoescape=True)
    index = html.get_template("index.html").render(
        csrf="mock", panel_version="bench",
        url_for=lambda endpoint, filename="", **kw: "/static/" + filename if endpoint == "static" else "/" + endpoint)
    mobile = width < 600
    page = browser.new_page(viewport={"width": width, "height": 800 if mobile else 960},
                            is_mobile=mobile, has_touch=mobile, reduced_motion="reduce")
    errors = []

    def fixture(route):
        url = urlsplit(route.request.url)
        if url.hostname != "panel.example.test" or route.request.method != "GET":
            errors.append("Unexpected request")
            return route.abort()
        if url.path == "/":
            return route.fulfill(content_type="text/html", body=index)
        if url.path in ("/static/app.js", "/static/style.css"):
            return route.fulfill(path=root / url.path[1:])
        return route.fulfill(status=204)

    try:
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.route("**/*", fixture)
        page.add_init_script(MOCK.replace("__SIZE__", str(size)))
        page.goto("https://panel.example.test/")
        if not page.evaluate('async () => {await openingState; return syncCustomers({force:true});}'):
            raise RuntimeError('Initial list unavailable')
        yield page
        if errors:
            raise RuntimeError(errors)
    finally:
        page.close()


def summarize(samples):
    metrics = {}
    for label in samples[0]:
        data = sorted(row[label] for row in samples)
        metrics[label] = [round(statistics.median(data), 3), round(data[math.ceil(.95 * len(data)) - 1], 3)]
    return metrics


def main():
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True, help="Pristine checkout")
    parser.add_argument("--output", type=Path, required=True, help="Prefix for -before.json and -after.json")
    parser.add_argument("--rounds", type=int, default=20)
    sizes = [100, 10000, 100000]
    parser.add_argument("--sizes", type=int, nargs="+", choices=sizes, default=sizes)
    parser.add_argument("--widths", type=int, nargs="+", default=[360, 1440])
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_EXECUTABLE"),
                                     args=["--disable-gpu", "--disable-dev-shm-usage",
                                           "--renderer-process-limit=1", "--js-flags=--max-old-space-size=320"])
        after = Path(__file__).resolve().parents[1]
        result = {k: dict(chromium=browser.version, rounds=args.rounds, results=[]) for k in ("before", "after")}
        for size in args.sizes:
            for width in args.widths:
                samples = {"before": [], "after": []}
                # Counterbalance load across checkouts. Keep one renderer at a time
                # even when testing two large account directories.
                pair = [("before", args.before.resolve()), ("after", after)]
                for count in (args.rounds - args.rounds // 2, args.rounds // 2):
                    if count:
                        for name, root in pair:
                            with dashboard(browser, root, size, width) as page:
                                samples[name].extend(page.evaluate(RUN, i) for i in range(count))
                    pair.reverse()
                for name, data in samples.items():
                    metrics = summarize(data)
                    print(name, size, width, metrics, flush=True)
                    result[name]["results"].append(dict(width=width, users=size, median_p95_ms=metrics, samples=data))
                    Path(f"{args.output}-{name}.json").write_text(json.dumps(result[name], indent=2) + "\n")
        browser.close()


if __name__ == "__main__":
    main()
