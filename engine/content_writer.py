"""Likhitfa 6-slot daily + 7-day rotating Thai Horoscope, Lucky Colors & Lucky Numbers content writer."""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import requests

logger = logging.getLogger(__name__)

GEMINI_MODELS = ("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-pro-preview")
_THAI_ATTACHED = frozenset("\u0e30\u0e31\u0e32\u0e33\u0e34\u0e35\u0e36\u0e37\u0e38\u0e39\u0e3a\u0e45\u0e46\u0e47\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4d\u0e4e")

# 7-day rotating theme table (0=Mon .. 6=Sun) matching the user's schedule chart
WEEKLY_THEMES: dict[int, dict[str, str]] = {
    0: {
        "day": "วันจันทร์",
        "theme": "การงาน",
        "11:30": "3 ราศีงานเด่น",
        "15:00": "เลขมงคลเสริมงาน",
        "18:30": "ดวงคนเกิด 7 วัน",
        "21:00": "เปิดไพ่การงาน",
    },
    1: {
        "day": "วันอังคาร",
        "theme": "การเงิน",
        "11:30": "3 ราศีการเงินเด่น",
        "15:00": "เลขมงคลเรียกทรัพย์",
        "18:30": "นิสัยการเงินตามราศี",
        "21:00": "เปิดไพ่การเงิน",
    },
    2: {
        "day": "วันพุธ",
        "theme": "โชคลาภ",
        "11:30": "3 ราศีโชคเด่น",
        "15:00": "ทำนายฝันและตัวเลข",
        "18:30": "เลือกเลขที่ชอบ",
        "21:00": "เปิดไพ่โชคลาภ",
    },
    3: {
        "day": "วันพฤหัสบดี",
        "theme": "เสริมดวง",
        "11:30": "ราศีที่ผู้ใหญ่สนับสนุน",
        "15:00": "เคล็ดลับเสริมดวง",
        "18:30": "บทสวดและคำอธิษฐาน",
        "21:00": "เปิดไพ่คำแนะนำ",
    },
    4: {
        "day": "วันศุกร์",
        "theme": "ความรัก",
        "11:30": "3 ราศีเสน่ห์แรง",
        "15:00": "เลขมงคลความรัก",
        "18:30": "ดวงเนื้อคู่",
        "21:00": "เปิดไพ่ความรัก",
    },
    5: {
        "day": "วันเสาร์",
        "theme": "ดวงชะตา",
        "11:30": "ราศีที่มีโอกาสใหม่",
        "15:00": "ดวงจีนปาจื้อ",
        "18:30": "ทายนิสัยตามวันเกิด",
        "21:00": "ไพ่เตือนใจ",
    },
    6: {
        "day": "วันอาทิตย์",
        "theme": "ดวงสัปดาห์ใหม่",
        "11:30": "3 ราศีเด่นสัปดาห์หน้า",
        "15:00": "ฤกษ์มงคลสัปดาห์หน้า",
        "18:30": "สรุปดวงประจำสัปดาห์",
        "21:00": "เปิดดวงวันจันทร์",
    },
}


def clean_cut(text: str, limit: int) -> str:
    s = " ".join((text or "").split()).strip()
    if len(s) <= limit:
        return s
    sp = s[:limit].rfind(" ")
    if sp >= limit // 2:
        return s[:sp].strip()
    cut = limit
    while cut > limit // 2 and s[cut] in _THAI_ATTACHED:
        cut -= 1
    return s[:cut].strip()


@dataclass
class LikhitfaBeat:
    beat_id: str
    tag: str
    headline: str
    bullet: str
    spoken_script: str


@dataclass
class LikhitfaPost:
    title: str
    category: str
    summary: str
    bullets: list[str]
    caption: str
    hashtags: list[str]
    beats: list[LikhitfaBeat] = field(default_factory=list)


