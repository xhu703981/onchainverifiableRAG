"""Headless check of the standalone verifier (verify.html) as GitHub Pages serves it and from file://.
usage: python parity/pages_check.py <url> <screens dir>
  url: http://localhost:PORT/ (a server over _site/) or file:///.../verify.html
Fails on any console error or CSP violation, on any request to the page's own origin after load,
or when a preset does not end in its expected state."""
import json, sys, time
from playwright.sync_api import sync_playwright

url, out = sys.argv[1], sys.argv[2]
tag = "file" if url.startswith("file:") else "http"
fails, report = [], {}
DONE = "[...document.querySelectorAll('.vf .how')].some(e => /^Checked in your browser|could not reach/.test(e.textContent))"
STATE = """() => ({ why: document.querySelector('.vf .why')?.textContent || '', how: document.querySelector('.vf .how')?.textContent || '',
  nodes: Object.fromEntries([...document.querySelectorAll('.vf .node')].map(n => [n.dataset.k, n.classList.contains('ok') ? 'ok' : n.classList.contains('bad') ? 'bad' : 'wait'])),
  all_pass: window.__lastVerify && window.__lastVerify.all_pass,
  groups: window.__lastVerify && Object.fromEntries(['header', 'model_call', 'corpus'].map(k => [k, (window.__lastVerify[k] || []).filter(x => x.ok === false).map(x => x.check)])),
  null_tx: window.__lastVerify && Object.values(window.__lastVerify.evidence).flat().filter(x => x.kind === 'rpc' && /Transaction/.test(x.req.method) && x.res.result === null).map(x => x.req.method + ' ' + x.req.params[0]),
  cites: window.__lastVerify && window.__lastVerify.citations.map(c => c.status || (c.checks.every(x => x.ok !== false) ? 'PASS' : 'FAIL')) })"""

def wait_for(js, timeout):
    # poll with evaluate. wait_for_function compiles its predicate with eval, and the page's CSP blocks eval
    end = time.time() + timeout
    while not pg.evaluate(js):
        if time.time() > end: raise TimeoutError(js)
        pg.wait_for_timeout(200)

def expect(name, cond, detail):
    if not cond: fails.append(f"{name}: {detail}")

with sync_playwright() as p:
    br = p.chromium.launch(headless=True)
    pg = br.new_page(viewport={"width": 1280, "height": 900})
    errors, own = [], []
    pg.add_init_script("addEventListener('securitypolicyviolation', e => console.error('CSP violation: ' + e.violatedDirective + ' ' + e.blockedURI))")
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.on("pageerror", lambda e: errors.append(str(e)))
    loaded = [False]
    def on_req(r):
        same = r.url.startswith("file:") if tag == "file" else r.url.startswith(url.rstrip("/"))
        if loaded[0] and same: own.append(r.url)
    pg.on("request", on_req)

    def wait_done(name):
        t0 = time.time(); wait_for(DONE, 240); pg.wait_for_timeout(2600)
        s = pg.evaluate(STATE); s["seconds"] = round(time.time() - t0, 1); report[name] = s; return s

    pg.goto(url); loaded[0] = True
    wait_for("!!document.querySelector('.vf .how') && /^Checking live/.test(document.querySelector('.vf .how').textContent)", 20)
    report["progress_sample"] = pg.evaluate("document.querySelector('.vf .how').textContent")
    s = wait_done("answer")
    expect("answer", s["all_pass"] is True and all(v == "ok" for v in s["nodes"].values()) and "Verified on Arc" in s["why"], s)
    expect("answer", "0 to our server" in s["how"], s["how"])
    pg.screenshot(path=f"{out}/{tag}_answer.png", full_page=True)

    pg.click("[data-p=hidden]"); s = wait_done("hidden")
    bad = [k for k, v in s["nodes"].items() if v != "ok"]
    expect("hidden", bad == ["c"] and not s["groups"]["header"] and not s["groups"]["model_call"] and all(c == "PASS" for c in s["cites"]), s)
    expect("hidden", s["groups"]["corpus"] and all(c.startswith("C5 replaying") for c in s["groups"]["corpus"]), s["groups"])
    expect("hidden", "0 to our server" in s["how"], s["how"])
    pg.screenshot(path=f"{out}/{tag}_hidden.png", full_page=True)

    pg.click("[data-p=news]"); s = wait_done("news")
    expect("news", s["all_pass"] is True and all(v == "ok" for v in s["nodes"].values()) and "0 to our server" in s["how"], s)
    pg.screenshot(path=f"{out}/{tag}_news.png", full_page=True)

    pg.click("[data-p=answer]"); wait_done("answer_again")
    pg.click("[data-a=tamper]"); pg.click("[data-m=char]"); s = wait_done("tamper_passage")
    expect("tamper", s["nodes"].get("s0") == "bad" and "tampered" in s["why"], s)
    pg.click(".vf .node[data-k=s0]"); pg.wait_for_timeout(300)
    report["drawer_has_rpc"] = pg.evaluate("(document.querySelector('.vf .det')?.textContent || '').includes('cast')")
    expect("drawer", report["drawer_has_rpc"], "evidence drawer has no cast command")
    pg.screenshot(path=f"{out}/{tag}_tamper.png", full_page=True)

    loaded[0] = False; pg.goto(url + ("&" if "?" in url else "?") + "empty=1"); loaded[0] = True; pg.wait_for_timeout(1500)
    report["empty_turns"] = pg.evaluate("document.querySelectorAll('#thread .turn').length")
    expect("empty", report["empty_turns"] == 0, report["empty_turns"])
    loaded[0] = False; pg.goto(url + ("&" if "?" in url else "?") + "preset=hidden"); loaded[0] = True
    s = wait_done("url_preset_hidden"); expect("url preset", s["nodes"].get("c") == "bad", s["nodes"])

    report["console_errors"], report["own_origin_requests"] = errors, own
    expect("console", not errors, errors); expect("own origin", not own, own)
    br.close()

for k in ("answer", "hidden", "news", "tamper_passage", "url_preset_hidden"):
    s = report[k]; print(f"{tag} {k:18} {s['seconds']:6}s why={s['why'][:70]!r} bad={[n for n, v in s['nodes'].items() if v != 'ok']}")
print(f"{tag} progress: {report['progress_sample']!r}")
print(f"{tag} how: {report['answer']['how']!r}")
print(f"{tag} console errors: {len(report['console_errors'])}, own-origin requests after load: {len(report['own_origin_requests'])}, empty=1 turns: {report['empty_turns']}")
print("FAIL\n  " + "\n  ".join(map(str, fails)) if fails else f"{tag}: ALL CHECKS PASS"); sys.exit(1 if fails else 0)
