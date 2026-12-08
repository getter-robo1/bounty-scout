"""Unit tests for Bounty Scout's pure helpers (no model, no network).

Run:  python -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bounty_scout import (
    deadline_wita,
    diff_new,
    format_brief,
    load_seen,
    prize_usd,
    save_state,
)


def _item(id_, **over):
    base = {
        "id": id_,
        "slug": id_,
        "title": f"Bounty {id_}",
        "rewardAmount": 100,
        "deadline": "2026-12-10T00:00:00.000Z",
        "submissionCount": 3,
        "sponsor": {"slug": "make-fun"},
    }
    base.update(over)
    return base


class TestPrize(unittest.TestCase):
    def test_reward_amount(self):
        self.assertEqual(prize_usd(_item("a", rewardAmount=175)), 175.0)

    def test_pot_usd_fallback(self):
        item = _item("a")
        del item["rewardAmount"]
        item["potUsd"] = 250
        self.assertEqual(prize_usd(item), 250.0)

    def test_missing_prize(self):
        item = _item("a")
        del item["rewardAmount"]
        self.assertEqual(prize_usd(item), 0.0)


class TestDeadline(unittest.TestCase):
    def test_utc_to_wita(self):
        # 2026-12-10T00:00:00Z == 10 Dec 2026, 08:00 WITA (UTC+8)
        self.assertEqual(deadline_wita("2026-12-10T00:00:00.000Z"), "10 Des 2026, 08:00 WITA")

    def test_bad_value_passthrough(self):
        self.assertEqual(deadline_wita("nonsense"), "nonsense")


class TestDiff(unittest.TestCase):
    def test_only_unseen(self):
        official = [_item("a"), _item("b"), _item("c")]
        self.assertEqual([i["id"] for i in diff_new(official, {"a", "c"})], ["b"])

    def test_empty_seen_reports_all(self):
        official = [_item("a"), _item("b")]
        self.assertEqual(len(diff_new(official, set())), 2)


class TestBrief(unittest.TestCase):
    def test_new_bounty_brief_indonesian(self):
        brief = format_brief(
            [_item("x", title="Bounty X", rewardAmount=100, submissionCount=0)],
            official_count=12,
            checked_at="8 Des 2026, 12:30 WITA",
        )
        self.assertIn("Bounty X", brief)
        self.assertIn("$100", brief)
        self.assertIn("10 Des 2026, 08:00 WITA", brief)
        self.assertIn("https://make.fun/bounty/x", brief)
        self.assertIn("0 entry", brief)

    def test_no_new_bounty(self):
        brief = format_brief([], official_count=12, checked_at="8 Des 2026, 12:30 WITA")
        self.assertIn("Tidak ada bounty resmi baru", brief)
        self.assertIn("12", brief)


class TestState(unittest.TestCase):
    def test_save_then_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            official = [_item("a"), _item("b")]
            save_state(state_dir, official, "brief test")
            self.assertEqual(load_seen(state_dir), {"a", "b"})
            self.assertEqual((state_dir / "brief.md").read_text(encoding="utf-8"), "brief test")
            data = json.loads((state_dir / "seen.json").read_text(encoding="utf-8"))
            self.assertEqual(data["official_count"], 2)

    def test_missing_seen_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_seen(Path(tmp)), set())


if __name__ == "__main__":
    unittest.main()
