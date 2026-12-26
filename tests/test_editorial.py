"""Deterministic tests, with no credentials, API calls, posting or voice generation."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from tubepilot import autopost, editorial, ideas, news, pipeline, research, script, server, shorts, store, worker
from tubepilot.animate import premium, storyboard, timeline
from tubepilot.config import Channel, Settings
from tubepilot.llm import Offline


class Writer:
    name = "fixture"

    def __init__(self, *values):
        self.values = iter(values)
        self.prompts = []

    def complete_json(self, prompt, **kwargs):
        self.prompts.append(prompt)
        return next(self.values)


TOPIC = "How will ChatGPT, Astra and Claude affect banking costs and consumer fraud?"
TITLE = "ChatGPT, Astra and Claude in banking – lower costs or more fraud?"
SPOKEN = "ChatGPT, Astra and Claude could affect how banks monitor payments. The outcome is uncertain."
PLAN = {"names": ["Astra", "Claude", "a hallucinated name"], "current": True, "queries": ["banking costs"]}
REPORTS = [dict(id=f"S{i}", publisher=pub, title=title, excerpt="This is an illustrative excerpt about banking costs and risks.",
                date=datetime.now(timezone.utc).date().isoformat(), url=f"https://example.org/{i}")
           for i, (pub, title) in enumerate([("Daily", "Astra and ChatGPT in banking"), ("Weekly", "Claude for banks")], 1)]
VERDICT = dict(on_topic=True, supported=True, balanced=True,
               evidence=[dict(scene=1, claim="Some AI applications are being discussed", ids=["S1", "S2"])])
DRAFT = {"title": TITLE, "scenes": [{"narration": SPOKEN}]}


class DeskTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, TUBEPILOT_DATA_DIR=temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.ch = Channel(id="economy", niche="Banking, AI and economics")
        self.settings = Settings.load("tester")
        self.p = pipeline.new_project(self.settings, self.ch, TOPIC)

    def brief(self, reports=REPORTS):
        with patch.object(news, "search", return_value=reports):
            return editorial.prepare(self.p, self.ch, self.settings, Writer(PLAN))

    def test_brief_and_queries_keep_all_requested_names(self):
        b = self.brief()
        self.assertEqual(b["names"], ["ChatGPT", "Astra", "Claude"])
        for name in b["names"]:
            self.assertIn(name, " ".join(b["queries"]))
        self.assertEqual(b["topic"], TOPIC)

    def test_follow_up_targets_missing_subject_and_avoids_paid_search(self):
        with patch.object(news, "search", side_effect=[[REPORTS[0]], [REPORTS[1]]]) as search:
            b = editorial.prepare(self.p, self.ch, self.settings, Writer(PLAN))
        self.assertTrue(search.call_args.kwargs["follow_up"])
        self.assertIn("Claude", search.call_args.args[0][0])
        self.assertEqual(len(b["sources"]), 2)
        with patch.object(news, "_search", return_value=[]) as fetch:
            self.settings.tavily_api_key = "fixture"
            news.search(["Claude banking"], TOPIC, self.settings, follow_up=True)
            self.assertEqual({c.args[0][0] for c in fetch.call_args_list}, {"Google", "Bing"})

    def test_unrelated_news_and_fake_leads_rejected(self):
        with self.assertRaisesRegex(ValueError, "No recent reporting"):
            self.brief([dict(REPORTS[0], title="A story about banking")])
        bad = Writer({"ideas": [{"topic": TOPIC, "source_id": "S900"}]})
        self.assertEqual(ideas.generate_ideas(self.ch, bad, [], context={"reports": REPORTS}), [])

    def test_history_does_not_require_a_recent_event(self):
        now = datetime.now(timezone.utc)
        self.assertFalse(editorial._is_current("IPL transfers in 2021", {"current": False}, now))
        self.assertFalse(editorial._is_current("How New York got its name", {"current": False}, now))
        self.assertTrue(editorial._is_current("How have IPL transfers changed since 2021?", {}, now))

    def test_no_current_sources_preserves_request_and_stops(self):
        with self.assertRaisesRegex(ValueError, "No recent reporting"):
            self.brief([])
        self.assertEqual(store.read_project(self.p.dir)["topic"], TOPIC)

    def test_repair_generic_title_and_retain_evidence(self):
        b = self.brief()
        writer = Writer({}, {"title": "How AI works", "scenes": [{"narration": "AI helps."}]}, DRAFT, VERDICT, {})
        draft = script.write_script(TOPIC, self.ch, writer, ["Use a personal hook"], b)
        self.assertEqual(draft.title, TITLE)
        self.assertEqual(b["drafts"], 2)
        self.assertEqual(b["evidence"][0]["ids"], ["S1", "S2"])
        self.assertEqual(editorial.checks(self.p.data), [])
        self.assertIn("S1", writer.prompts[0])
        self.assertIn("Astra", writer.prompts[2])
        self.assertIn("personal hook", writer.prompts[1])

    def test_year_and_angle_guard(self):
        b = self.brief()
        old = str(int(b["date"][:4]) - 3)
        draft = script._parse(TOPIC, {**DRAFT, "scenes": [{"narration": SPOKEN + " In " + old + "."}]})
        self.assertIn("old years", editorial.assess(Writer(), b, draft)[0][0])
        verdict = {**VERDICT, "balanced": False}
        # A style complaint no longer throws the script away: it is kept and held for review.
        script.write_script(TOPIC, self.ch, Writer({}, DRAFT, verdict, DRAFT, verdict, DRAFT, verdict, {}), brief=b)
        self.assertTrue(any("counterargument" in w for w in b["warnings"]))

    def test_missing_source_id_cannot_pass(self):
        b = self.brief()
        bad = dict(VERDICT, evidence=[dict(scene=1, claim="inaccurate", ids=["S999"]),
                                     dict(scene=-1, claim="unsupported", ids=["S1"])])
        errors, _ = editorial.assess(Writer(bad), b, script._parse(TOPIC, DRAFT))
        self.assertTrue(errors)
        self.assertEqual(b["evidence"], [])

    def test_weak_reporting_or_failed_critic_holds_automatic_posting(self):
        b = self.brief([REPORTS[0]])
        for writer in [Writer(VERDICT), Writer(None)]:
            draft = script._parse(TOPIC, DRAFT)
            errors, warnings = editorial.assess(writer, b, draft)
            editorial.finish(b, errors, warnings, 0)
            proj = dict(status="ready", checks=editorial.checks(self.p.data))
            self.assertIn("quality check failed", autopost.hold_reason("tester", self.ch, proj))

    def test_pipeline_human_voice_resume_keeps_original_research(self):
        llm = Writer(PLAN, {}, DRAFT, VERDICT, {})
        self.p.data["voice_mode"] = "human"
        with patch.object(news, "search", return_value=REPORTS) as search, patch.object(pipeline, "get_llm", return_value=llm):
            for _ in range(2):
                pipeline.run_project(self.p, self.settings, self.ch)
                self.assertEqual(self.p.data["status"], "needs_voice")
            search.assert_called_once()
        self.assertEqual(store.read_project(self.p.dir)["research"]["evidence"][0]["scene"], 1)

    def test_solo_short_and_scratch_reset(self):
        b = self.brief()
        d = dict(title=TITLE, scenes=[dict(narration=SPOKEN)] * 4)
        got = shorts.write_solo(Writer(d, VERDICT), TOPIC, self.ch, brief=b)
        self.assertEqual(got[0].title, TITLE)
        (self.p.dir / "short_script.json").write_text("{}")
        worker.reset_all(self.p.dir)
        self.assertFalse((self.p.dir / "short_script.json").exists())
        self.assertNotIn("research", store.read_project(self.p.dir))

    def test_other_kinds_and_offline_do_not_search(self):
        with patch.object(news, "search") as search:
            for kind in ("quiz", "stories"):
                self.assertIsNone(editorial.prepare(self.p, Channel(kind=kind), self.settings, Writer()))
            self.assertIsNone(editorial.prepare(self.p, self.ch, self.settings, Offline()))
            search.assert_not_called()

    def test_evergreen_can_still_be_written_without_news(self):
        self.p.data["topic"] = "How compound interest works"
        with patch.object(news, "search", return_value=[]):
            b = editorial.prepare(self.p, self.ch, self.settings, Writer({"current": False}))
        self.assertFalse(b["current"])

    def test_old_results_not_reintroduced_from_cache(self):
        self.assertEqual(research.digest({"videos": [{"published": "2023-06-04"}]}), "")

    def test_manual_and_fresh_idea_priority(self):
        old = (datetime.now(timezone.utc) - timedelta(days=9)).date().isoformat()
        store.add_ideas("tester", self.ch.id, [{"source": "ai", "topic": "Old report", "score": 10, "news_date": old},
                                                  {"source": "ai", "topic": "Evergreen", "score": 10},
                                                  {"source": "ai", "topic": "Evergreen two", "score": 7}])
        writer = Writer({"ideas": [{"topic": TOPIC, "source_id": "S1", "score": 8, "test": "Open with a cost"}]})
        fresh = ideas.generate_ideas(self.ch, writer, [], context={"reports": REPORTS})
        store.add_ideas("tester", self.ch.id, fresh)
        self.assertEqual(worker._best_idea("tester", self.ch, self.settings)["topic"], TOPIC)
        store.add_ideas("tester", self.ch.id, [{"topic": "My own idea"}])
        self.assertEqual(worker._best_idea("tester", self.ch, self.settings)["topic"], "My own idea")

    def test_full_brief_through_api(self):
        store.save_channel("tester", self.ch.to_dict(), self.ch.id)
        topic = TOPIC + " What are the trade-offs?" * 14 + " Compare direct costs."
        p = server.create_project(server.NewProject(channel=self.ch.id, topic=topic), "tester")
        self.assertEqual(p["topic"], topic)

    def test_feed_safety_age_and_deduplication(self):
        now = datetime(2026, 12, 24, 15, tzinfo=timezone.utc)
        item = """<item><title>IPL and PSL - Daily</title><source>Daily</source><link>{}</link>
        <pubDate>{}</pubDate><description>Some additional text describing a cricket story for a fixture.</description></item>"""
        rss = "<rss>" + "".join(item.format(url, date) for url, date in [
            ("https://example.com/x", "Thu, 24 Dec 2026 08:30:00 GMT"),
            ("javascript:alert(0)", "Thu, 24 Dec 2026 08:30:00 GMT"),
            ("https://example.com/old", "2023-02-13T10:00:00Z"),
            ("https://example.com/future", "2027-02-13T10:00:00Z"),
            ("https://example.com/unknown", "bad")]) + "</rss>"
        rows = news.parse_feed(rss.encode(), now, 7)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "IPL and PSL")
        self.assertEqual(len(news.select(rows * 3, "IPL to PSL")), 1)
        self.assertFalse(news.parse_feed(b"<!DOCTYPE rss><rss/>", now, 7))

    def test_cricket_movement_not_genericized(self):
        self.p.data["topic"] = "Are players moving from IPL to PSL this season?"
        b = self.brief([dict(REPORTS[0], title="IPL and PSL registration")])
        self.assertEqual(b["names"], ["IPL", "PSL"])
        self.assertTrue(b["current"])
        self.assertTrue(editorial.assess(Writer(), b, script._parse("Cricket", DRAFT))[0])

    def test_money_starter_rule_only(self):
        path = self.settings.data_dir / "test.yaml"
        ch = Channel(id="money-explained", rules=["Only use well-established historical facts. Do not invent numbers, dates or quotes.",
                                                   "Never give a stock tip."])
        ch.save(path)
        loaded = Channel.load(path)
        self.assertIn("current events", loaded.rules[0])
        self.assertEqual(loaded.rules[1], ch.rules[1])


class MotionTests(unittest.TestCase):
    def test_layout_rotation_preserves_labels_and_time_anchors(self):
        shots = [[dict(shape="donut", value="34%", at="thirty four", label="Share")] for _ in range(3)]
        self.assertEqual([row[0]["shape"] for row in storyboard.vary(shots)], ["donut", "waffle", "donut"])
        self.assertEqual(timeline._parts(shots[1][0]), ["thirty four"])
        self.assertIsNone(storyboard.clean_shot({"shape": "waffle", "value": "33.3%"}))

    def test_build_both_aspect_ratios(self):
        items = [dict(label="Payment", at="payment"), dict(label="Bank", at="bank")]
        shapes = [dict(shape="split", left=items[0], right=items[1]), dict(shape="waffle", value="37%"),
                  dict(shape="circuit", items=items), dict(shape="focus", text="Costs <script> here", key="Costs")]
        shots = [timeline.Shot(i, d["shape"], storyboard.clean_shot(d), 4*i, 4*i+4, [4*i+0.5, 4*i+1])
                 for i, d in enumerate(shapes)]
        for size in ((1920, 1080), (1080, 1920)):
            css, body, js, spec, *_ = premium.build(timeline.Clock(16, shots, [], [], []), size, "#ffcc00", 8, True)
            self.assertNotIn("<script>", body)
            self.assertEqual(body.count('class="lit"'), 37)
            self.assertEqual(body.count('class="dim"'), 63)
            self.assertIn("split-card", body)
            self.assertIn("finder", body)
            self.assertIn("circuit", body)
            self.assertTrue(all(o["t"] >= 0 for o in spec["ops"]))


if __name__ == "__main__":
    unittest.main()
