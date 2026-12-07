#!/usr/bin/env python3
"""Fill verified P0 metadata only. Uses the shared s2 CLI; defaults to dry-run."""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unicodedata

try:
    import yaml
except ImportError:
    import sys
    print(json.dumps({'ok': False, 'error': 'dependency_missing: PyYAML; use the documented Python runtime'}))
    sys.exit(2)

S2 = os.environ.get("PAPER_DOWNLOADER_S2", "s2")
SCHEMA = Path(os.environ["PAPER_DOWNLOADER_SCHEMA"]).expanduser() if os.environ.get("PAPER_DOWNLOADER_SCHEMA") else None
FIELDS = 'paperId,title,authors,year,externalIds,venue,journal,url,citationCount'
KEYS = {'p0_original_title', 'p0_author', 'p0_year', 'p0_doi', 'p0_journal',
        'p0_source_url', 'p0_citation_count', 'p0_citation_count_source',
        'p0_citation_count_updated_at'}
COUNT_KEYS = {'p0_citation_count', 'p0_citation_count_source', 'p0_citation_count_updated_at'}


class Invalid(ValueError):
    pass


class UniqueLoader(yaml.SafeLoader):
    pass


def unique_mapping(loader, node, deep=False):
    result = {}
    for key, value in node.value:
        name = loader.construct_object(key, deep=deep)
        if not isinstance(name, str) or name in result or name == '<<':
            raise Invalid('Non-string, duplicate, or merged YAML keys require manual review')
        result[name] = loader.construct_object(value, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def frontmatter(text):
    start = re.match(r'\A(?:\ufeff)?---[ \t]*\r?\n', text)
    if not start:
        return {}, None, None
    close = re.search(r'^(?:---|\.\.\.)[ \t]*(?:\r?\n|$)', text[start.end():], re.M)
    if not close:
        raise Invalid('Unclosed frontmatter')
    begin, end = start.end(), start.end() + close.start()
    if any(isinstance(token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken)) for token in yaml.scan(text[begin:end])):
        raise Invalid('YAML anchors/aliases require manual review')
    data = yaml.load(text[begin:end], Loader=UniqueLoader)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise Invalid('Frontmatter must be a mapping')
    node = yaml.compose(text[begin:end], Loader=UniqueLoader)
    return data, (begin, end), node


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', str(value)).casefold() if c.isalnum())


def doi(value):
    if not isinstance(value, str):
        raise Invalid('DOI must be a string')
    value = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', value.strip(), flags=re.I).lower()
    if not re.fullmatch(r'10\.\d{4,9}/\S+', value):
        raise Invalid('Invalid DOI')
    return value


def snapshot(envelope, expected_doi):
    if not isinstance(envelope, dict):
        raise Invalid('Response must be an object')
    if envelope.get('ok') is not True or envelope.get('command') != 'paper':
        raise Invalid('Requires a successful shared s2 paper response')
    paper = envelope.get('data')
    if not isinstance(paper, dict):
        raise Invalid('Expected one paper, not search/batch data')
    external = paper.get('externalIds')
    if not isinstance(external, dict):
        raise Invalid('Missing externalIds')
    found = doi(external.get('DOI'))
    if found != doi(expected_doi):
        raise Invalid('Requested DOI differs from returned DOI')
    title = paper.get('title')
    authors = paper.get('authors')
    if not isinstance(title, str) or not title.strip() or not isinstance(authors, list) or not authors:
        raise Invalid('Title and complete author metadata are required')
    names = [a.get('name') if isinstance(a, dict) else None for a in authors]
    if any(not isinstance(n, str) or not n.strip() for n in names):
        raise Invalid('Incomplete authors')
    url = paper.get('url')
    if not isinstance(url, str) or not re.fullmatch(r'https://www\.semanticscholar\.org/paper/[^\s?#]+', url):
        raise Invalid('Missing paper-specific Semantic Scholar URL')
    retrievals = envelope.get('retrievals')
    if not isinstance(retrievals, list) or any(not isinstance(e, dict) for e in retrievals):
        raise Invalid('Invalid retrieval evidence')
    events = [e for e in retrievals
              if e.get('source') == 'cache' or (e.get('source') == 'api' and e.get('http_status') == 200)]
    if len(events) != 1:
        raise Invalid('Expected exactly one successful retrieval with original timestamp')
    try:
        fetched = dt.datetime.fromisoformat(events[0]['fetched_at'].replace('Z', '+00:00'))
        requested = dt.datetime.fromisoformat(envelope['requested_at'].replace('Z', '+00:00'))
        if fetched.utcoffset() is None or requested.utcoffset() is None or fetched > requested:
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise Invalid('Invalid retrieval timestamp') from None
    updates = {'p0_original_title': title.strip(), 'p0_author': '; '.join(n.strip() for n in names),
               'p0_doi': found, 'p0_source_url': url}
    year = paper.get('year')
    if type(year) is int and 1000 <= year <= requested.year + 1:
        updates['p0_year'] = year
    journal = paper.get('journal')
    if journal is not None and not isinstance(journal, dict):
        raise Invalid('Invalid journal metadata')
    venue = (journal or {}).get('name') or paper.get('venue')
    if isinstance(venue, str) and venue.strip():
        updates['p0_journal'] = venue.strip()
    count = paper.get('citationCount')
    if count is not None:
        if type(count) is not int or count < 0:
            raise Invalid('citationCount must be a nonnegative integer or null')
        updates.update(p0_citation_count=count, p0_citation_count_source='Semantic Scholar | ' + url,
                       p0_citation_count_updated_at=fetched.astimezone(dt.timezone(dt.timedelta(hours=8))).date().isoformat())
    return updates