LIKHITFA_EPISODES: list[dict[str, Any]] = [
    {
        "title": "สีเสื้อมงคลประจำวัน! เช็กสีเสริมงาน เงิน เมตตา และสีกาลกิณีที่ควรเลี่ยงก่อนออกจากบ้าน",
        "category": "สีเสื้อมงคลประจำวัน",
        "summary": "เช็กโทนสีเสื้อประจำวันก่อนออกจากบ้าน ช่วยเสริมความมั่นใจ เปิดทางผู้ใหญ่เอ็นดู และเสริมจังหวะการเจรจาพร้อมเลขนำโชค",
        "bullets": [
            "สีเด่นเสริมการงาน & บารมี: โทนน้ำเงินเข้ม ทอง และขาวสะอาดตา • เลขเด่น 15, 59",
            "สีเสริมการเงิน & โชคลาภ: โทนเขียวเหนี่ยวทรัพย์ ครีม และเหลืองอ่อน • เลขเด่น 24, 46",
            "สีที่ควรเลี่ยงในวันสำคัญ: โทนหม่นทึบ • เลขมงคลภาพรวม 4 – 5 – 9 (45, 59, 459)",
        ],
        "hashtags": ["#ลิขิตฟ้า", "#สีเสื้อมงคล", "#ดูดวงวันนี้", "#สายมู", "#เลขมงคล"],
        "beats": [
            ("hook", "สีเสื้อมงคล", "เช็กสีเสื้อมงคลประจำวันก่อนออกจากบ้าน!", "ใส่ถูกสีช่วยเปิดดวงการงานและคำพูดทั้งวัน", "สวัสดีตอนเช้าค่ะ ลิขิตฟ้าพาเช็กสีเสื้อมงคลประจำวันก่อนออกจากบ้านนะคะ"),
            ("focus", "เสริมงาน & เงิน", "น้ำเงิน ทอง เสริมงาน • เขียว ครีม เสริมทรัพย์", "เหมาะกับวันคุยงาน ประชุม และปิดการขาย", "อยากเด่นเรื่องงานเน้นสีน้ำเงินหรือขาว ส่วนเน้นการเงินให้เลือกโทนเขียวหรือครีมค่ะ"),
            ("boost", "เลขนำโชควันนี้", "เลขมงคลเสริมพลังวันนี้เด่น 4 – 5 – 9", "จับคู่เลขนำโชค 15, 24, 59 และ 459", "สำหรับเลขมงคลประจำวันวันนี้เด่น 4, 5, 9 โปรดใช้วิจารณญาณนะคะ"),
            ("cta", "คอมเมนต์วันเกิด", "วันนี้คุณใส่สีอะไร พิมพ์บอกกันได้เลยค่ะ", "แชร์เก็บไว้เช็กก่อนแต่งตัวทุกเช้านะคะ", "วันนี้แต่งตัวสีอะไรกันบ้าง พิมพ์บอกลิขิตฟ้าใต้โพสต์นี้ได้เลยค่ะ"),
        ],
    },
    {
        "title": "4 ราศีดวงการเงินพุ่งแรง! จัดอันดับราศีดวงเด่นการเงิน-การงานและเลขนำโชค",
        "category": "จัดอันดับราศีดวงเด่น",
        "summary": "ดวงดาวการเงินโคจรเข้าตำแหน่งส่งเสริม 4 ราศีที่มีเกณฑ์ได้รับข่าวดีเรื่องรายได้ งานเสริม และผลตอบแทนจากการลงมือทำ",
        "bullets": [
            "อันดับ 1 เมษ & สิงห์: งานที่ทุ่มเทเริ่มออกดอกออกผล ผู้ใหญ่สนับสนุน • เลขเด่น 15, 59",
            "อันดับ 2 ตุลย์ & มังกร: มีเกณฑ์ได้โชคจากคำพูด การเจรจา และโอกาสใหม่ • เลขเด่น 24, 46",
            "เลขมงคลภาพรวมประจำวัน: 4 – 5 – 9 (จับคู่ 45, 59, 459 โปรดใช้วิจารณญาณ)",
        ],
        "hashtags": ["#ลิขิตฟ้า", "#ดูดวง12ราศี", "#จัดอันดับราศี", "#ดวงการเงิน", "#เลขเด็ด"],
        "beats": [
            ("hook", "จัดอันดับราศี", "4 ราศีดวงการเงินพุ่งแรง มีเกณฑ์รับข่าวดี!", "เช็กเลยมีราศีคุณและเลขนำโชคหรือเปล่า", "สวัสดีค่ะ ลิขิตฟ้าพาจัดอันดับ 4 ราศีที่จังหวะการเงินกำลังเปิดทางรับข่าวดีนะคะ"),
            ("focus", "เมษ & สิงห์", "งานเด่นผู้ใหญ่หนุน มีเกณฑ์ได้ทรัพย์เพิ่ม", "เลขนำโชคประจำตัวช่วงนี้คือ 15 และ 59", "ชาวราศีเมษและสิงห์ ช่วงนี้งานที่ทำไว้มานานเริ่มเห็นผล เลขนำโชคคือ 15 และ 59 ค่ะ"),
            ("boost", "ตุลย์ & มังกร", "พูดแล้วได้ทรัพย์ ปิดดีลเจรจาราบรื่น", "เลขนำโชคเสริมเสน่ห์คือ 24, 46 และ 459", "ส่วนราศีตุลย์และมังกร โดดเด่นเรื่องคำพูดและการเจรจา เลขเด่นคือ 24 และ 46 ค่ะ"),
            ("cta", "คอมเมนต์รับพลัง", "พิมพ์ราศีของคุณไว้ใต้โพสต์เพื่อรับพลังดี", "เรื่องความเชื่อ • โปรดใช้วิจารณญาณในการรับชม", "มีราศีใครกันบ้าง พิมพ์ราศีของคุณไว้ใต้โพสต์เพื่อรับพลังงานดีๆ ไปด้วยกันนะคะ"),
        ],
    },
    {
        "title": "แนวทางเลขเด็ด & ทำนายฝันยอดฮิต! ฝันเห็นงู-น้ำ-เงินทอง สื่อลางดีและเลขเด่นอะไร",
        "category": "เลขนำโชค & ความเชื่อ",
        "summary": "รวมความหมายความฝันยอดนิยมตามตำราโบราณ พร้อมแนวทางเลขมงคล 2 ตัว 3 ตัวประจำวันสำหรับสายมูและคนชอบเสี่ยงโชคอย่างมีสติ",
        "bullets": [
            "ฝันเห็นพญานาค/งูใหญ่: สื่อถึงโชคลาภและคู่ครองอุปถัมภ์ • เลขเด่น 5, 6, 9 (56, 59, 569)",
            "ฝันเห็นน้ำใสไหลเย็น/จับปลา: สื่อถึงทรัพย์สินและความคล่องตัว • เลขเด่น 2, 7, 8 (28, 78, 278)",
            "เลขมงคลเสริมพลังประจำวันจากลิขิตฟ้า: เด่น 4 – 5 – 9 (จับคู่ 45, 59, 495)",
        ],
        "hashtags": ["#ลิขิตฟ้า", "#เลขเด็ด", "#เลขมงคล", "#ทำนายฝัน", "#แนวทางเลขเด็ด"],
        "beats": [
            ("hook", "ทำนายฝัน & เลขเด็ด", "เมื่อคืนฝันแบบนี้ แปลว่าจะมีโชคเรื่องไหน?", "เช็กความหมายความฝันและเลขมงคลประจำวัน", "เมื่อคืนใครฝันแม่นๆ มาเช็กความหมายตามตำราทำนายฝันพร้อมเลขมงคลประจำวันกับลิขิตฟ้าค่ะ"),
            ("focus", "ฝันเห็นงู/พญานาค", "ลางดีเรื่องโชคลาภและผู้ใหญ่อุปถัมภ์", "เลขมงคลตามตำราคือ 5, 6, 9 และ 569", "ตามตำราโบราณ ฝันเห็นงูใหญ่หรือพญานาค มักสื่อถึงพลังเมตตาและโชคลาภ เลขเด่นคือ 5, 6, 9 ค่ะ"),
            ("boost", "ฝันเห็นน้ำใส/จับปลา", "การเงินกำลังไหลลื่น มีข่าวดีเรื่องงาน", "เลขเด่นเสริมดวงคือ 2, 7, 8 และ 278", "ส่วนฝันเห็นน้ำใสหรือจับปลา สื่อถึงความอุดมสมบูรณ์และการเงินที่คล่องตัวขึ้นค่ะ"),
            ("cta", "แนวทางวันนี้", "เลขมงคลลิขิตฟ้าวันนี้เด่น 4 – 5 – 9", "โปรดใช้วิจารณญาณ พิมพ์ความฝันไว้ใต้โพสต์ได้เลย", "สำหรับเลขมงคลประจำวันเด่น 4, 5, 9 เมื่อคืนฝันเห็นอะไรกันบ้าง คอมเมนต์มาคุยกันได้เลยค่ะ"),
        ],
    },
    {
        "title": "เปิดไพ่ลิขิตฟ้าก่อนนอน! เลือกไพ่ 3 ใบเช็กดวงวันพรุ่งนี้และข้อคิดเสริมกำลังใจ",
        "category": "เปิดดวงก่อนนอน",
        "summary": "ตั้งจิตให้นิ่งก่อนพักผ่อน แล้วเลือกไพ่ใบที่ 1, 2 หรือ 3 เพื่อเปิดคำทำนายวันพรุ่งนี้ เคล็ดลับเสริมดวง และเลขนำโชคประจำตัว",
        "bullets": [
            "ไพ่ใบที่ 1 (The Sun): จังหวะฟ้าเปิด ข่าวดีเรื่องงานและผู้ใหญ่เมตตา • เลขนำโชค 19, 59, 915",
            "ไพ่ใบที่ 2 (The Star): เงินหมุนคล่อง มีเกณฑ์ได้โชคจากคนใกล้ตัว • เลขนำโชค 24, 64, 426",
            "ไพ่ใบที่ 3 (Wheel of Fortune): จุดเปลี่ยนสำคัญ โอกาสใหม่กำลังเข้ามา • เลขนำโชค 78, 89, 789",
        ],
        "hashtags": ["#ลิขิตฟ้า", "#เปิดไพ่ยิปซี", "#ดูดวงความรัก", "#ดูดวงพรุ่งนี้", "#เลขมงคล"],
        "beats": [
            ("hook", "เปิดดวงก่อนนอน", "เลือกไพ่ 1 ใบที่ดึงดูดใจที่สุดก่อนนอนคืนนี้!", "ตั้งสมาธิ 3 วินาที แล้วจำเลขใบที่เลือกไว้", "ก่อนนอนคืนนี้ ลิขิตฟ้าชวนมาเปิดไพ่เช็กดวงวันพรุ่งนี้ เลือกใบที่ 1, 2 หรือ 3 ในใจได้เลยค่ะ"),
            ("focus", "ไพ่ใบที่ 1 & 2", "ใบที่ 1 ฟ้าเปิดรับข่าวดี • ใบที่ 2 เงินหมุนคล่อง", "เลขนำโชคใบที่ 1: 19, 59 | ใบที่ 2: 24, 64", "ใครเลือกใบที่ 1 พรุ่งนี้การงานเด่นผู้ใหญ่หนุน ส่วนใบที่ 2 เด่นเรื่องโชคจากคนใกล้ตัวค่ะ"),
            ("boost", "ไพ่ใบที่ 3", "ใบที่ 3 จังหวะเปลี่ยนผ่าน เปิดรับโอกาสใหม่", "เลขนำโชคใบที่ 3 คือ 78, 89 และ 789", "ส่วนใครเลือกใบที่ 3 เป็นจังหวะขยับขยายเริ่มต้นสิ่งใหม่ที่ดีกว่าเดิมค่ะ"),
            ("cta", "คอมเมนต์รับพลัง", "เลือกใบไหนกันบ้าง พิมพ์ 1, 2 หรือ 3 ไว้เลย", "ฝันดีมีโชค พรุ่งนี้เป็นวันดีของทุกท่านนะคะ", "เลือกไพ่ใบไหนกันบ้าง พิมพ์เลขไว้ใต้โพสต์เพื่อรับพลังงานดีๆ ก่อนนอนนะคะ"),
        ],
    },
]


