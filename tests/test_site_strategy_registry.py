import sys
from pathlib import Path
from unittest import TestCase

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS_DIR))

import site_strategy_registry as registry


class SiteStrategyRegistryTests(TestCase):
    def test_registry_includes_expected_core_sites(self):
        entries = {entry['key']: entry for entry in registry.site_entries()}

        self.assertIn('annualreviews', entries)
        self.assertIn('elsevier', entries)
        self.assertIn('springer', entries)
        self.assertIn('wiley', entries)
        self.assertIn('apa_psycnet', entries)
        self.assertIn('tandf', entries)
        self.assertIn('sage', entries)
        self.assertIn('cambridge', entries)
        self.assertIn('oxford', entries)
        self.assertIn('cnki', entries)

    def test_build_playwright_handler_patterns_keeps_cnpereading_mirror_generic(self):
        mapping = dict(registry.build_playwright_handler_patterns())
        self.assertNotIn('sage.cnpereading.com', [pattern.pattern for pattern in mapping.keys()])

    def test_detect_site_entry_matches_known_urls(self):
        self.assertEqual(
            registry.detect_site_entry('https://doi.apa.org/doi/10.1037/0022-3514.79.2.224')['key'],
            'apa_psycnet',
        )
        self.assertEqual(
            registry.detect_site_entry('https://www.annualreviews.org/content/journals/10.1146/annurev-clinpsy-061324-074037')['key'],
            'annualreviews',
        )
        self.assertEqual(
            registry.detect_site_entry('https://kns.cnki.net/kcms2/article/abstract?v=test')['key'],
            'cnki',
        )

    def test_markdown_table_contains_expected_columns(self):
        table = registry.markdown_table()
        self.assertIn('| Site family | Hosts | HTTP handler | Playwright handler | Validation | Strategy |', table)
        self.assertIn('Annual Reviews', table)


class LearningLoopTests(TestCase):
    def setUp(self):
        import tempfile
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ledger = self.root / 'events.jsonl'
        self.docs = self.root / 'sites'

    def record(self, doi='10.1000/a', method='meta', outcome='candidate', **extra):
        return registry.record_observation(dict(doi=doi, method=method, outcome=outcome,
            url='https://publisher.test/article?token=secret', access_context='direct', **extra),
            event_path=self.ledger, docs_dir=self.docs)

    def verified(self, doi, method='meta'):
        import hashlib, json
        pdf = self.root / (doi.rsplit('/', 1)[-1] + '.pdf')
        pdf.write_bytes(b'%PDF reviewed fixture')
        evidence = self.root / 'identity-review.md'
        evidence.write_text('Fixture review')
        review = self.root / (pdf.stem + '.json')
        review.write_text(json.dumps(dict(doi=doi, file_path=str(pdf),
            sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(), identity_match=True,
            complete_main_article=True, source_evidence=str(evidence))))
        self.record(doi, method, 'verified', review=str(review))
        return pdf, review

    def test_candidate_cannot_become_verified_without_review(self):
        with self.assertRaises((ValueError, OSError)):
            self.record(outcome='verified')
        self.record()
        stats = registry.strategy_stats(registry.read_events(self.ledger))
        self.assertEqual(len(stats[('publisher.test', 'meta', 'direct')]['candidate']), 1)
        self.assertNotIn('verified', stats[('publisher.test', 'meta', 'direct')])

    def test_changed_pdf_invalidates_review(self):
        pdf, review = self.verified('10.1000/a')
        pdf.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.record(outcome='verified', review=str(review))

    def test_candidate_retry_does_not_erase_review_but_rejection_does(self):
        self.verified('10.1000/a')
        self.record()
        key = ('publisher.test', 'meta', 'direct')
        self.assertEqual(registry.strategy_stats(registry.read_events(self.ledger))[key]['verified'], {'10.1000/a'})
        self.record(outcome='rejected', reason='supplement found during recheck')
        self.assertEqual(registry.strategy_stats(registry.read_events(self.ledger))[key]['rejected'], {'10.1000/a'})

    def test_ranking_needs_two_reviewed_dois_and_preserves_other_hosts(self):
        from types import SimpleNamespace
        candidates = [SimpleNamespace(url='https://publisher.test/a', method='generic'),
                      SimpleNamespace(url='https://other.test/a', method='meta'),
                      SimpleNamespace(url='https://publisher.test/b', method='meta')]
        self.verified('10.1000/a')
        self.assertEqual(registry.rank_candidates(candidates, event_path=self.ledger), candidates)
        self.verified('10.1000/b')
        ranked = registry.rank_candidates(candidates, event_path=self.ledger)
        self.assertIs(ranked[0], candidates[2])
        self.assertIs(ranked[1], candidates[1])
        self.assertCountEqual(ranked, candidates)

    def test_notes_preserve_manual_strategy_and_strip_credentials(self):
        event = self.record(event_id='same', headers={'Cookie': 'private'})
        page = self.docs / 'publisher.test.md'
        page.write_text(page.read_text().replace('## 当前做法与适用条件', 'Manual working steps\n\n## 当前做法与适用条件'))
        self.record(event_id='same')
        self.assertEqual(len(registry.read_events(self.ledger)), 1)
        self.assertIn('Manual working steps', page.read_text())
        self.assertNotIn('secret', self.ledger.read_text())
        self.assertNotIn('Cookie', self.ledger.read_text())
        self.assertEqual(event['url'], 'https://publisher.test/article')

    def test_rejected_review_removes_prior_route_promotion(self):
        from types import SimpleNamespace
        candidates = [SimpleNamespace(url='https://publisher.test/a', method='generic'),
                      SimpleNamespace(url='https://publisher.test/b', method='meta')]
        self.verified('10.1000/a')
        self.verified('10.1000/b')
        self.assertIs(registry.rank_candidates(candidates, event_path=self.ledger)[0], candidates[1])
        self.record('10.1000/b', outcome='rejected', reason='incomplete main text')
        self.assertEqual(registry.rank_candidates(candidates, event_path=self.ledger), candidates)

    def test_landing_only_reviews_do_not_promote_pdf_request_host(self):
        from types import SimpleNamespace
        self.verified('10.1000/a')
        self.verified('10.1000/b')
        events = registry.read_events(self.ledger)
        for event in events:
            event['url_role'] = 'reported_landing'
        import json
        self.ledger.write_text(''.join(json.dumps(e) + '\n' for e in events))
        candidates = [SimpleNamespace(url='https://publisher.test/a', method='generic'),
                      SimpleNamespace(url='https://publisher.test/b', method='meta')]
        self.assertEqual(registry.rank_candidates(candidates, event_path=self.ledger), candidates)

    def test_manifest_ingestion_is_idempotent_and_cannot_self_certify(self):
        import json
        result = self.root / 'result.json'
        result.write_text(json.dumps([dict(doi='10.1000/a', success=True, method='existing',
            strategy_attempts=[dict(url='https://publisher.test/a', method='meta', outcome='verified')])]))
        registry.ingest_results(result, event_path=self.ledger, docs_dir=self.docs)
        registry.ingest_results(result, event_path=self.ledger, docs_dir=self.docs)
        events = registry.read_events(self.ledger)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['outcome'], 'candidate')
