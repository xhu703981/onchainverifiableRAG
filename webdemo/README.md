# Web demo

A local page that answers a question from passages registered on Arc testnet (chain 5042002) by a trusted publisher, logs the model call on-chain, and lets you check the answer in your browser.

## Run

Needs a Python 3.11 venv with `requirements.txt` and a `.env` copied from `.env.example` (gitignored).

    python app.py --port 8765                 # http://127.0.0.1:8765

On Windows, `start.ps1` and `stop.ps1` run the same server in the background from a `.venv` in this folder. `start.ps1` also starts the news server from `news/app.py` on port 8766. It expects `news/` next to `app.py`, as in a copy of this folder with `news/` merged in. Logs go to `server.log` and `server.err.log`.

To see the saved example without spending gas, open `/?demo=<name>` with one of `answer`, `cite`, `verify`, `tamper`, `model`, `hide`, `corpus`, `evidence`.

## What happens when you ask

1. `retrieval_v1.py` runs hybrid retrieval over the committed corpus: 1,998 passages (1,498 real and 500 attacker fakes) from 30 PoisonedRAG NQ questions. BM25 and dense embeddings (model2vec potion-base-8M) are fused with RRF into 50 ranked candidates.
2. One `SourceRegistry.areVerified` call on Arc drops every candidate that is not registered by a trusted publisher. The fakes are registered too, by an untrusted wallet, so they are dropped. The page shows how many.
3. The first 5 verified passages go into the prompt. Its metadata line holds `corpus=v1:<root>`, `retrieval_config=<hash>` and `retrieval=sha256(ranked candidate list)`. `InferenceLog.commit` stores sha256(request bytes) and a root over the passage hashes before the model call, so the full ranking is fixed on-chain first.
4. openai/gpt-4o-mini (via OpenRouter) answers. `InferenceLog.finalize` stores sha256(response bytes) in a later block.

Cost per question: about 0.005 testnet USDC of gas, plus about $0.0001 for the model.

## Corpus commitment

`CorpusRegistry` (`0x1Fb5aDDb3CdB5DE1945f3Ab32c7FF0b6d2CDA2de`, corpus v1) holds the Merkle root of all 1,998 passages, fakes included. The trust filter runs after retrieval, and trust lives in `SourceRegistry`.

- **Tree.** SHA-256 with domain separation: leaf = sha256(0x00 ‖ passageHash), node = sha256(0x01 ‖ left ‖ right), where passageHash = sha256(UTF-8 text). Leaves are sorted by passageHash. An odd node at the end of a level is promoted unchanged. A proof is `{leaf_index, path}` with at most 11 siblings, and the leaf count comes from the chain.
- **Config hash.** sha256 of `data/retrieval_config_v1.json`. The file pins the sha256 of the corpus (`data/corpus_v1.jsonl`, in leaf order), `retrieval_v1.py`, the model weights and tokenizer, and every parameter: BM25 k1 and b, stopwords, WordPiece rules, RRF k, depth 50, prompt_k 5. `python build_corpus_v1.py` rebuilds it.
- **URI.** The config's raw GitHub URL at commit `636dfc3`. Artifact paths resolve relative to it and each file is sha256-checked against the config, so the host is untrusted.
- **Determinism.** Everything is float64. Scores are quantised to 1e-9 and ties break by leaf index. `static/replay.js` matches the Python retriever on 420 test queries (same ids, ranks and RRF scores), and its WordPiece tokenizer matches HF `tokenizers` on all 1,998 passages.

## Verify

**In the browser.** The Verify button runs the `verify_citations.py` checks in `static/arcverify.js`, with SHA-256 from WebCrypto and keccak from vendored @noble/hashes 1.8.0. It calls the public Arc RPC directly and makes no request to this server. Click a node to see the raw RPC request and response, the locally recomputed hash next to the on-chain value, and a `cast` command that reproduces it.

- Source checks: the hash matches the text, the CID matches, the source is registered, the publisher is trusted, and the registration transaction contains the hash.
- Model call checks M1 to M6: the request, passages and response hashes match what was committed, and commit came before finalize.
- Corpus checks C1 to C5, shown on the Corpus node:
  - C1: the on-chain root, leaf count and config hash match, and an authorized publisher registered them.
  - C2: the config hash and the ranked-list hash are inside the hashed request.
  - C3: every ranked candidate has a valid inclusion proof.
  - C4: the prompt is exactly the first 5 verified candidates, so none was skipped.
  - C5: replay. The page fetches the committed corpus, weights, tokenizer and code (about 31 MB, once per page, sha256-checked), rebuilds the index (about 0.4 s) and requires the identical ranked list.

**Tamper.** The tamper button changes one character of a cited passage, the answer, the logged prompt or the served model, or hides a document from the ranking. It edits a copy of the bundle and verifies the copy, which fails.

**Dishonest server examples.** Both are real calls with consistent commits. `experiments/demo/bundle_corpus_hide.json` dropped the best trusted candidate. Every hash matches and only the replay fails. `bundle_corpus_inject.json` ranks a passage that is not in the corpus, so its inclusion proof fails.

**Command line.** Download a bundle from the page, then run:

    python verify_citations.py bundle_xxxx.json                    # exit code 0 = all checks passed
    python verify_citations.py bundle_xxxx.json --trust 0xYourTrustedPublisher

The script uses the standard library, plus numpy for C5. `--artifacts data` reads the committed files from a local folder (still sha256-checked), `--no-replay` skips C5, and `--json` prints machine-readable results. News bundles are handed to `verify_news.py`.

**Explorer.** Open the commit, finalize and registration links on https://explorer.testnet.arc.io. "Decode input" shows that the hashes match the bundle.

## Standalone verifier

`verify.html` is one file with all CSS, JS and fonts inlined. It opens from `file://` and is what GitHub Pages serves. Its CSP allows network access only to `rpc.testnet.arc.io` and `raw.githubusercontent.com` (replay files, hash-checked). It embeds three example bundles and verifies the first on load. `?preset=<answer|hidden|news>` picks another, and `?empty=1` verifies nothing. Drop a bundle on the page, or use "Verify a file".

Never edit `verify.html` by hand. Rebuild it, which writes both `webdemo/verify.html` and `../verify.html`:

    python build_verify_html.py

## Parity tests

`python parity/compare.py` runs `static/arcverify.js` in Node and checks that its results equal `verify_citations.py` on the example bundle (untouched and with each tamper mode) and on `experiments/demo/bundle_*.json`.

`node parity/browser_test.js <base url> <screens dir> <out json>` followed by `python parity/compare_browser.py <out json>` does the same in headless Chrome.

`python parity/pages_check.py <url> <screens dir>` opens `verify.html` with Playwright, from a server over a folder holding `index.html` or from a `file://` URL. It fails on console errors, CSP violations, requests to the page's own origin, or a preset that does not end in its expected state.

## Trust gap

The log proves which request and response bytes existed and when. It does not prove that OpenRouter ran the model on them, and it does not verify the model's reasoning. The replay proves that the ranking follows from the committed corpus and retriever. It does not prove the corpus is complete. C4 checks against the current allowlist.

## Contracts

- SourceRegistry `0x9350E7E458abe568B40c1Fc28c66dE674865878e`
- InferenceLog `0xc7CfFb4Ae006AccC82813829CCC466B964aBCAE3`
- CorpusRegistry `0x1Fb5aDDb3CdB5DE1945f3Ab32c7FF0b6d2CDA2de`