def _resolve_slot_topic(slot_time: str | None) -> tuple[str, str]:
    now = datetime.now(ZoneInfo("Asia/Bangkok"))
    row = WEEKLY_THEMES.get(now.weekday(), WEEKLY_THEMES[0])
    st = (slot_time or "").strip()
    if st == "06:00":
        return "สีเสื้อมงคลประจำวัน", f"สีเสื้อมงคลประจำ{row['day']} (สร้างพฤติกรรมให้คนดูก่อนออกจากบ้าน) พร้อมสีกาลกิณีและเลขนำโชควันนี้"
    if st == "08:00":
        return "ดวงวันนี้ 12 ราศี", f"ดวงวันนี้ 12 ราศี ประจำ{row['day']} ธีม{row['theme']} เน้นอ่านง่าย แชร์เก็บไว้เช็กทั้ง 12 ราศี พร้อมเลขเด่นประจำวัน"
    if st in ("11:30", "15:00", "18:30", "21:00"):
        sub = row[st]
        return f"{row['theme']} • {sub}", f"คอนเทนต์ประจำ{row['day']} รอบ {st} น. ธีมหลัก '{row['theme']}' หัวข้อย่อย '{sub}' พร้อมเลขเด็ด/เลขมงคลประจำวัน"
    return f"ดวงประจำ{row['day']}", f"คอนเทนต์ดูดวงประจำ{row['day']} ธีม{row['theme']} พร้อมสีมงคลและเลขเด็ด/เลขมงคล"