def plan(text, updates):
    current, span, node = frontmatter(text)
    # Only identity metadata is consulted; body references never identify a paper.
    for key in ('p0_doi', 'doi'):
        if current.get(key) and doi(current[key]) != updates['p0_doi']:
            raise Invalid('Existing DOI conflict; no fields written')
    title = current.get('p0_original_title') or current.get('title')
    if not title:
        raise Invalid('A locally verified title is required before attaching metadata')
    if normalized(title) != normalized(updates['p0_original_title']):
        raise Invalid('Existing title conflict; no fields written')
    author = current.get('p0_author') or current.get('authors')
    if author:
        first = str(author[0] if isinstance(author, list) else author).split(';')[0].strip()
        surname = normalized(first.split()[-1]) if first else ''
        if surname and surname not in normalized(updates['p0_author']):
            raise Invalid('Existing author conflict; no fields written')
    accepted, conflicts = {}, {}
    for key, value in updates.items():
        if key in COUNT_KEYS:
            continue
        old = current.get(key)
        if old is None or old == '':
            accepted[key] = value
        elif old != value:
            if key == 'p0_doi' and doi(old) == value:
                continue
            if key == 'p0_original_title' and normalized(old) == normalized(value):
                continue
            # Preserve verified human values, including publication-year corrections.
            conflicts[key] = {'existing': old, 'incoming': value}
    if COUNT_KEYS <= updates.keys():
        source = current.get('p0_citation_count_source')
        old_date = current.get('p0_citation_count_updated_at')
        if (source and source != updates['p0_citation_count_source']) or (old_date and str(old_date) > updates['p0_citation_count_updated_at']):
            conflicts['citation_snapshot'] = {'reason': 'Different source or older incoming snapshot; preserved'}
        elif current.get('p0_citation_count') is not None and not (source and old_date):
            conflicts['citation_snapshot'] = {'reason': 'Existing count lacks provenance; preserved'}
        else:
            accepted.update({k: updates[k] for k in COUNT_KEYS if current.get(k) != updates[k] and str(current.get(k)) != str(updates[k])})
    # Preserve all unrelated YAML syntax, comments, and the body exactly.
    if not accepted:
        return text, accepted, conflicts
    if span is None:
        raise Invalid('Verified title must be in frontmatter')
    begin, end = span
    edits, existing = [], set()
    newline = '\r\n' if '\r\n' in text else '\n'
    if node:
        for key_node, value_node in node.value:
            key = key_node.value
            if key not in accepted:
                continue
            if not isinstance(value_node, yaml.ScalarNode):
                raise Invalid('Managed field must be scalar: ' + key)
            value = accepted[key]
            rendered = str(value) if type(value) is int else json.dumps(value, ensure_ascii=False)
            left, right = begin + value_node.start_mark.index, begin + value_node.end_mark.index
            if text[left:right].endswith('\n'):
                rendered += newline
            if left and text[left - 1] == ':':
                rendered = ' ' + rendered
            edits.append((left, right, rendered)); existing.add(key)
    additions = ''.join(k + ': ' + (str(v) if type(v) is int else json.dumps(v, ensure_ascii=False)) + newline
                        for k, v in accepted.items() if k not in existing)
    if additions:
        edits.append((end, end, additions))
    result = text
    for left, right, rendered in sorted(edits, reverse=True):
        result = result[:left] + rendered + result[right:]
    parsed, _, _ = frontmatter(result)
    if any(str(parsed.get(k)) != str(v) for k, v in accepted.items()):
        raise Invalid('Rendered YAML verification failed')
    return result, accepted, conflicts


