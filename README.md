<img src="assets/community-banner.png" alt="Learning and creating in the AI era" width="680">

<table><tr><td width="180"><img src="assets/wechat.jpg" alt="WeChat community QR code" width="156"></td><td>Scan the QR code to join our lifelong learning community and discussion groups.<br>Let's exchange ideas about AI, knowledge management, and productivity tools.<br>WeChat Official Account: 湖畔的赛博格 (same name).</td></tr></table>

---

# BOAT Paper Downloader

English | [简体中文](README.zh-CN.md)

Turn a list of DOIs into local paper full texts. The downloader tries open-access, publisher and browser-assisted routes, saves valid PDFs, converts successful downloads to Markdown through local MinerU by default, and reports unresolved items.

This is the public distribution of the author's `paper-downloader` Skill. The repository and public Skill use `boat-paper-downloader`; script names, result schemas and `p0_import_source: paper-downloader` retain their existing identifiers for compatibility.

The full edition now replaces the earlier reduced distribution in this same repository, including persistent site memory, reviewed route ranking and the publisher strategy playbook. Each installation starts with its own empty history.

## Features and limits

- Download PDFs for one DOI or a batch of DOIs.
- Race open-access and publisher HTTP requests, then fall back to existing configured proxies and bounded browser assistance. The source retains a final Sci-Hub fallback.
- Validate PDFs and record failures or steps requiring human interaction. Availability is not guaranteed.
- Keep per-run attempt traces for diagnosis; PDF acquisition still requires identity and completeness review before library intake.
- Persist site observations across tasks, generate per-host notes and use reviewed outcomes to rank existing HTTP candidates for the same host and access context.
- Convert successful PDFs into same-stem Markdown with accompanying `images/` assets.
- Optionally rename papers, review duplicates, maintain a SQLite index and collections, or produce interleaved English/Chinese translations.

Downloads stay in the requested output directory by default. Formal library intake requires an explicit option and the user's own library policies. Institutional access requires the user's own valid permissions; no login state is included.

## Installation and compatibility

The core coordinator requires Python 3.10+ on macOS or Linux because it uses Unix `fcntl` locks. Browser assistance requires Playwright.

```bash
git clone https://github.com/PkuLilBoat/boat-paper-downloader.git
cd boat-paper-downloader
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
```

For Codex or Claude Skill use, place this directory in a Skill location supported by your client, or link it there. The entry point is [SKILL.md](SKILL.md).

Optional dependencies:

- **PDF → Markdown:** install a MinerU version and models that provide the `magic-pdf` command. The current wrapper configures MPS for Apple Silicon; other devices require conversion-environment adaptation. Missing conversion dependencies are reported explicitly.
- **Translation:** `scripts/translate_markdown.py` requires an installed, authenticated `codex` CLI.
- **Finder tags:** available on macOS only.
- **Bibliographic metadata:** the restored P0 writer uses PyYAML (included) and either a saved `s2` response or an external compatible `s2` CLI. See [metadata workflow](docs/p0-metadata.md); no private vault or author-specific path is required.

## Quick start

Download a paper and perform the default conversion:

```bash
python scripts/scihub_downloader.py ./papers 10.1037/0022-3514.73.2.345
```

Download PDF only:

```bash
python scripts/scihub_downloader.py ./papers 10.1037/0022-3514.73.2.345 --no-convert
```

Download a batch and save a result manifest:

```bash
python scripts/scihub_downloader.py ./papers 10.1037/0022-3514.73.2.345 10.1016/j.paid.2007.07.016 --concurrency 2 --result-json ./download-result.json
```

Default output:

```text
papers/
└── <doi-safe-stem>/
    ├── <doi-safe-stem>.pdf
    ├── <doi-safe-stem>.md
    └── images/
```

PDF acquisition and Markdown conversion have separate results. A downloaded PDF does not establish successful conversion; check each stage in the manifest.

## Configuration and privacy