def _call_gemini_json(system_prompt: str, user_prompt: str, api_key: str) -> dict[str, Any] | None:
    if not api_key:
        return None
    for model in GEMINI_MODELS:
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                json={
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {"temperature": 0.65, "maxOutputTokens": 2048, "responseMimeType": "application/json"},
                },
                timeout=35,
            )
            if not r.ok:
                logger.warning("Gemini (%s) HTTP %s", model, r.status_code)
                continue
            txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            txt = re.sub(r"^```json\s*|\s*```$", "", txt)
            return json.loads(txt)
        except Exception as exc:
            logger.warning("Gemini (%s) error: %s", model, exc)
    return None


def _episode_to_post(ep: dict[str, Any]) -> LikhitfaPost:
    beats = [
        LikhitfaBeat(b[0], b[1], clean_cut(b[2], 70), clean_cut(b[3], 95), clean_cut(b[4], 190))
        for b in ep["beats"]
    ]
    tags = list(ep.get("hashtags") or ["#ลิขิตฟ้า", "#ดูดวงวันนี้", "#เลขเด็ด", "#สีเสื้อมงคล", "#สายมู"])[:5]
    bullets = list(ep["bullets"])
    caption = (
        f"✨【{ep['title']}】\n\n"
        f"{ep['summary']}\n\n"
        f"• {bullets[0]}\n• {bullets[1]}\n• {bullets[2]}\n\n"
        "💬 ราศีหรือวันเกิดของคุณเป็นยังไงบ้าง พิมพ์รับพลังดีๆ ไว้ใต้โพสต์ได้เลยนะคะ ✨\n\n"
        + " ".join(tags)
    )
    return LikhitfaPost(
        title=ep["title"],
        category=ep["category"],
        summary=ep["summary"],
        bullets=bullets,
        caption=caption,
        hashtags=tags,
        beats=beats,
    )


