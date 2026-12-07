import subprocess
import json
import sys
import tempfile
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import update_p0_metadata as p0

DOI = '10.1037/0033-295X.108.2.291'
TITLE = 'Culture and systems of thought: Holistic versus analytic cognition.'


def response(count=42):
    return {'ok': True, 'command': 'paper', 'requested_at': '2026-10-24T02:00:00+00:00',
            'retrievals': [{'source': 'cache', 'fetched_at': '2026-10-23T01:00:00+00:00'}],
            'data': {'title': TITLE, 'externalIds': {'DOI': DOI}, 'authors': [{'name': 'Richard E. Nisbett'}],
                     'year': 2001, 'journal': {'name': 'Psychological Review'},
                     'url': 'https://www.semanticscholar.org/paper/abcdef', 'citationCount': count}}


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = self.root / 'Papers/2001_Nisbett_culture_PsycholRev'
        self.folder.mkdir(parents=True)
        self.md = self.folder / (self.folder.name + '.md')
        self.prefix = '---\np0_original_title: ' + json.dumps(TITLE) + '\n'
        self.body = '\n\n- 人工笔记 [[链接]] ^stable\n  DOI in a reference is not identity.\n'
        self.set_note()

    def tearDown(self):
        self.tmp.cleanup()

    def set_note(self, fields='', newline='\n'):
        text = self.prefix + fields + '---\n' + self.body
        self.md.write_bytes(text.replace('\n', newline).encode())

    def run_apply(self, data=None, write=True):
        return p0.apply(self.md, data or response(), DOI, write=write, run_dir=self.root/'run')

    def test_roundtrip_and_backup_and_idempotence(self):
        original = self.md.read_bytes()
        self.assertTrue(self.run_apply(write=False)['changed'])
        self.assertEqual(self.md.read_bytes(), original)
        self.assertTrue(self.run_apply()['applied'])
        parsed, _, _ = p0.frontmatter(self.md.read_text())
        self.assertEqual(parsed['p0_citation_count'], 42)
        self.assertEqual(parsed['p0_citation_count_updated_at'], '2026-10-23')
        self.assertNotIn('fileClass', parsed)
        self.assertNotIn('p0_local_pdf', parsed)
        self.assertTrue(self.md.read_text().endswith(self.body))
        self.assertEqual(next((self.root/'run').glob('*.before.md')).read_bytes(), original)
        self.assertFalse(self.run_apply()['changed'])

    def test_null_preserves_snapshot_but_zero_is_real(self):
        self.run_apply()
        result = self.run_apply(response(None))
        self.assertFalse(result['changed'])
        self.run_apply(response(0))
        self.assertEqual(p0.frontmatter(self.md.read_text())[0]['p0_citation_count'], 0)

    def test_invalid_counts_are_rejected_without_writes(self):
        before = self.md.read_bytes()
        for count in [-1, True, 2.5, '3']:
            with self.subTest(count=count), self.assertRaises(p0.Invalid):
                self.run_apply(response(count))
            self.assertEqual(before, self.md.read_bytes())

    def test_identity_mismatch_and_cited_doi_cannot_attach(self):
        for fields in ['p0_doi: 10.1000/other\n', 'p0_author: Someone Else\n']:
            self.set_note(fields)
            before = self.md.read_bytes()
            with self.assertRaises(p0.Invalid):self.run_apply()
            self.assertEqual(before, self.md.read_bytes())
        self.md.write_text('---\np0_original_title: Different article\n---\nReferences: '+DOI)
        with self.assertRaises(p0.Invalid):self.run_apply()

    def test_missing_and_failed_response(self):
        for mutate in [lambda r:r.update(ok=False), lambda r:r['data'].update(authors=[]),
                       lambda r:r['data'].update(externalIds={'DOI':'10.1000/other'}),
                       lambda r:r.update(retrievals=[]), lambda r:r.update(command='search')]:
            data=response();mutate(data)
            with self.assertRaises(p0.Invalid):self.run_apply(data)

    def test_preserve_manual_year_and_foreign_count_source(self):
        self.set_note('p0_year: 2000\np0_citation_count: 90\np0_citation_count_source: Crossref\np0_citation_count_updated_at: 2026-10-23\n')
        row=self.run_apply();current=p0.frontmatter(self.md.read_text())[0]
        self.assertIn('p0_year', row['conflicts'])
        self.assertIn('citation_snapshot', row['conflicts'])
        self.assertEqual(current['p0_year'], 2000)
        self.assertEqual(current['p0_citation_count'], 90)

    def test_duplicate_unclosed_and_nonscalar_yaml_rejected(self):
        for fields in ['p0_year: 2000\np0_year: 2001\n', 'p0_citation_count: [4]\n']:
            self.set_note(fields)
            # An existing malformed count is preserved, never silently coerced.
            if '[4]' in fields:
                self.assertIn('citation_snapshot', self.run_apply()['conflicts'])
            else:
                with self.assertRaises(p0.Invalid):self.run_apply()
        self.md.write_text('---\np0_original_title: '+TITLE)
        with self.assertRaises(p0.Invalid):self.run_apply()

    def test_comments_crlf_multiline_unknown_yaml_preserved(self):
        self.set_note('p0_author: null # keep comment\ncustom:\n  - foo\nlong_note: |\n  useful note\n', newline='\r\n')
        self.run_apply();raw=self.md.read_bytes()
        self.assertIn(b'# keep comment\r\n', raw)
        self.assertIn(b'custom:\r\n  - foo\r\nlong_note: |\r\n  useful note\r\n', raw)
        self.assertTrue(raw.endswith(self.body.replace('\n','\r\n').encode()))
        self.assertFalse(self.run_apply()['changed'])

    def test_aliases_and_bad_response_shapes_never_write(self):
        self.set_note('custom: &shared null\np0_author: *shared\n')
        with self.assertRaises(p0.Invalid):self.run_apply()
        self.set_note()
        for key, value in [('externalIds', []), ('journal', 'bad')]:
            data=response();data['data'][key]=value
            with self.assertRaises(p0.Invalid):self.run_apply(data)
        data=response();data['retrievals']=[None]
        with self.assertRaises(p0.Invalid):self.run_apply(data)

    def test_two_processes_serialize_one_note(self):
        cache=self.root/'s2.json';cache.write_text(json.dumps(response()))
        command=[sys.executable, str(Path(p0.__file__)), str(self.md), '--doi', DOI,
                 '--s2-json', str(cache), '--apply', '--run-dir', str(self.root/'run')]
        processes=[subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(2)]
        results=[]
        for process in processes:
            out,err=process.communicate(timeout=15)
            self.assertEqual(process.returncode,0,err+out)
            results.append(json.loads(out))
        self.assertEqual(sum(r['applied'] for r in results),1)
        self.assertEqual(len(list((self.root/'run').glob('*.before.md'))),1)
        self.assertTrue(self.md.read_text().endswith(self.body))

    def test_equivalent_title_and_doi_do_not_report_false_conflicts(self):
        self.set_note('p0_doi: https://doi.org/'+DOI+'\n')
        self.md.write_text(self.md.read_text().replace(TITLE,TITLE.upper()))
        result=self.run_apply()
        self.assertNotIn('p0_doi',result['conflicts'])
        self.assertNotIn('p0_original_title',result['conflicts'])

    def test_empty_scalar_filled_without_duplicate(self):
        self.set_note('p0_author:\np0_year:\n')
        self.run_apply()
        parsed=p0.frontmatter(self.md.read_text())[0]
        self.assertEqual(parsed['p0_year'],2001)
        self.assertEqual(self.md.read_text().count('p0_author:'),1)

    def test_old_cache_cannot_replace_newer_count(self):
        self.run_apply()
        text=self.md.read_text().replace('2026-10-23','2026-10-24')
        self.md.write_text(text)
        result=self.run_apply(response(9))
        self.assertIn('citation_snapshot',result['conflicts'])
        self.assertEqual(p0.frontmatter(self.md.read_text())[0]['p0_citation_count'],42)

    def test_missing_provenance_and_archive_inside_paper_rejected(self):
        self.set_note('p0_citation_count: 8\n')
        self.assertIn('citation_snapshot',self.run_apply()['conflicts'])
        self.set_note()
        with self.assertRaises(p0.Invalid):
            p0.apply(self.md,response(),DOI,write=True,run_dir=self.folder/'run')


if __name__ == '__main__':unittest.main()