def apply(path, envelope, expected_doi, *, write=False, run_dir=None):
    path = Path(path).expanduser()
    if path.is_symlink() or not path.is_file() or path.name != path.parent.name + '.md':
        raise Invalid('Requires an existing canonical same-stem Markdown, not a sidecar/symlink')
    path = path.resolve()
    if write and run_dir is None:
        raise Invalid('--apply requires --run-dir for backups and source evidence')
    updates = snapshot(envelope, expected_doi)
    if not updates.keys() <= KEYS:
        raise Invalid('Unsupported metadata fields')
    if SCHEMA is not None:
        defined, _, _ = frontmatter(SCHEMA.read_text())
        fields = {f['name'] for f in defined['fields']}
        if not KEYS <= fields:
            raise Invalid('Configured paper Class does not define the metadata allowlist')
    lock_dir = Path.home() / '.cache/paper-downloader/p0-locks'
    lock_dir.mkdir(parents=True, exist_ok=True)
    with (lock_dir / (hashlib.sha256(str(path).encode()).hexdigest() + '.lock')).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        original = path.read_bytes()
        updated, accepted, conflicts = plan(original.decode('utf-8'), updates)
        changed = updated.encode('utf-8') != original
        result = {'path': str(path), 'changed': changed, 'applied': False,
                  'updates': accepted, 'conflicts': conflicts}
        if write and changed:
            run_dir = Path(run_dir).expanduser().resolve()
            if run_dir == path.parent or path.parent in run_dir.parents:
                raise Invalid('Run archive must be outside the paper folder')
            run_dir.mkdir(parents=True, exist_ok=True)
            key = hashlib.sha256(str(path).encode() + original).hexdigest()
            (run_dir / (key + '.before.md')).write_bytes(original)
            (run_dir / (key + '.s2.json')).write_text(json.dumps(envelope, ensure_ascii=False, indent=2))
            fd, temp = tempfile.mkstemp(prefix='.p0-', dir=path.parent)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(updated.encode('utf-8')); stream.flush(); os.fsync(stream.fileno())
                os.chmod(temp, path.stat().st_mode & 0o777)
                if path.read_bytes() != original:
                    raise Invalid('Concurrent modification detected; no replacement')
                os.replace(temp, path)
            finally:
                if os.path.exists(temp):
                    os.unlink(temp)
            result['applied'] = True
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--doi', required=True)
    parser.add_argument('--s2-json', type=Path, help='Previously saved shared s2 paper JSON; no network')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--run-dir', type=Path)
    args = parser.parse_args()
    try:
        if args.apply and not args.run_dir:
            raise Invalid('--apply requires --run-dir')
        if args.s2_json:
            envelope = json.loads(args.s2_json.read_text())
        else:
            response = subprocess.run([str(S2), 'paper', 'DOI:' + doi(args.doi), '--fields', FIELDS],
                                      capture_output=True, text=True, timeout=180)
            if response.returncode:
                raise Invalid('Shared s2 query failed; no file changed')
            envelope = json.loads(response.stdout)
        result = apply(args.path, envelope, args.doi, write=args.apply, run_dir=args.run_dir)
        print(json.dumps({'ok': True, 'dry_run': not args.apply, **result}, ensure_ascii=False, default=str, indent=2))
        return 3 if result['conflicts'] else 0
    except (Invalid, OSError, UnicodeError, ValueError, yaml.YAMLError, subprocess.TimeoutExpired) as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
