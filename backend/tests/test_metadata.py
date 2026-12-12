import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import requests

from journal_tracker.author_enrichment import enrich_paper_authors
from journal_tracker.coverage import CrossrefClient
from journal_tracker.discovery import OpenAlexDiscovery
from journal_tracker.main import _save_discovered_papers
from journal_tracker.metadata import refresh_metadata
from journal_tracker.publication import PublicPaperExporter
from journal_tracker.storage import Paper, PaperStorage


def work(doi="10.1/test", **kwargs):
    return OpenAlexDiscovery()._work_to_paper({
        "id": "https://openalex.org/W42", "doi": doi, "title": "Title", **kwargs,
    })


class MetadataTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.storage = PaperStorage(self.path / "data.db")
        self.oa, self.cr = Mock(), Mock()
        self.oa.metadata_by_doi.return_value = []
        self.cr.work_metadata.return_value = {}

    def paper(self, doi="10.1/test", **kwargs):
        return self.storage.add_paper(Paper(
            title="Stored", doi=doi, link=doi, source_type="openalex",
            **kwargs,
        ))

    def refresh(self):
        return refresh_metadata(self.storage, 25, openalex=self.oa, crossref=self.cr)

    def test_all_authors_and_only_gaps_are_used_on_rediscovery(self):
        authors = [{"author": {"display_name": str(i)}} for i in range(6)]
        authors[-1]["institutions"] = [{"display_name": " A "}, {"display_name": "a"}]
        item = work(authorships=authors)
        self.assertEqual(_save_discovered_papers(self.storage, [item], "initial", {}), 1)
        self.assertEqual(self.storage.get_paper_institutions([1]), {1: ["A"]})
        item = work("10.1/TEST", biblio={"volume": 7, "issue": 2},
                    abstract_inverted_index={"New": [0]})
        self.assertEqual(_save_discovered_papers(self.storage, [item], "rerun", {}), 0)
        p = self.storage.get_paper_by_id(1)
        self.assertEqual((p.volume, p.issue, p.abstract, p.source_run_id), ("7", "2", "New", "initial"))
        item = work("10.1/other", biblio={"volume": 8})
        self.assertEqual(_save_discovered_papers(self.storage, [item], "collision", {}), 0)
        self.assertEqual(self.storage.get_paper_by_id(1).volume, "7")

    def test_batch_matches_doi_and_preserves_curated_fields(self):
        first = self.paper(volume="2", abstract="Keep", is_public=True, relevance="High",
                           summary="Summary", method="综述", bibliography_checked_at="2026-01-01")
        other = self.paper("10.1/other")
        self.storage.replace_paper_author_enrichment(first, [
            {"author_order": 1, "affiliations": ["Original"]},
        ])
        self.oa.metadata_by_doi.return_value = [
            work("10.1/OTHER", biblio={"issue": 9, "volume": 8}),
            work(biblio={"volume": 3, "issue": 4}, abstract_inverted_index={"Bad": [0]}),
        ]
        self.cr.work_metadata.return_value = {
            "10.1/test": {"volume": "2", "issue": "3"},
            "10.1/other": {"author": [{"affiliation": [{"name": "Work institution"}]}]},
        }
        report = self.refresh()
        self.assertEqual((report["changed"], report["institutions"]), (2, 1))
        p = self.storage.get_paper_by_id(first)
        self.assertEqual((p.volume, p.issue, p.abstract), ("2", "3", "Keep"))
        self.assertEqual((p.is_public, p.relevance, p.method, p.summary), (True, "High", "综述", "Summary"))
        self.assertEqual(self.storage.get_paper_institutions([first, other]),
                         {first: ["Original"], other: ["Work institution"]})
        self.assertEqual(self.storage.get_paper_by_id(other).volume, "8")
        self.assertEqual(self.refresh()["selected"], 0)

    def test_no_result_ages_out_and_failure_retries(self):
        self.paper()
        self.oa.metadata_by_doi.side_effect = requests.Timeout()
        self.assertEqual(self.refresh()["retry"], 1)
        self.oa.metadata_by_doi.side_effect = None
        self.assertEqual(self.refresh()["selected"], 1)
        self.assertEqual(self.refresh()["selected"], 0)
        with self.storage._get_connection() as conn:
            conn.execute("UPDATE papers SET metadata_checked_at='2020-01-01'")
            conn.commit()
        self.assertEqual(self.refresh()["selected"], 1)

    def test_author_outage_does_not_become_unavailable(self):
        self.paper()
        self.cr.fetch_authors.side_effect = requests.Timeout()
        self.oa.fetch_paper_authors.return_value = []
        report = enrich_paper_authors(self.storage, self.cr, self.oa)
        self.assertEqual((report["metadata_unavailable"], report["failed_papers"]), (0, 1))
        self.assertEqual(len(self.storage.get_papers_missing_author_enrichment()), 1)

    def test_author_without_affiliations_is_rechecked(self):
        i = self.paper()
        self.storage.replace_paper_author_enrichment(i, [{"author_order": 1, "affiliations": []}])
        self.assertFalse(self.storage.get_papers_missing_author_enrichment())
        with self.storage._get_connection() as conn:
            conn.execute("UPDATE paper_author_enrichment_status SET updated_at='2020-01-01'")
            conn.commit()
        self.assertEqual(len(self.storage.get_papers_missing_author_enrichment()), 1)

    def test_seed_skips_complete_translations_and_preserves_work_affiliations(self):
        path = self.path / "all.json"
        path.write_text(json.dumps([
            {"id": 1, "title": "A", "title_zh": "甲", "source_url": "a", "institutions": ["X"]},
            {"id": 2, "title": "B", "title_zh": "乙", "abstract": "Missing translation", "source_url": "b"},
        ]))
        self.storage.seed_from_public_json(path)
        self.assertEqual([p.id for p in self.storage.get_papers_needing_translation()], [2])
        self.assertEqual(self.storage.get_paper_institutions([1]), {1: ["X"]})
        with self.storage._get_connection() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM paper_author_enrichment").fetchone()[0], 0)

    def test_provider_batch_queries(self):
        oa = OpenAlexDiscovery()
        oa._get_json = Mock(return_value={"results": []})
        cr = CrossrefClient()
        cr._get_json = Mock(return_value={"message": {"items": []}})
        dois = ["10.1/a", "10.1/b"]
        self.assertEqual(oa.metadata_by_doi(dois), [])
        self.assertEqual(cr.work_metadata(dois), {})
        self.assertEqual(oa._get_json.call_args.args[1]["filter"], "doi:10.1/a|10.1/b")
        self.assertEqual(cr._get_json.call_args.args[1]["filter"], "doi:10.1/a,doi:10.1/b")

    def test_export_has_no_silent_record_cap(self):
        with self.storage._get_connection() as conn:
            conn.executemany("""
                INSERT INTO papers (title, link, authors, tags, source_type, screening_status, is_public)
                VALUES ('Test', ?, '', '', 'openalex', 'screened', ?)
            """, [(str(i), i < 1001) for i in range(10001)])
            conn.commit()
        exporter = PublicPaperExporter(self.storage)
        path = self.path / "papers.json"
        exporter.export_json(path)
        self.assertEqual(len(json.loads(path.read_text())), 1001)
        exporter.export_all_journal_updates_json(path)
        self.assertEqual(len(json.loads(path.read_text())), 10001)
