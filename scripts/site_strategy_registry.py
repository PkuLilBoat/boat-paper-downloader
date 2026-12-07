import json
import re
from pathlib import Path


REGISTRY_PATH = Path(__file__).resolve().parents[1] / "config" / "site_strategies.json"


def load_registry(path: Path | None = None) -> dict:
    registry_path = path or REGISTRY_PATH
    return json.loads(registry_path.read_text(encoding="utf-8"))


def site_entries(path: Path | None = None) -> list[dict]:
    return list(load_registry(path).get("site_families", []))


def build_handler_patterns(handler_field: str, path: Path | None = None) -> list[tuple[re.Pattern[str], str]]:
    patterns: list[tuple[re.Pattern[str], str]] = []
    for entry in site_entries(path):
        handler_name = entry.get(handler_field)
        if not handler_name:
            continue
        for raw_pattern in entry.get("detection_patterns", []):
            patterns.append((re.compile(raw_pattern), handler_name))
    return patterns


def build_http_handler_patterns(path: Path | None = None) -> list[tuple[re.Pattern[str], str]]:
    return build_handler_patterns("http_handler", path)


def build_playwright_handler_patterns(path: Path | None = None) -> list[tuple[re.Pattern[str], str]]:
    return build_handler_patterns("playwright_handler", path)


def detect_site_entry(url: str, path: Path | None = None) -> dict | None:
    for entry in site_entries(path):
        for raw_pattern in entry.get("detection_patterns", []):
            if re.search(raw_pattern, url):
                return entry
    return None


