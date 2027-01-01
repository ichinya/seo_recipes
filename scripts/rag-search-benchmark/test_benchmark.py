import copy
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess
import sys

import benchmark as b


class RankingTests(unittest.TestCase):
    def test_exact_metrics_with_graded_relevance(self):
        value = b.metrics(["b", "a", "c"], {"a": 3, "b": 1})
        self.assertEqual(value["recall@10"], 1)
        self.assertEqual(value["mrr@10"], 1)
        expected = (1 + 7 / math.log2(3)) / (7 + 1 / math.log2(3))
        self.assertAlmostEqual(value["ndcg@10"], expected)
        self.assertAlmostEqual(value["judged_fraction@10"], 2 / 3)

    def test_cutoff_does_not_count_result_eleven(self):
        ranking = [str(i) for i in range(10)] + ["answer"]
        self.assertEqual(b.metrics(ranking, {"answer": 3})["recall@10"], 0)
        self.assertEqual(b.metrics(ranking, {"answer": 3})["mrr@10"], 0)

    def test_duplicate_after_cutoff_is_rejected(self):
        with self.assertRaises(ValueError):
            b.metrics([str(i) for i in range(10)] + ["0"], {"0": 3})

    def test_empty_ranking_is_not_skipped(self):
        self.assertEqual(b.metrics([], {"a": 1}),
                         {"recall@10": 0, "mrr@10": 0, "ndcg@10": 0, "judged_fraction@10": 0})

    def test_bm25_relevance_ties_and_no_matches(self):
        index = b.BM25({"b": "очередь Laravel sitemap", "a": "очередь Laravel sitemap", "c": "фотографии котов"})
        self.assertEqual(index.rank("очередь sitemap"), ["a", "b"])
        self.assertEqual(index.rank("несуществующийтермин"), [])
        self.assertEqual(index.rank(""), [])

    def test_cyrillic_normalization_and_empty_documents(self):
        self.assertEqual(b.tokenize("ЁЖ ёж Ёж"), ["еж"] * 3)
        self.assertEqual(b.BM25({"empty": ""}).rank("тест"), [])


class RunContractTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {"schema_version": 1, "source_revision": "a" * 40,
                         "documents": [{"id": "docs/a.md", "sha256": "0" * 64}, {"id": "docs/b.md", "sha256": "1" * 64}]}
        self.queries = {"schema_version": 1, "judgment_status": "editorial_seed_incomplete", "queries": [
            {"id": "q1", "text": "первый", "relevance": {"docs/a.md": 3}},
            {"id": "q2", "text": "второй", "relevance": {"docs/b.md": 3}}]}
        self.run = {"schema_version": 1, **b.identity(self.manifest, self.queries),
                    "method": "test", "rankings": {"q1": ["docs/a.md"]}}

    def test_missing_query_remains_in_denominator(self):
        result = b.evaluate(self.run, self.manifest, self.queries)
        self.assertEqual(result["missing_queries"], ["q2"])
        self.assertEqual(result["metrics"]["recall@10"], 0.5)

    def test_foreign_revision_corpus_and_query_set_fail(self):
        for key in b.identity(self.manifest, self.queries):
            with self.subTest(key=key):
                altered = {**self.run, key: "other"}
                with self.assertRaises(ValueError):
                    b.evaluate(altered, self.manifest, self.queries)

    def test_unknown_query_or_document_and_duplicate_fail(self):
        for ranking in ({"other": []}, {"q1": ["docs/other.md"]}, {"q1": ["docs/a.md", "docs/a.md"]}):
            with self.subTest(ranking=ranking), self.assertRaises(ValueError):
                b.evaluate({**self.run, "rankings": ranking}, self.manifest, self.queries)

    def test_non_list_results_fail(self):
        with self.assertRaises(ValueError):
            b.evaluate({**self.run, "rankings": {"q1": "docs/a.md"}}, self.manifest, self.queries)

    def test_method_requires_nonempty_name(self):
        for value in (None, "", "  ", 42, {"x": 1}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                b.evaluate({**self.run, "method": value}, self.manifest, self.queries)
        missing = {key: value for key, value in self.run.items() if key != "method"}
        with self.assertRaises(ValueError):
            b.evaluate(missing, self.manifest, self.queries)

    def test_wrong_top_level_types_fail_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "input.json"
            for value in (None, [], 42):
                p.write_text(json.dumps(value))
                with self.subTest(value=value):
                    with self.assertRaises(ValueError):
                        b.evaluate(value, self.manifest, self.queries)
                    with self.assertRaises(ValueError):
                        b.load_manifest(p)
                    with self.assertRaises(ValueError):
                        b.load_queries({"docs/a.md"}, p)

    def assert_cli_rejects(self, raw, message):
        with tempfile.TemporaryDirectory() as tmp:
            source, output = Path(tmp) / "run.json", Path(tmp) / "out.json"
            source.write_text(raw, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-B", str(b.HERE / "benchmark.py"), "evaluate",
                 "--run", str(source), "--output", str(output)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn(message, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output.exists())

    def test_cli_rejects_bad_run_without_traceback_or_output(self):
        self.assert_cli_rejects("null", "must be a JSON object")

    def test_cli_rejects_duplicate_query_key_before_scoring(self):
        manifest = b.load_manifest()
        queries = b.load_queries({row["id"] for row in manifest["documents"]})
        first = queries["queries"][0]
        run = {"schema_version": 1, **b.identity(manifest, queries), "method": "test",
               "rankings": {first["id"]: list(first["relevance"])}}
        # A dict cannot represent the duplicate key in the submitted JSON.
        raw = json.dumps(run)[:-2] + ", " + json.dumps(first["id"]) + ": []}}"
        self.assert_cli_rejects(raw, "duplicate JSON key")

    def test_duplicate_keys_in_manifest_and_judgments(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.json"
            path.write_text('{"schema_version": 1, ' + json.dumps(self.manifest)[1:], encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                b.load_manifest(path)
            raw = json.dumps(self.queries).replace('"docs/a.md": 3', '"docs/a.md": 0, "docs/a.md": 3')
            path.write_text(raw, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                b.load_queries({"docs/a.md", "docs/b.md"}, path)

    def test_private_or_parent_path_is_not_corpus_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "manifest.json"
            for name in ("../secret.md", "/etc/private.md", "docs/../secret.md", "docs\\file.md"):
                value = copy.deepcopy(self.manifest)
                value["documents"][0]["id"] = name
                p.write_text(json.dumps(value))
                with self.subTest(name=name), self.assertRaises(ValueError):
                    b.load_manifest(p)

    def test_source_checksum_is_enforced(self):
        raw = b"# Article\n"
        value = {"source_revision": "a" * 40, "documents": [{"id": "docs/a.md", "sha256": hashlib.sha256(raw).hexdigest()}]}
        with patch.object(b.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = raw
            self.assertEqual(b.load_documents(value), {"docs/a.md": "# Article\n"})
            run.return_value.stdout = b"changed"
            with self.assertRaises(ValueError):
                b.load_documents(value)

    def test_qrels_reject_unknown_document_and_boolean_grade(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "queries.json"
            for labels in ({"docs/other.md": 3}, {"docs/a.md": True}):
                value = copy.deepcopy(self.queries)
                value["queries"][0]["relevance"] = labels
                p.write_text(json.dumps(value))
                with self.subTest(labels=labels), self.assertRaises(ValueError):
                    b.load_queries({"docs/a.md", "docs/b.md"}, p)


if __name__ == "__main__":
    unittest.main()
