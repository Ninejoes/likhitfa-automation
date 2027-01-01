import tempfile
import unittest
from pathlib import Path

from engine.content_writer import LIKHITFA_EPISODES, LikhitfaBeat, LikhitfaPost, clean_cut, select_next_likhitfa_post
from engine.media_renderer import _medallion_tone, _motion_scene, _pick_hero_for_text, _portrait_for_beat, _wrap_text
from engine.pipeline import run_publish_pipeline


class LikhitfaTests(unittest.TestCase):
    def test_hero_and_caution_tone_matching(self) -> None:
        self.assertEqual(_pick_hero_for_text("ฝันเห็นงู/พญานาค ลางดี", 1), "naga.png")
        self.assertEqual(_medallion_tone("เสี่ยงโชคอย่างมีสติ", 0), "gold")
        self.assertEqual(_medallion_tone("ระวังคำพูดและคนใกล้ตัว", 0), "coral")

    def test_portrait_for_beat_never_crashes_for_all_deities(self) -> None:
        deity_titles = [
            "บูชาพระพิฆเนศ", "บูชาพระแม่ลักษมี", "บูชาท้าวเวสสุวรรณ", "บูชาเจ้าแม่กวนอิม",
            "บูชาพระราหู", "บูชาพญานาคราช", "บูชาพระพรหม", "บูชาพระศิวะ",
            "บูชาพระนารายณ์", "บูชาพระแม่อุมาเทวี", "บูชาพระแม่กาลี", "บูชาพระแม่สุรัสวดี",
            "บูชาพญาครุฑ", "บูชาเทพที่ไม่รู้จักชื่อ",
        ]
        fonts_dir = Path("assets/fonts")
        for title in deity_titles:
            post = LikhitfaPost(
                title=title,
                category=f"บทสวด & คำอวยพรองค์เทพ ({title})",
                summary="สรุป",
                bullets=["a", "b", "c"],
                caption="cap",
                hashtags=["#ลิขิตฟ้า"],
                beats=[
                    LikhitfaBeat("hook", "บูชา", title, "ตั้งจิตอธิษฐาน", "นะโม ตัสสะ ภะคะวะโต"),
                    LikhitfaBeat("focus", "คาถา", "สวดจบที่หนึ่ง", "ใจสงบ", "สวดช้าๆ ชัดถ้อยชัดคำ"),
                    LikhitfaBeat("boost", "รับพร", "เสริมสิริมงคล", "สมหวัง", "ขอบารมีคุ้มครอง"),
                    LikhitfaBeat("cta", "สาธุ", "ก่อนพักผ่อน", "นึกถึงสิ่งดี", "ขอให้คืนนี้ใจสงบ"),
                ],
            )
            p = _portrait_for_beat(post, 0)
            self.assertIsNotNone(p, f"Expected portrait/emblem for {title}")
            self.assertTrue(p.is_file(), f"Missing file for {title}: {p}")
            # Render 1 actual frame to confirm zero runtime errors
            frame_bytes = next(_motion_scene(post, 0, fonts_dir, [0.5], 30, 1080, 1920))
            self.assertEqual(len(frame_bytes), 1080 * 1920 * 3)

    def test_motion_scene_renders_celestial_non_deity(self) -> None:
        post = select_next_likhitfa_post(posted_titles=[])
        post_plain = LikhitfaPost(
            title="สีเสื้อมงคลประจำวัน",
            category="ดวงประจำวัน",
            summary="สรุป",
            bullets=["a", "b", "c"],
            caption="cap",
            hashtags=["#ลิขิตฟ้า"],
            beats=post.beats,
        )
        frame_bytes = next(_motion_scene(post_plain, 0, Path("assets/fonts"), [0.5], 30, 1080, 1920))
        self.assertEqual(len(frame_bytes), 1080 * 1920 * 3)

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
        self.assertTrue(
            any(k in p.beats[0].spoken_script for k in ("นะโม ตัสสะ", "โอม", "นำมอ", "ขอนอบน้อม")),
            f"Missing opening invocation in: {p.beats[0].spoken_script}",
        )
        self.assertGreaterEqual(len(p.beats[1].spoken_script.strip()), 15)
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