- [local/institution_login.example.json](local/institution_login.example.json) contains placeholders only. Copy it to `local/institution_login.private.json` and supply your own settings if needed. Private configuration is ignored by Git.
- Browser profiles, credentials, logs, run manifests, downloaded papers and databases are local data and are excluded from the public repository. Runtime tools may create these files on your computer.
- The default library location is `~/Documents/PAPER/Papers`. Inspect each script's `--help` for supported target overrides such as `--library-dir` or `--destination-dir`; use available dry-run options before organizing or deduplicating files.
- `--organize-after-download` explicitly enables formal library intake.
- Personal Obsidian rules and Skill management records are excluded. Apply your own naming, classification and provenance policies.
- Coordinator CLI runs append observations to `logs/site-strategy-events.jsonl` and generate local host pages under `docs/sites/`. Workers and Python API callers must have their manifests ingested explicitly. Logs, evidence and generated notes stay local; the tracked seed index can become a local generated index after use, so review Git changes before sharing a fork.
- Built-in handlers, persistent memory, reviewed HTTP ranking and generic host strategies are included. Personal source histories, credentials, browser profiles and private configuration are excluded. URL queries/userinfo are stripped from strategy events; do not put secrets into reasons, evidence or other free text.

## How site memory works

Read [the strategy playbook](docs/site-strategy-playbook.md) and [host index](docs/sites/INDEX.md) before continuing unresolved work. A download records a `candidate`, not a verified article. A `verified` observation requires a separately performed identity/completeness review, saved evidence and the current PDF SHA-256. The script checks those fields/files/hash; it does not itself judge the truth of a review.

On a later HTTP publisher attempt, the resolver rereads the ledger. At least two distinct verified DOIs in the same access context give an existing method positive weight; rejected items lower it. Sorting stays inside that host's existing candidate slots and keeps fallbacks. One success, unreviewed downloads and landing-page-only receipts cannot promote a route. This is evidence-based ordering, not model training: no generated Markdown is executed, and browser/OA pipelines are not automatically reordered. The agent uses their notes to choose the next supported experiment.

```bash
# Import each worker/API manifest before coordinator fallback.
python scripts/site_strategy_registry.py ingest-results ./runs/worker-1.json
# Record a genuinely reviewed observation; see the playbook's JSON schemas.
python scripts/site_strategy_registry.py record ./runs/observation.json
```

## Documentation

The detailed guides are currently in Chinese:

- [Browser sessions](docs/institutional-browser.md)
- [Institutional login](docs/institutional-login-automation.md)
- [CNKI integration](docs/cnki-download-integration.md)
- [Download workflow and review](docs/technical-background.md)
- [Site memory and publisher strategies](docs/site-strategy-playbook.md)
- [Verified bibliographic metadata](docs/p0-metadata.md)
- [Library organization](docs/library-organization.md)
- [Markdown translation](docs/markdown-translation.md)

Configured handlers do not guarantee current site accessibility or account entitlement.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests primarily use temporary files and mocked network responses. Passing tests does not verify live publisher login, real DOI acquisition, MinerU models or translation services.

## Distribution

The full distribution carries the local implementation's mechanisms with portable paths and generic publisher guidance. The author's runtime ledger, generated host histories, browser profiles, credentials, databases and private notes are not bundled. Your own history accumulates on your computer. No paid activation is required, and published Git history is preserved.

## License and third-party sources

No open-source license has been assigned to this repository. Source comments in the institutional downloader identify Zotero's full-text lookup logic and site translators as references. Third-party code provenance and license review is not complete, so this update does not apply a blanket MIT license. See the [institutional downloader](scripts/institutional_downloader.py) and [Zotero integration notes](docs/zotero-integration-research.md) for the recorded references.

Python dependencies and external MinerU and Codex CLI tools retain their respective project licenses. Rights in papers and downloaded content are separate from software licensing.

## Community and feedback

You can also report problems or suggest improvements through this repository's [GitHub Issues](https://github.com/PkuLilBoat/boat-paper-downloader/issues). Joining the community is optional and is not required to use the tool.