def select_next_likhitfa_post(
    *,
    topic_prompt: str | None = None,
    slot_time: str | None = None,
    posted_titles: list[str] | set[str] | None = None,
    api_key: str = "",
) -> LikhitfaPost:
    key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()
    posted = {re.sub(r"\s+", "", t.lower())[:28] for t in (posted_titles or []) if t}
    today_th = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%d/%m/%Y (%A)")
    slot_cat, slot_desc = _resolve_slot_topic(slot_time)

    if key:
        sys_p = (
            "คุณคือหมอดูและผู้เชี่ยวชาญด้านโหราศาสตร์ไทย 12 ราศี สีเสื้อมงคล ทำนายฝัน ไพ่ยิปซี และเลขเด็ดเลขมงคลของเพจ 'ลิขิตฟ้า' "
            "เขียนบทโพสต์/คลิปสั้น 4 Beats (hook, focus, boost, cta) ภาษาไทยแบบเพจดูดวงจริงๆ น่าเชื่อถือ อบอุ่น เสียงบรรยายผู้หญิงลงท้าย 'ค่ะ/นะคะ' "
            "ทุกโพสต์ต้องมี: 1) คำทำนายจริงตรงประเด็น 2) สีมงคลหรือทริคเสริมดวง 3) เลขเด็ด/เลขมงคลประจำวัน 2 ตัวและ 3 ตัว (ระบุเพื่อความบันเทิง/โปรดใช้วิจารณญาณ) "
            "4) ใส่ hashtags SEO ตามกระแสดูดวงไทย **ครบ 5 อันพอดี** (เช่น #ลิขิตฟ้า #ดูดวงวันนี้ #สีเสื้อมงคล #เลขเด็ด #12ราศี) ห้ามใส่ลิงก์ URL ในแคปชัน ตอบเป็น JSON เท่านั้น: "
            '{"title":"...","category":"...","summary":"...","bullets":["1","2","3"],"hashtags":["#ลิขิตฟ้า","#ดูดวงวันนี้","#เลขเด็ด","#12ราศี","#สายมู"],"caption":"...","beats":[{"beat_id":"hook","tag":"...","headline":"...","bullet":"...","spoken_script":"..."}]}'
        )
        avoid = "\n".join(list(posted_titles or [])[:6])
        prompt = (
            f"วันนี้วันที่ {today_th}\nโจทย์: {topic_prompt.strip()}\nห้ามซ้ำหัวข้อเหล่านี้:\n{avoid}"
            if (topic_prompt and topic_prompt.strip())
            else f"วันนี้วันที่ {today_th}\nหมวดรอบนี้ ({slot_cat}): {slot_desc}\nห้ามซ้ำหัวข้อเหล่านี้:\n{avoid}"
        )
        obj = _call_gemini_json(sys_p, prompt, key)
        if obj and obj.get("title") and len(obj.get("beats") or []) >= 4:
            title = str(obj["title"]).strip()
            if re.sub(r"\s+", "", title.lower())[:28] not in posted or (topic_prompt and topic_prompt.strip()):
                raw_tags = [str(t) for t in (obj.get("hashtags") or []) if str(t).startswith("#")]
                defaults = ["#ลิขิตฟ้า", "#ดูดวงวันนี้", "#เลขเด็ด", "#สีเสื้อมงคล", "#สายมู"]
                for dtag in defaults:
                    if len(raw_tags) >= 5:
                        break
                    if dtag not in raw_tags:
                        raw_tags.append(dtag)
                tags = raw_tags[:5]
                cap = re.sub(r"https?://\S+", "", str(obj.get("caption", ""))).strip()
                if "#" not in cap:
                    cap = f"{cap}\n\n{' '.join(tags)}"
                beats = [
                    LikhitfaBeat(
                        beat_id=str(b.get("beat_id", f"b{i}")),
                        tag=clean_cut(str(b.get("tag", "ลิขิตฟ้า")), 20),
                        headline=clean_cut(str(b.get("headline", "")), 70),
                        bullet=clean_cut(str(b.get("bullet", "")), 95),
                        spoken_script=clean_cut(str(b.get("spoken_script", "")), 190),
                    )
                    for i, b in enumerate(obj["beats"][:4])
                ]
                if all(b.spoken_script for b in beats):
                    return LikhitfaPost(
                        title=title,
                        category=str(obj.get("category", slot_cat)),
                        summary=str(obj.get("summary", "")).strip(),
                        bullets=[str(x) for x in (obj.get("bullets") or [])][:3],
                        caption=cap,
                        hashtags=tags,
                        beats=beats,
                    )

    for ep in LIKHITFA_EPISODES:
        norm = re.sub(r"\s+", "", ep["title"].lower())[:28]
        if norm not in posted:
            return _episode_to_post(ep)

    return _episode_to_post(LIKHITFA_EPISODES[0])