def markdown_table(path: Path | None = None) -> str:
    lines = [
        "| Site family | Hosts | HTTP handler | Playwright handler | Validation | Strategy |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for entry in site_entries(path):
        hosts = ", ".join(entry.get("hosts", []))
        lines.append(
            "| {label} | {hosts} | {http_handler} | {playwright_handler} | {validation} | {strategy} |".format(
                label=entry["label"],
                hosts=hosts or "-",
                http_handler=entry.get("http_handler") or "-",
                playwright_handler=entry.get("playwright_handler") or "-",
                validation=entry.get("validation_status") or "-",
                strategy=entry.get("strategy_type") or "-",
            )
        )
    return "\n".join(lines)



# Observations are data. They never execute selectors, URLs, or code from Markdown.
import argparse
import datetime
import fcntl
import hashlib
import os
import uuid
from collections import defaultdict
from urllib.parse import urlsplit, urlunsplit

SKILL_ROOT = Path(__file__).resolve().parents[1]
EVENT_PATH = SKILL_ROOT / "logs" / "site-strategy-events.jsonl"
SITE_DOCS = SKILL_ROOT / "docs" / "sites"
OUTCOMES = {"candidate", "verified", "rejected", "failed", "blocked"}


def clean_url(value):
    parsed = urlsplit(str(value))
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme not in {"https", "http"} or not re.fullmatch(r"[a-z0-9.-]+", host):
        raise ValueError("an HTTP(S) source URL with a valid host is required")
    return urlunsplit((parsed.scheme, host, parsed.path, "", ""))


def normalized_doi(value):
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", str(value).strip(), flags=re.I).lower()
    if not re.fullmatch(r"10\.\d{4,9}/\S+", value):
        raise ValueError("verified DOI identity is required")
    return value


def read_events(path=None):
    path = Path(path or EVENT_PATH)
    if not path.exists():
        return []
    # A shared reader cannot observe the last line while a writer is appending it.
    with path.open(encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_SH)
        return [json.loads(line) for line in handle if line.strip()]


def record_observation(event, *, event_path=None, docs_dir=None, render=True):
    event = dict(event)
    event["doi"] = normalized_doi(event["doi"])
    event["url"] = clean_url(event["url"])
    event["host"] = urlsplit(event["url"]).hostname
    if event.get("outcome") not in OUTCOMES:
        raise ValueError("outcome must distinguish candidate, verified, rejected, failed, or blocked")
    if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,120}", event.get("method", "")):
        raise ValueError("method must be a stable strategy identifier")
    if event["outcome"] == "verified":
        review_path = Path(event.get("review", ""))
        review = json.loads(review_path.read_text(encoding="utf-8"))
        pdf = Path(review["file_path"])
        if (normalized_doi(review["doi"]) != event["doi"]
                or review.get("identity_match") is not True
                or review.get("complete_main_article") is not True
                or not review.get("source_evidence")
                or not Path(review["source_evidence"]).is_file()
                or not pdf.is_file()
                or hashlib.sha256(pdf.read_bytes()).hexdigest() != review.get("sha256")):
            raise ValueError("verified requires matching identity, complete main article, source evidence and current file hash")
        event["file_path"] = str(pdf.resolve())
        event["sha256"] = review["sha256"]
        event["review"] = str(review_path.resolve())
    # Keep only a documented allowlist; never persist cookies, headers or query tokens.
    fields = {"event_id", "doi", "url", "host", "method", "outcome", "access_context", "reason", "review", "file_path", "sha256", "source_result", "observed_at", "url_role"}
    event = {k: v for k, v in event.items() if k in fields}
    event.setdefault("event_id", uuid.uuid4().hex)
    event.setdefault("observed_at", datetime.datetime.now(datetime.timezone.utc).isoformat())
    event.setdefault("access_context", "unspecified")
    event.setdefault("url_role", "candidate_request")
    path = Path(event_path or EVENT_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.seek(0)
        previous = [json.loads(line) for line in handle if line.strip()]
        if not any(x["event_id"] == event["event_id"] for x in previous):
            handle.seek(0, os.SEEK_END)
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
            previous.append(event)
        if render:
            render_site_notes(previous, Path(docs_dir or SITE_DOCS))
    return event


def strategy_stats(events):
    # A review supersedes an attempt. A later unreviewed retry cannot erase a review.
    latest = {}
    for e in events:
        key = (e["host"], e["method"], e["access_context"], e["doi"])
        if (key in latest and latest[key]["outcome"] in {"verified", "rejected"}
                and e["outcome"] not in {"verified", "rejected"}):
            continue
        latest[key] = e
    groups = defaultdict(lambda: defaultdict(set))
    for e in latest.values():
        groups[(e["host"], e["method"], e["access_context"])][e["outcome"]].add(e["doi"])
    return groups


def rank_candidates(candidates, *, event_path=None, access_context="direct"):
    # Older receipts saved landing pages only; they cannot prove the PDF request host.
    stats = strategy_stats([e for e in read_events(event_path) if e.get("url_role") == "candidate_request" and e.get("access_context") == access_context])
    scores = defaultdict(int)
    for (host, method, _context), outcomes in stats.items():
        verified = len(outcomes.get("verified", set()))
        # A single successful DOI remains a candidate practice, not a broadly validated route.
        scores[(host, method)] += (verified if verified >= 2 else 0) - 2 * len(outcomes.get("rejected", set()))
    # Only reorder existing candidates within their host's positions; never add URLs or drop fallbacks.
    result = list(candidates)
    positions = defaultdict(list)
    for i, c in enumerate(candidates):
        positions[urlsplit(c.url).hostname].append(i)
    for host, indices in positions.items():
        ordered = sorted((candidates[i] for i in indices), key=lambda c: -scores[(host, c.method)])
        for i, c in zip(indices, ordered):
            result[i] = c
    return result


def _atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("." + path.name + "." + uuid.uuid4().hex + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


def render_site_notes(events, docs_dir):
    stats = strategy_stats(events)
    hosts = sorted({e["host"] for e in events})
    index = ["# 站点爬虫策略与验证记录", "", "由真实尝试账本生成；PDF 落盘仅为 candidate，verified 才计有效原件。人工策略写在各页受管区之外。", ""]
    for host in hosts:
        lines = ["<!-- SITE_STRATEGY_OBSERVATIONS_START -->", "## 已观察路线", "", "| 方法 | 访问环境 | 有效 DOI | 错文/不完整 DOI | 待核 PDF | 失败/阻塞 DOI | 状态 |", "| --- | --- | ---: | ---: | ---: | ---: | --- |"]
        for (h, method, context), counts in sorted(stats.items()):
            if h != host:
                continue
            n = len(counts.get("verified", set()))
            status = "重复验证" if n >= 2 else "单篇验证，待推广" if n else "待验证"
            lines.append(f"| {method} | {context} | {n} | {len(counts.get('rejected', set()))} | {len(counts.get('candidate', set()))} | {len(counts.get('failed', set())) + len(counts.get('blocked', set()))} | {status} |")
        lines += ["", "## 尝试与证据", ""]
        for e in events:
            if e["host"] == host:
                evidence = e.get("review") or e.get("source_result") or "无原件复核证据"
                lines.append(f"- {e['observed_at']} · `{e['doi']}` · `{e['method']}` · **{e['outcome']}** · {e.get('reason', '')} · 来源：{e['url']} · 证据：{evidence}")
        lines += ["<!-- SITE_STRATEGY_OBSERVATIONS_END -->"]
        path = docs_dir / (host + ".md")
        generated = "\n".join(lines)
        if path.exists():
            text = path.read_text(encoding="utf-8")
            pattern = r"<!-- SITE_STRATEGY_OBSERVATIONS_START -->.*?<!-- SITE_STRATEGY_OBSERVATIONS_END -->"
            text = re.sub(pattern, lambda _: generated, text, flags=re.S) if re.search(pattern, text, re.S) else text + "\n\n" + generated + "\n"
        else:
            text = f"# {host} 爬虫策略\n\n## 当前做法与适用条件\n\n- 优先读取 [站点手册](../site-strategy-playbook.md)，再依据下方实测记录选路；保留版本、语言与访问环境限制。\n- 同一失败条件不原样循环；出现新路线、网络状态或访问条件后再续试，429/503 按 Retry-After 退避。\n\n" + generated + "\n"
        _atomic_text(path, text)
        index.append(f"- [{host}]({host}.md)")
    _atomic_text(docs_dir / "INDEX.md", "\n".join(index) + "\n")


def ingest_results(path, *, event_path=None, docs_dir=None):
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    results = payload if isinstance(payload, list) else [payload]
    recorded = 0
    for result in results:
        observations = result.get("strategy_attempts", [])
        if result.get("method") != "existing":
            observations = observations + [{"method": result.get("method", "unknown"), "url": result.get("source_url") or result.get("manual_url"), "url_role": "candidate_request" if result.get("source_url") else "reported_landing", "outcome": "candidate" if result.get("success") else "failed"}]
        for i, observation in enumerate(observations):
            if not observation.get("url"):
                continue
            event = dict(observation, doi=result["doi"], source_result=str(Path(path).resolve()))
            # Download manifests cannot self-certify identity or completeness.
            if event.get("outcome") == "verified":
                event["outcome"] = "candidate"
            fingerprint = json.dumps([event['doi'], event.get('url'), event.get('method'), event.get('outcome'), i], sort_keys=True)
            event["event_id"] = hashlib.sha256((str(Path(path).resolve()) + fingerprint + str(Path(path).stat().st_mtime_ns)).encode()).hexdigest()
            record_observation(event, event_path=event_path, docs_dir=docs_dir, render=False)
            recorded += 1
    # Render under the same exclusive ledger lock as writers.
    ledger = Path(event_path or EVENT_PATH)
    if ledger.exists():
        with ledger.open("a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            render_site_notes(read_events_unlocked(ledger), Path(docs_dir or SITE_DOCS))
    return recorded


def read_events_unlocked(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main():
    parser = argparse.ArgumentParser(description="Record site trials, verify originals, and maintain per-host strategy Markdown")
    parser.add_argument("--event-path", type=Path)
    parser.add_argument("--docs-dir", type=Path)
    sub = parser.add_subparsers(dest="command")
    record = sub.add_parser("record")
    record.add_argument("event", type=Path, help="JSON observation; verified needs a review JSON with current file hash")
    ingest = sub.add_parser("ingest-results")
    ingest.add_argument("result", type=Path)
    sub.add_parser("render")
    args = parser.parse_args()
    if args.command == "record":
        print(json.dumps(record_observation(json.loads(args.event.read_text()), event_path=args.event_path, docs_dir=args.docs_dir), ensure_ascii=False))
    elif args.command == "ingest-results":
        print(json.dumps({"recorded": ingest_results(args.result, event_path=args.event_path, docs_dir=args.docs_dir)}))
    elif args.command == "render":
        ledger = Path(args.event_path or EVENT_PATH)
        ledger.parent.mkdir(parents=True, exist_ok=True)
        with ledger.open("a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            render_site_notes(read_events_unlocked(ledger), Path(args.docs_dir or SITE_DOCS))
    else:
        print(markdown_table())


if __name__ == "__main__":
    main()
