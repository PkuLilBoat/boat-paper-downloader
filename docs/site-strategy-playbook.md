# Site strategies and persistent learning

This guide ships the local edition's learning workflow and generic publisher strategies. Each installation builds its own evidence; no personal download history or account state is bundled. A configured handler is not proof of current website access.

## Record, review and reuse

1. Start from the DOI and actual landed host. Read its page under [sites/INDEX.md](sites/INDEX.md) if one exists. Check the access context (`direct`, `environment`, `system`, or a named browser session) before applying a prior result.
2. Make a distinct supported attempt and preserve the actual result. Normal coordinator CLI runs automatically ingest their manifests. Workers only emit receipts: the coordinator must ingest each worker manifest before fallback. A Python API caller must save and ingest its own results as well.

   ```bash
   python scripts/site_strategy_registry.py ingest-results ./runs/worker-1.json
   ```

   Reimporting an unchanged file is idempotent. Modified manifests are new evidence. A file without any attempted URL creates no host observation.
   If coordinator memory recording fails, it preserves the manifest, prints the repair path and exits 2 even when a PDF was acquired. Repair and reimport that manifest rather than silently losing the learning record.
3. PDF bytes are `candidate`, never automatically verified. Review title, DOI, article version/language and main-text completeness. Check that the target DOI is not merely a reference. Save review evidence and a JSON record:

   ```json
   {
     "doi": "10.1000/example",
     "file_path": "/absolute/path/paper.pdf",
     "sha256": "SHA256_OF_CURRENT_PDF",
     "identity_match": true,
     "complete_main_article": true,
     "source_evidence": "/absolute/path/identity-and-completeness-review.md"
   }
   ```

   These are illustrative placeholders. The flags describe a review actually performed; the script checks evidence existence and the current hash but does not itself understand a PDF or verify the truth of a written review.
4. Save an observation using the actual requested PDF host, method and context from its receipt:

   ```json
   {
     "doi": "10.1000/example",
     "url": "https://publisher.example/paper.pdf",
     "method": "institutional_generic",
     "access_context": "direct",
     "url_role": "candidate_request",
     "outcome": "verified",
     "reason": "Identity, version and complete main article reviewed",
     "review": "/absolute/path/review.json"
   }
   ```

   ```bash
   python scripts/site_strategy_registry.py record ./runs/observation.json
   python scripts/site_strategy_registry.py render
   ```

   Default paths are relative to the installed Skill, not the current working directory. For an isolated store, put `--event-path ./runs/events.jsonl --docs-dir ./runs/sites` **before** the subcommand. Automatic HTTP ranking reads the default installed ledger; a separate store is for inspection/testing and is not implicitly consumed.
5. Update the host page outside `SITE_STRATEGY_OBSERVATIONS` markers with working steps, prerequisites, failed approaches and a concrete retest condition. Generated sections retain the observations and counts. Keep unresolved DOI values in the task's retry queue; the optional `paper_index.py import-failure-manifest` command can track them in SQLite.

Outcomes are `candidate`, `verified`, `rejected`, `failed` and `blocked`. Reject wrong articles, supplements, previews or incomplete originals. A later rejection supersedes a verified result; an unreviewed retry cannot erase a review. Candidate-only manifests cannot self-certify, even if their JSON says `verified`.

## What later tasks consume

The HTTP publisher resolver rereads the ledger while building each candidate queue. It scores methods for the **same host and current access context**: two or more distinct reviewed DOIs earn positive weight; rejected DOI outcomes lower it. One verified DOI and any number of unreviewed downloads cannot promote a route. Only `candidate_request` observations count; reported landing pages do not prove the PDF request host.

Sorting stays within that host's existing queue positions, is stable for ties, and never adds a URL or removes a fallback. This is persistent evidence-based ordering, not model training. OA source order and browser handlers are not automatically reordered. The agent reads their notes to guide subsequent authorized experiments. New parsers/selectors need explicit site-scoped code changes and tests; Markdown is never executed.

## Generic publisher cookbook

These practices reflect bundled handlers, not live access guarantees or imported user observations. Resolve fresh URLs from the DOI and the current authorized page.

| Family | Existing approach | If it fails |
| --- | --- | --- |
| Annual Reviews | Inspect the native PDF POST form action and use the current authorized browser request. | Confirm the current page exposes download access; distinguish login/challenge from a missing form. |
| Elsevier / ScienceDirect | Use native PDF controls, download events or an authenticated request. | Report the detected challenge or missing entitlement rather than repeatedly clicking. |
| Springer | Try the handler's encoded `/content/pdf/` candidate. | Inspect current article metadata and links; retain generic fallback. |
| Wiley | Try metadata and `/doi/pdfdirect/` / `/doi/pdf/` candidates, then rendered controls. | Distinguish a viewer page, access denial and challenge. |
| APA / PsycNet | Follow authorized access controls and the page's revealed full-text PDF link. | Do not equate DOI landing-page access with full-text entitlement. |
| Atypon / Taylor & Francis | Derive the existing `/doi/pdf`, `epdf` or `pdfplus` candidates as implemented for the family. | Check actual PDF bytes and entitlement; do not treat an HTML viewer as a PDF. |
| SAGE | Use the native handler for `journals.sagepub.com`. | Keep mirror hosts on generic extraction instead of forcing native routes. |
| Cambridge / Oxford | Scan the rendered article's PDF links and fetch in the authorized session. | Review the actual landed host and visible controls. |
| Generic OA / repositories | Use available OA metadata, `citation_pdf_url`, direct PDF responses or generic links. | Check version and completeness; a repository copy may be a preprint or accepted manuscript. |
| CNKI | Use the native detail-page PDF action with the user's existing permissions. | CAJ-only downloads are a separate manual path; do not rename CAJ to PDF. |

The mapping and generic notes are in `config/site_strategies.json`. Print the current mapping with `python scripts/site_strategy_registry.py`.

## Access, evidence and concurrency

Use DOI-first, headless browser defaults. Authentication is handled only when the article actually redirects to it and the user has authorized the action. OTP, CAPTCHA and access restrictions remain human/access gates. Do not launch VPNs or change system proxies because a request failed. Respect Retry-After and change evidence before retrying a failed route.

Only the owning coordinator writes shared strategy state. Ledger operations use Unix file locks and durable appends; host notes use atomic replacement and preserve manual content. Do not edit manual text while a coordinator is regenerating the same page. Existing DOI claims protect the batch output; they are not a global, cross-installation site-rate lock.

The ledger strips URL userinfo, query and fragments and accepts documented fields only. Reasons, evidence files and local paths still require care: do not put secrets in free text or share private run archives. Generated host pages, result manifests, logs, PDFs and browser state remain local. The tracked empty index may become a generated local index during use; review Git changes before publishing your own fork.
