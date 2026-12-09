"""Build verify.html: one self-contained file (all CSS/JS inlined) that verifies an answer bundle
in the browser, talking only to the public Arc testnet RPC. Open it from disk (file://), no server needed.
Three example bundles are embedded, so opening one makes no request to the page's own origin.
usage: python build_verify_html.py   -> writes webdemo/verify.html and ../verify.html"""
import base64
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
S = HERE / "static"
ROOT = HERE.parent
read = lambda n: (S / n).read_text(encoding="utf-8")

# id -> (button label, bundle file, one line on what the verifier should find)
PRESETS = {
    "answer": ("Verified Answer (Arc + Replay)", "webdemo/data/example_bundle.json",
               "A genuine answer. Every check passes, and your browser replays the retrieval over the committed corpus."),
    "hidden": ("Dishonest Server (Hidden Source)", "experiments/demo/bundle_corpus_hide.json",
               "The server dropped the best trusted document before it committed the ranking. Every hash matches. The retrieval replay finds the missing document."),
    "news": ("Verified Live News", "news/examples/bundle_genuine.json",
             "A news answer. Each cited paragraph is inside a batch root registered on Arc, and the paragraphs were in the prompt committed before the model call."),
}
presets_json = json.dumps({k: {"label": l, "note": n, "bundle": json.loads((ROOT / f).read_text(encoding="utf-8"))}
                           for k, (l, f, n) in PRESETS.items()}, separators=(",", ":")).replace("<", "\\u003c")


def css_inline_fonts(css: str) -> str:
    """Embed the self-hosted OFL fonts as data: URIs so the file stays standalone."""
    return re.sub(r'url\("fonts/([^"]+)"\)', lambda m: 'url("data:font/woff2;base64,' + base64.b64encode((S / "fonts" / m.group(1)).read_bytes()).decode() + '")', css)

html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Verify an answer bundle · Arc testnet</title>
<!-- Fonts: Atkinson Hyperlegible Next and Mono (SIL Open Font License 1.1), embedded. Standalone verifier. Everything below is inlined; the only network requests go to https://rpc.testnet.arc.io and, for the retrieval replay, the committed corpus/model files on https://raw.githubusercontent.com (sha256-checked) -->
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src https://rpc.testnet.arc.io https://raw.githubusercontent.com">
<style>
{css_inline_fonts(read("ui.css"))}
.presets{{display:flex;flex-wrap:wrap;align-items:center;gap:8px 10px;font-size:14px;color:var(--muted)}}
.presets .chip{{border:0}}
.presets .chip[aria-pressed=true]{{background:var(--cobalt);color:#fff}}
.presets .file{{margin-left:auto}}
.pnote{{margin:10px 0 0;font-size:14px;color:var(--muted);max-width:68ch}}
</style>
</head>
<body>
<div class="wrap">
  <header class="top"><h1>Verify an answer</h1><p>Runs in this page. It talks only to rpc.testnet.arc.io and fetches the replay files from raw.githubusercontent.com, hash-checked.</p></header>
  <main class="main"><div class="presets" id="presets-bar" role="group" aria-label="Example bundles">Try live on Arc:
    {"".join(f'<button class="chip" data-p="{k}" aria-pressed="false">{l}</button>' for k, (l, _, _) in PRESETS.items())}
    <button class="file" id="zone" title="Or drop a bundle anywhere on this page">Verify a file</button></div>
  <p class="pnote" id="pnote"></p>
  <div id="thread" style="margin-top:32px"></div></main>
</div>
<div class="drop" id="drop">Drop to verify</div>
<script>
{read("noble-hashes.min.js")}
</script>
<script>
{read("replay.js")}
</script>
<script>
{read("arcverify.js")}
</script>
<script>
{read("newsverify.js")}
</script>
<script type="application/json" id="presets">{presets_json}</script>
<script>
{read("ui.js")}
</script>
<script>
const thread = document.getElementById("thread"), P = JSON.parse(document.getElementById("presets").textContent);
VUI.initFileInput(thread, document.getElementById("zone"), document.getElementById("drop"));
function preset(id) {{
  const p = P[id]; if (!p) return;
  document.querySelectorAll("[data-p]").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.p === id)));
  document.getElementById("pnote").textContent = p.note; thread.innerHTML = "";
  return VUI.openBundle(thread, JSON.parse(JSON.stringify(p.bundle)), p.label);
}}
document.querySelectorAll("[data-p]").forEach((x) => (x.onclick = () => preset(x.dataset.p)));
// ?preset=<id> picks the example to verify on load, ?empty=1 verifies nothing
const qs = new URLSearchParams(location.search);
if (!qs.has("empty")) preset(P[qs.get("preset")] ? qs.get("preset") : "answer");
</script>
</body>
</html>
"""
for out in (HERE / "verify.html", HERE.parent / "verify.html"):
    out.write_text(html, encoding="utf-8")
    print("wrote", out, len(html), "bytes")
