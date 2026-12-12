"""Exercise the production routing through mocked HTTP and disposable SQLite files."""

import io
import json
import os
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import requests
import yaml

from journal_tracker import main
from journal_tracker.config import Config
from journal_tracker.filter import PaperFilter
from journal_tracker.hotspot_labels import TopicLabeler
from journal_tracker.luna import Luna, OpenAIServiceError
from journal_tracker.storage import Paper, PaperStorage


def response(value, status="completed"):
    final = value if isinstance(value, str) else json.dumps(value)
    data = {"status": status, "output": [
        {"type": "reasoning"},
        {"role": "assistant", "type": "message", "phase": "commentary",
         "content": [{"type": "output_text", "text": "ignore intermediate text"}]},
        {"role": "assistant", "type": "message", "phase": "final_answer",
         "content": [{"type": "output_text", "text": final}]},
    ]}
    return Mock(status_code=200, json=lambda: data)


class LunaTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {
            "OPENAI_API_KEY": "test-openai", "ANTHROPIC_API_KEY": "test-legacy",
            "SILICONFLOW_API_KEY": "test-translation", "ANTHROPIC_BASE_URL": "https://legacy.example",
            "AI_MODEL": "legacy-model", "OPENAI_BASE_URL": "https://unused.example",
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        folder = Path(temp.name) / "config"
        folder.mkdir()
        (folder / "journals.yaml").write_text("global_keywords: [example]\n")
        self.config = Config(folder)
        self.db = PaperStorage(self.config.database_path)
        network = patch("requests.Session.post", autospec=True)
        self.post = network.start()
        self.addCleanup(network.stop)
        output = patch("sys.stdout", new_callable=io.StringIO)
        self.log = output.start()
        self.addCleanup(output.stop)

    def paper(self, **fields):
        return self.db.add_paper(Paper(
            title="Example", link="https://example.org/", source_type="openalex",
            journal="Journal", published_date=date.today().isoformat(), **fields,
        ))

    def verify_requests(self, names):
        self.assertEqual(self.post.call_count, len(names))
        for call, name in zip(self.post.call_args_list, names):
            session, endpoint = call.args
            self.assertEqual(endpoint, "https://api.openai.com/v1/responses")
            self.assertEqual(session.headers["Authorization"], "Bearer test-openai")
            self.assertFalse(call.kwargs["allow_redirects"])
            body = call.kwargs["json"]
            self.assertEqual(body["model"], "gpt-6-luna")
            self.assertEqual(body["reasoning"]["effort"], "low" if name else "none")
            self.assertEqual(body["text"]["verbosity"], "low")
            self.assertEqual(body["service_tier"], "default")
            self.assertFalse(body["store"])
            self.assertFalse({"temperature", "messages", "max_tokens"} & body.keys())
            if name:
                fmt = body["text"]["format"]
                self.assertEqual(fmt["name"], name)
                self.assertTrue(fmt["strict"])
                self.assertFalse(fmt["schema"]["additionalProperties"])
            else:
                self.assertNotIn("format", body["text"])

    def test_weekly_screen_translation_and_monthly_output(self):
        pid = self.paper(screening_status="pending", abstract="English abstract")
        self.post.side_effect = [
            response({"relevance": "High", "reason": "理由", "summary": "摘要",
                      "tags": ["AI"], "method": "量化分析"}),
            response("中文标题"), response("中文摘要"),
            response({"topics": [
                {"title": str(n), "description": "介绍", "paper_ids": [pid, 999]} for n in range(3)
            ]}),
        ]
        with patch.object(main, "ingest_journal_updates", return_value=0), \
             patch.object(main, "repair_local_screening_queue", return_value={}), \
             patch.object(main, "backfill_openalex_features", return_value={}):
            self.assertEqual(main.run_weekly_journal_workflow(self.config, verify=False), 0)
        self.verify_requests(["Screening", None, None, "MonthlyTopics"])
        report = json.loads((self.config.data_dir / "reports" / "weekly_run_latest.json").read_text())
        self.assertEqual((report["ai_provider"], report["analysis_model"]), ("openai", "gpt-6-luna"))
        paper = self.db.get_paper_by_id(pid)
        self.assertEqual((paper.method, paper.translation_model), ("量化分析", "gpt-6-luna"))
        public = self.config.public_data_dir
        papers = json.loads((public / "papers.json").read_text())
        self.assertEqual((papers[0]["title_zh"], papers[0]["abstract_zh"]), ("中文标题", "中文摘要"))
        topics = json.loads((public / "hotspots.json").read_text())["topics"]
        self.assertEqual([item["paper_ids"] for item in topics], [[pid]] * 3)
        self.assertEqual(self.db.get_papers_needing_translation(), [])

    def test_method_and_topic_label(self):
        pid = self.paper(screening_status="screened", relevance="High")
        self.post.side_effect = [
            response({"method": "综述"}),
            response({"topics": [{"topic_index": 0, "label_zh": "信息传播", "description": "说明",
                                  "why_hot": "日均发文增多", "keywords": ["media"]}]}),
        ]
        self.assertEqual(main.backfill_method_labels(self.config)["labeled"], 1)
        self.assertEqual(self.db.get_paper_by_id(pid).method, "综述")
        labeler = TopicLabeler(self.config)
        topics = [{"topic_id": "topic_a", "paper_ids": [pid]}]
        candidates = [{"id": pid, "title": "Example"}]
        labeler.label_topics(topics, candidates)
        self.assertEqual(topics[0]["label_zh"], "信息传播")
        labeler.label_topics(topics, candidates)
        self.verify_requests(["Method", "TopicLabels"])

