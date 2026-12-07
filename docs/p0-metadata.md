# Verified bibliographic metadata

`scripts/update_p0_metadata.py` updates an explicitly named, same-stem paper Markdown after its title/DOI identity is checked. It fills title, authors, year, DOI, venue, source URL and optional citation-count provenance. It does not assign semantic categories, `fileClass`, scores or fabricated asset paths.

PyYAML is included in `requirements.txt`. Live lookup requires a separately installed `s2` CLI returning a successful `paper` envelope with `requested_at`, `retrievals` and `data`. Set `PAPER_DOWNLOADER_S2` to its executable path when it is not on PATH. No external CLI or credentials are bundled. A saved envelope avoids any live dependency:

```bash
python scripts/update_p0_metadata.py /absolute/Papers/paper_key/paper_key.md \
  --doi 10.1000/example --s2-json ./runs/s2-paper.json
python scripts/update_p0_metadata.py /absolute/Papers/paper_key/paper_key.md \
  --doi 10.1000/example --s2-json ./runs/s2-paper.json \
  --apply --run-dir /absolute/task-work/p0-run
```

Replace the example DOI with the verified identifier. The JSON must use the documented external `s2` envelope, not an unwrapped API/search/batch response. DOI/title and available author conflicts stop identity attachment. Nonblank human fields are preserved with reported differences; citation counts require the same source and a non-older retrieval date. A missing count preserves the old snapshot; zero is valid. The date uses the original retrieval time in Asia/Shanghai.

By default the writer enforces its bundled field allowlist without requiring an Obsidian vault. If your library uses a paper Class schema, set `PAPER_DOWNLOADER_SCHEMA` to that Markdown file; its YAML `fields` list must define the allowed metadata keys. Read your library's policy before applying changes. No author-specific schema path is required.

Dry-run is the default. Apply requires backups and the source response in `--run-dir` outside the paper folder. The writer preserves unrelated YAML, comments, line endings and body; malformed or duplicate keys, aliases and identity mismatches stop the item. It uses a per-file lock, a final content check and atomic replacement.

Exit 0 means clean preview/apply/no change; exit 3 means conflicts preserved (other blank fields may have been filled); exit 2 means rejected/failed. No production-data verification is implied by the bundled fixture tests. The script checks metadata consistency, not the semantic truth of a manually mistitled PDF.
