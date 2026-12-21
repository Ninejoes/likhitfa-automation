import tempfile
import unittest
from pathlib import Path

from engine.content_writer import LIKHITFA_EPISODES, clean_cut, select_next_likhitfa_post
from engine.media_renderer import _medallion_tone, _pick_hero_for_text, _wrap_text
from engine.pipeline import run_publish_pipeline


class LikhitfaTests(unittest.TestCase):
    def test_hero_and_caution_tone_matching(self) -> None:
        self.assertEqual(_pick_hero_for_text("ฝันเห็นงู/พญานาค ลางดี", 1), "dream-snake.png")
        self.assertEqual(_medallion_tone("เสี่ยงโชคอย่างมีสติ", 0), "gold")
        self.assertEqual(_medallion_tone("ระวังคำพูดและคนใกล้ตัว", 0), "coral")

    def test_wrap_text_keeps_leading_thai_vowels(self) -> None:
        from PIL import ImageFont
        font = ImageFont.truetype(str(Path("assets/fonts/Kanit-Bold.ttf").resolve()), 60)
        lines = _wrap_text("เมื่อคืนฝันแบบนี้ แปลว่าจะมีโชคเรื่องไหน?", font, 920, max_lines=2)
        self.assertFalse(lines[0].endswith("ไ"))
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
        for old in ("พระพิฆเนศ", "พระแม่ลักษมี", "ท้าวเวสสุวรรณ"):
            self.assertNotIn(old, p.title)
        self.assertTrue(any(d in p.title for d in ("พญานาคราช", "พระพรหม", "พระราหู", "พระโพธิสัตว์กวนอิม")))
        self.assertIn("นะโม ตัสสะ", p.beats[0].spoken_script)
        self.assertIn("จบที่หนึ่ง", p.beats[1].spoken_script)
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
