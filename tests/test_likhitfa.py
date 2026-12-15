import tempfile
import unittest
from pathlib import Path

from engine.content_writer import LIKHITFA_EPISODES, clean_cut, select_next_likhitfa_post
from engine.pipeline import run_publish_pipeline


class LikhitfaTests(unittest.TestCase):
    def test_clean_cut_thai_safe(self) -> None:
        s = "เสริมดวงการเงินและการงานประจำสัปดาห์นี้อย่างมีสติ"
        cut = clean_cut(s, 25)
        self.assertLessEqual(len(cut), 25)
        self.assertTrue(cut)

    def test_select_skips_posted(self) -> None:
        p = select_next_likhitfa_post(posted_titles=[LIKHITFA_EPISODES[0]["title"]])
        self.assertNotEqual(p.title, LIKHITFA_EPISODES[0]["title"])
        self.assertEqual(len(p.beats), 4)

    def test_deity_randomization_avoids_recent(self) -> None:
        p = select_next_likhitfa_post(
            slot_time="21:00",
            posted_titles=["บูชาพระพิฆเนศ", "บูชาพระแม่ลักษมี", "บูชาท้าวเวสสุวรรณ"],
        )
        self.assertIn("พญานาคราช", p.title)
        self.assertEqual(len(p.hashtags), 5)

    def test_dry_run_photo_card_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = run_publish_pipeline(
                mode="photo-post",
                output_path=Path(td) / "card.png",
                publish=False,
                history_path=Path(td) / "hist.json",
            )
            self.assertEqual(res["facebook"], "render_only")
            self.assertTrue(Path(res["output_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
