"""Exercise installed CLI writes and fresh-process HTTP consumption without live sites."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PersistentLearningIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.skill = self.base / 'installed-skill'
        shutil.copytree(ROOT / 'scripts', self.skill / 'scripts', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT / 'config', self.skill / 'config')
        self.home = self.base / 'home'
        self.home.mkdir()
        self.env = {**os.environ, 'HOME': str(self.home), 'PYTHONPATH': str(self.skill / 'scripts'),
                    'PAPER_DOWNLOADER_SCHEMA': '', 'PAPER_DOWNLOADER_S2': 's2'}
        self.script = self.skill / 'scripts/site_strategy_registry.py'
        self.ledger = self.skill / 'logs/site-strategy-events.jsonl'

    def process(self, *args):
        result = subprocess.run([sys.executable, *map(str, args)], env=self.env, cwd=self.base,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def fetch(self, context='direct'):
        # Only the HTTP transport is replaced. The real resolver builds, ranks,
        # fetches, validates and writes its first selected candidate in a new process.
        code = '''
import json
from pathlib import Path
from unittest.mock import patch
import httpx
import institutional_downloader as downloader
seen = []
def serve(request):
    seen.append(str(request.url))
    if request.url.host == 'doi.org':
        return httpx.Response(302, headers={'location': 'https://publisher.test/article'})
    if request.url.path == '/article':
        return httpx.Response(200, headers={'content-type': 'text/html'}, text='<meta name="citation_pdf_url" content="/first.pdf"><a href="/correct.pdf">PDF</a>')
    return httpx.Response(200, headers={'content-type': 'application/pdf'}, content=b'%PDF-1.7\\n' + b'x' * 12000)
with patch.object(downloader, 'build_httpx_client', side_effect=lambda **kwargs: httpx.Client(transport=httpx.MockTransport(serve), follow_redirects=True)):
    result = downloader.try_institutional_access('10.1000/next', Path('result.pdf'), network_route=CONTEXT)
print(json.dumps({'result': result, 'seen': seen}))
'''.replace('CONTEXT', repr(context))
        return json.loads(self.process('-c', code).splitlines()[-1])

    def review(self, doi, context='direct'):
        stem = doi.rsplit('/', 1)[-1]
        pdf = self.base / (stem + '.pdf')
        pdf.write_bytes(b'%PDF synthetic integration fixture')
        evidence = self.base / (stem + '.review.md')
        evidence.write_text('Synthetic fixture identity and completeness review; not a live paper.')
        review = self.base / (stem + '.review.json')
        review.write_text(json.dumps({'doi': doi, 'file_path': str(pdf),
            'sha256': hashlib.sha256(pdf.read_bytes()).hexdigest(), 'identity_match': True,
            'complete_main_article': True, 'source_evidence': str(evidence)}))
        event = self.base / (stem + '.event.json')
        event.write_text(json.dumps({'doi': doi, 'url': 'https://publisher.test/correct.pdf?token=private',
            'method': 'institutional_generic', 'access_context': context, 'outcome': 'verified', 'review': str(review)}))
        self.process(self.script, 'record', event)

    def test_coordinator_records_and_later_process_changes_real_resolver_selection(self):
        # Invoke the real CLI main, replacing acquisition only. Automatic manifest
        # writing/ingestion and all later record/read/rank/fetch operations are real.
        code = '''
import sys
from unittest.mock import AsyncMock, patch
import scihub_downloader as downloader
sys.argv = ['scihub_downloader.py', './papers', '10.1000/a', '--no-convert', '--result-json', './run.json']
rows = [{'doi': '10.1000/a', 'success': True, 'status': 'downloaded', 'method': 'institutional_generic',
         'source_url': 'https://publisher.test/correct.pdf?token=private',
         'strategy_attempts': [{'url': 'https://publisher.test/correct.pdf?token=private',
             'method': 'institutional_generic', 'access_context': 'direct', 'outcome': 'candidate'}]}]
with patch.object(downloader, 'download_papers', new=AsyncMock(return_value=rows)):
    raise SystemExit(downloader.main())
'''
        self.process('-c', code)
        initial = [json.loads(line) for line in self.ledger.read_text().splitlines()]
        self.assertTrue(initial)
        self.assertTrue(all(e['outcome'] == 'candidate' for e in initial))
        self.assertNotIn('token=', self.ledger.read_text())
        page = self.skill / 'docs/sites/publisher.test.md'
        self.assertTrue(page.is_file())
        page.write_text('Manual prerequisite: entitled session.\n' + page.read_text())
        self.assertEqual(self.fetch()['result']['source_url'], 'https://publisher.test/first.pdf')
        self.review('10.1000/a')
        self.assertEqual(self.fetch()['result']['source_url'], 'https://publisher.test/first.pdf')
        self.review('10.1000/b')
        later = self.fetch()
        self.assertEqual(later['result']['method'], 'institutional_generic')
        self.assertEqual(later['result']['source_url'], 'https://publisher.test/correct.pdf')
        self.assertNotIn('https://publisher.test/first.pdf', later['seen'])
        self.assertEqual(self.fetch('environment')['result']['source_url'], 'https://publisher.test/first.pdf')
        self.assertIn('Manual prerequisite', page.read_text())
        self.assertIn('publisher.test.md', (page.parent / 'INDEX.md').read_text())

    def test_two_contexts_cannot_pool_single_reviews_to_promote_a_route(self):
        self.review('10.1000/a', 'direct')
        self.review('10.1000/b', 'environment')
        self.assertEqual(self.fetch()['result']['source_url'], 'https://publisher.test/first.pdf')
        self.assertEqual(self.fetch('environment')['result']['source_url'], 'https://publisher.test/first.pdf')

    def test_worker_cli_does_not_create_shared_memory(self):
        code = '''
import sys
from unittest.mock import AsyncMock, patch
import scihub_downloader as downloader
sys.argv = ['scihub_downloader.py', './papers', '10.1000/a', '--worker-mode', '--result-json', './worker.json']
rows = [{'doi': '10.1000/a', 'success': False, 'status': 'needs_coordinator_fallback',
         'method': 'http_fast_lane', 'manual_url': 'https://publisher.test/article'}]
with patch.object(downloader, 'download_papers', new=AsyncMock(return_value=rows)):
    raise SystemExit(downloader.main())
'''
        self.process('-c', code)
        self.assertTrue((self.base / 'worker.json').is_file())
        self.assertFalse(self.ledger.exists())
        self.process(self.script, 'ingest-results', self.base / 'worker.json')
        self.assertTrue(self.ledger.is_file())

    def test_metadata_runs_without_author_schema_or_external_cli(self):
        from test_update_p0_metadata import response, TITLE, DOI
        folder = self.base / 'paper-key'
        folder.mkdir()
        note = folder / 'paper-key.md'
        note.write_text('---\ntitle: ' + json.dumps(TITLE) + '\n---\n')
        source = self.base / 's2.json'
        source.write_text(json.dumps(response()))
        out = self.process(self.skill / 'scripts/update_p0_metadata.py', note, '--doi', DOI,
                           '--s2-json', source, '--apply', '--run-dir', self.base / 'archive')
        self.assertTrue(json.loads(out)['applied'])
        self.assertIn('p0_doi:', note.read_text())

    def test_memory_write_failure_is_nonzero_and_manifest_remains_repairable(self):
        code = '''
import json, sys
from unittest.mock import AsyncMock, patch
import scihub_downloader as downloader
sys.argv = ['scihub_downloader.py', './papers', '10.1000/a', '--no-convert', '--result-json', './repair.json']
rows = [{'doi': '10.1000/a', 'success': True, 'method': 'institutional_generic',
         'source_url': 'https://publisher.test/correct.pdf'}]
with patch.object(downloader, 'download_papers', new=AsyncMock(return_value=rows)), patch.object(
    downloader, 'ingest_results', side_effect=OSError('ledger not writable')):
    print(json.dumps({'exit_code': downloader.main()}))
'''
        out = self.process('-c', code)
        self.assertEqual(json.loads(out.splitlines()[-1])['exit_code'], 2)
        self.assertIn('Recording needs coordinator repair', out)
        self.assertTrue((self.base / 'repair.json').is_file())
        self.process(self.script, 'ingest-results', self.base / 'repair.json')
        self.assertTrue(self.ledger.is_file())


if __name__ == '__main__':
    unittest.main()