    def test_manual_translation_resumes_at_new_abstract(self):
        pid = self.paper(screening_status="screened")
        self.db.update_paper_translation(pid, "保留旧标题", "", "legacy", self.db.translation_source_hash("Example", ""))
        self.db.fill_work_metadata(self.db.get_paper_by_id(pid), abstract="New abstract")
        self.post.return_value = response("新摘要")
        self.assertEqual(main.translate_paper_library(self.config), 0)
        self.assertEqual(main.translate_paper_library(self.config), 0)
        self.verify_requests([None])
        self.assertIn("New abstract", self.post.call_args.kwargs["json"]["input"])
        self.assertEqual(self.db.get_paper_by_id(pid).title_zh, "保留旧标题")

    def test_missing_and_invalid_credential_never_switch_providers(self):
        pid = self.paper(screening_status="pending")
        del os.environ["OPENAI_API_KEY"]
        self.assertEqual(main.run_doctor(self.config), 1)
        self.assertEqual(main.translate_paper_library(self.config), 2)
        with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY"):
            main.screen_pending_papers(self.config)
        self.post.assert_not_called()
        os.environ["OPENAI_API_KEY"] = "test-openai"
        self.assertEqual(main.run_doctor(self.config), 0)
        self.post.return_value = Mock(status_code=401, text="sensitive response")
        with self.assertRaisesRegex(OpenAIServiceError, "401"):
            main.screen_pending_papers(self.config)
        self.assertEqual(self.db.get_paper_by_id(pid).screening_status, "pending")
        report = main._translation_batch(self.config, 5, weekly=True)
        self.assertEqual((report["http_status"], report["deferred"]), (401, 1))
        self.assertEqual(len(self.db.get_papers_needing_translation()), 1)
        self.verify_requests(["Screening", None])
        self.assertNotIn("sensitive response", self.log.getvalue())
        self.assertNotIn("test-openai", self.log.getvalue())
        os.environ["PAPER_HOT_AI_PROVIDER"] = "invalid"
        with self.assertRaises(ValueError):
            main.run_doctor(self.config)

    def test_incomplete_refusal_and_malformed_results_are_not_persisted(self):
        pid = self.paper(screening_status="pending")
        self.post.return_value = response("半句", "incomplete")
        self.assertEqual(main.translate_paper_library(self.config), 1)
        self.assertFalse(self.db.get_paper_by_id(pid).title_zh)
        self.post.return_value = response({"relevance": "High"})
        with self.assertRaisesRegex(ValueError, "Invalid OpenAI Screening"):
            PaperFilter(config=self.config).filter_paper("Title", "")
        with self.assertRaisesRegex(ValueError, "Invalid OpenAI Screening"):
            PaperFilter(config=self.config).filter_papers([{"title": "Title"}])
        refused = response("ignored")
        refused.json()["output"][-1]["content"] = [{"type": "refusal"}]
        self.post.return_value = refused
        with self.assertRaisesRegex(ValueError, "declined"):
            Luna("test").complete("instructions", "input", 100)

    @patch("journal_tracker.luna.time.sleep")
    def test_retry_only_transient_errors(self, sleep):
        client = Luna("test-openai")
        self.post.side_effect = [
            requests.Timeout(), Mock(status_code=429, headers={"Retry-After": "4"}, json=lambda: {}),
            response("ok"),
        ]
        self.assertEqual(client.complete("system", "input", 256), "ok")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 4])
        self.post.side_effect = [Mock(status_code=429, json=lambda: {"error": {"code": "insufficient_quota"}})]
        with self.assertRaises(OpenAIServiceError):
            client.complete("system", "input", 256)
        self.assertEqual(self.post.call_count, 4)

    def test_explicit_rollback_uses_only_legacy_clients(self):
        os.environ["PAPER_HOT_AI_PROVIDER"] = "legacy"
        with patch("journal_tracker.luna.anthropic.Anthropic") as legacy:
            self.assertEqual(PaperFilter(config=self.config).model, "legacy-model")
            legacy.assert_called_once_with(api_key="test-legacy", base_url="https://legacy.example")
        self.paper(screening_status="screened")
        self.post.return_value = Mock(status_code=200, json=lambda: {"choices": [{"message": {"content": "译名"}}]})
        self.assertEqual(main.translate_paper_library(self.config), 0)
        self.assertEqual(self.post.call_args.args[1], "https://api.siliconflow.cn/v1/chat/completions")
        self.assertEqual(self.post.call_args.kwargs["headers"]["Authorization"], "Bearer test-translation")

    def test_workflows_inject_only_selected_secrets_in_ai_steps(self):
        base = Path(__file__).resolve().parents[2] / ".github/workflows"
        for name in ["weekly-update", "translate-paper-library", "refresh-hotspots",
                     "rebuild-hotspot-network", "backfill-journals", "jcmc-2026-backfill"]:
            job = next(iter(yaml.safe_load((base / (name + ".yml")).read_text())["jobs"].values()))
            self.assertIn("|| 'openai'", job["env"]["PAPER_HOT_AI_PROVIDER"])
            self.assertNotIn("OPENAI_API_KEY", job["env"])
            for step in job["steps"]:
                env = step.get("env", {})
                if any(cmd in step.get("run", "") for cmd in [
                    "weekly-run", "backfill-run", "generate-hotspots", "translate-papers",
                    "build-hotspot-network", "journal-tracker doctor",
                ]):
                    self.assertIn("!= 'legacy' && secrets.OPENAI_API_KEY", env["OPENAI_API_KEY"], name)
                if "uses" in step:
                    self.assertNotIn("OPENAI_API_KEY", env)
                for key in ("ANTHROPIC_API_KEY", "SILICONFLOW_API_KEY"):
                    if key in env:
                        self.assertIn("== 'legacy' && secrets." + key, env[key])
