"""Likhitfa Celestial Night-Sky Infographic Photo Card (1080x1350) & Motion Reel (1080x1920) renderer."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import math
import os
import re
import subprocess
import time
import wave
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import edge_tts
import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from engine.content_writer import LikhitfaPost

logger = logging.getLogger(__name__)
VOICE_NAME = "th-TH-PremwadeeNeural"  # Calm warm Thai female narrator (NO male fallback)
GEMINI_TTS_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
GEMINI_TTS_VOICE = "Aoede"  # Serene, expressive, human-like Thai female voice
DEITY_FILES = {
    "ganesha.png",
    "lakshmi.png",
    "wessuwan.png",
    "naga.png",
    "brahma.png",
    "rahu.png",
    "guanyin.png",
}
_CHANT_WORDS = ("นะโม", "คาถา", "บทสวด", "สวดบูชา", "โอม", "จบที่", "สาธุ", "อวยพร", "องค์เทพ")
HERO_ASSETS = ("zodiac-wheel.png", "coins.png", "tarot-sun.png", "crystal-ball.png", "dream-snake.png", "lotus.png")
BG_FILES = ("bg_01_milkyway.jpg", "bg_02_lake_stars.jpg", "bg_03_aurora_sky.jpg", "bg_04_golden_horizon.jpg")
_CAUTION_WORDS = ("ระวัง", "อย่าประมาท", "อย่าเพิ่ง", "อย่าตัดสินใจ", "อย่าย้าย", "หลีกเลี่ยง", "ควรเลี่ยง", "กาลกิณี", "ห้าม", "ปีชง", "ชงตรง", "ติดขัด", "อุปสรรค")
_LEADING_VOWELS = frozenset("เแโใไ")

# Deterministic sky sparkle coordinates (x_frac, y_frac, size, speed, phase, is_gold)
_SPARKLES = [
    (((i * 97 + 41) % 940 + 70) / 1080.0, ((i * 173 + 67) % 1020 + 60) / 1920.0, 4 + (i % 4) * 2, 0.08 + (i % 5) * 0.03, i * 0.7, i % 3 == 0)
    for i in range(28)
]


def _assets_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "assets"


def _png_dir() -> Path:
    return _assets_dir() / "brand" / "png"


def _load_png(name: str) -> Image.Image | None:
    for p in (_png_dir() / name, _assets_dir() / "brand" / "deities" / name):
        if p.exists():
            return Image.open(p).convert("RGBA")
    return None


LIKHITFA_SLOT_PALETTES: dict[str, dict[str, object]] = {
    "06:00": {  # สีเสื้อมงคลประจำวัน — Sunrise Arch Portal + 3 Color Swatches
        "bg_file": "bg_04_golden_horizon.jpg",
        "pill_top": (29, 111, 232),
        "pill_bot": (11, 71, 161),
        "pill_glow": (56, 152, 255, 115),
        "tone": "gold",
        "head_fill": (253, 224, 71, 255),
        "glass_bg": (12, 20, 48, 175),
        "glass_border": (253, 224, 71, 150),
        "label": "สีเสื้อมงคลเช้า",
        "layout": "sunrise_arch",
    },
    "08:00": {  # ดวงวันนี้ 12 ราศี — Editorial Split (Medallion TOP-LEFT, Headline RIGHT)
        "bg_file": "bg_01_milkyway.jpg",
        "pill_top": (37, 99, 235),
        "pill_bot": (30, 58, 138),
        "pill_glow": (96, 165, 250, 115),
        "tone": "blue",
        "head_fill": (254, 240, 138, 255),
        "glass_bg": (8, 20, 51, 178),
        "glass_border": (147, 197, 253, 170),
        "label": "ดวงวันนี้ 12 ราศี",
        "layout": "horoscope_split",
    },
    "11:30": {  # จัดอันดับราศีดวงเด่น — Asymmetric Spotlight (Text LEFT, Medallion RIGHT)
        "bg_file": "bg_03_aurora_sky.jpg",
        "pill_top": (13, 148, 136),
        "pill_bot": (15, 118, 110),
        "pill_glow": (45, 212, 191, 120),
        "tone": "emerald",
        "head_fill": (110, 231, 183, 255),
        "glass_bg": (6, 36, 36, 176),
        "glass_border": (94, 234, 212, 165),
        "label": "จัดอันดับดวงเด่น",
        "layout": "asymmetric_right",
    },
    "15:00": {  # เลขนำโชค & ศาสตร์ความเชื่อ — Double-Ring Orb + Lucky Ticket Card
        "bg_file": "bg_02_lake_stars.jpg",
        "pill_top": (225, 29, 72),
        "pill_bot": (159, 18, 57),
        "pill_glow": (251, 113, 133, 120),
        "tone": "coral",
        "head_fill": (253, 230, 138, 255),
        "glass_bg": (45, 10, 24, 176),
        "glass_border": (253, 164, 175, 165),
        "label": "เลขนำโชคบ่าย",
        "layout": "lucky_ticket",
    },
    "18:30": {  # กิจกรรมทำนายดวง / เลือกไพ่ — 3-Card Fanned Tarot Spread
        "bg_file": "bg_01_milkyway.jpg",
        "pill_top": (124, 58, 237),
        "pill_bot": (76, 29, 149),
        "pill_glow": (167, 139, 250, 125),
        "tone": "amethyst",
        "head_fill": (233, 213, 255, 255),
        "glass_bg": (27, 16, 53, 180),
        "glass_border": (196, 181, 253, 170),
        "label": "เลือกไพ่ค่ำนี้",
        "layout": "tarot_deck",
    },
    "21:00": {  # บทสวด & อวยพรก่อนนอน — Sacred Halo Rings Centerpiece
        "bg_file": "bg_04_golden_horizon.jpg",
        "pill_top": (217, 119, 6),
        "pill_bot": (146, 64, 14),
        "pill_glow": (251, 191, 36, 125),
        "tone": "gold",
        "head_fill": (254, 243, 199, 255),
        "glass_bg": (34, 20, 8, 176),
        "glass_border": (252, 211, 77, 170),
        "label": "บทสวดอวยพร",
        "layout": "sacred_halo",
    },
}


def resolve_likhitfa_palette(slot_time: str | None = None, now_bkk: datetime | None = None) -> dict[str, object]:
    st = (slot_time or os.environ.get("LIKHITFA_SLOT_TIME", "")).strip()
    if st in LIKHITFA_SLOT_PALETTES:
        return LIKHITFA_SLOT_PALETTES[st]
    now = now_bkk or datetime.now(ZoneInfo("Asia/Bangkok"))
    mins = now.hour * 60 + now.minute
    if mins < 7 * 60:
        return LIKHITFA_SLOT_PALETTES["06:00"]
    if mins < 10 * 60:
        return LIKHITFA_SLOT_PALETTES["08:00"]
    if mins < 13 * 60 + 30:
        return LIKHITFA_SLOT_PALETTES["11:30"]
    if mins < 17 * 60:
        return LIKHITFA_SLOT_PALETTES["15:00"]
    if mins < 20 * 60:
        return LIKHITFA_SLOT_PALETTES["18:30"]
    return LIKHITFA_SLOT_PALETTES["21:00"]


def _load_celestial_bg(idx: int, w: int, h: int, preferred_bg: str | None = None) -> Image.Image:
    bg_dir = _assets_dir() / "backgrounds"
    if preferred_bg and (bg_dir / preferred_bg).exists() and idx == 0:
        chosen = bg_dir / preferred_bg
    else:
        chosen = bg_dir / BG_FILES[idx % len(BG_FILES)]
    if chosen.exists():
        im = ImageOps.fit(Image.open(chosen).convert("RGB"), (w, h), Image.Resampling.LANCZOS).convert("RGBA")
    else:
        fallback = _load_png("background-vertical.png")
        im = ImageOps.fit(fallback.convert("RGB"), (w, h), Image.Resampling.LANCZOS).convert("RGBA") if fallback else Image.new("RGBA", (w, h), (12, 20, 44, 255))

    # Subtle bottom dark gradient scrim for crisp burned-in white subtitle contrast
    scrim = np.zeros((h, w, 4), dtype=np.uint8)
    start_y = int(h * 0.64)
    ys = np.linspace(0.0, 1.0, h - start_y)[:, None]
    scrim[start_y:, :, 0] = 4
    scrim[start_y:, :, 1] = 8
    scrim[start_y:, :, 2] = 18
    scrim[start_y:, :, 3] = (145.0 * (ys ** 1.4)).astype(np.uint8)
    return Image.alpha_composite(im, Image.fromarray(scrim, "RGBA"))


def _clean_text(text: str) -> str:
    t = (text or "").replace("【", "[").replace("】", "]").replace("「", '"').replace("」", '"')
    return re.sub(r"\s+", " ", t).strip()


def _pick_hero_for_text(text: str, idx: int) -> str:
    t = text or ""
    # Only map a deity portrait file when the post actually names THAT deity (never show the wrong deity's face!)
    if any(k in t for k in ("พิฆเนศ", "คเณศ")):
        return "ganesha.png"
    if any(k in t for k in ("เวสสุวรรณ", "ปู่เวส")):
        return "wessuwan.png"
    if any(k in t for k in ("ลักษมี", "พระแม่ลักษมี")):
        return "lakshmi.png"
    if any(k in t for k in ("ราหู", "พระราหู", "แก้ชง")):
        return "rahu.png" if (_assets_dir() / "brand" / "deities" / "rahu.png").exists() else "lotus.png"
    if any(k in t for k in ("กวนอิม", "กวนซืออิม", "โพธิสัตว์กวนอิม")):
        return "guanyin.png" if (_assets_dir() / "brand" / "deities" / "guanyin.png").exists() else "lotus.png"
    if any(k in t for k in ("พญานาค", "นาคราช", "ศรีสุทโธ", "ฝันเห็นงู", "งูใหญ่")):
        return "naga.png" if (_assets_dir() / "brand" / "deities" / "naga.png").exists() else "dream-snake.png"
    if any(k in t for k in ("พระพรหม", "พรหม")):
        return "brahma.png" if (_assets_dir() / "brand" / "deities" / "brahma.png").exists() else "lotus.png"
    # Other revered deities/saints without dedicated portrait files yet use respectful sacred lotus emblem over starry sky
    if any(k in t for k in ("พระศิวะ", "พระนารายณ์", "อุมาเทวี", "สุรัสวดี", "พระแม่กาลี", "พญาครุฑ", "สังกัจจายน์", "พระสีวลี", "หลวงปู่ทวด", "ปิยมหาราช", "ไภษัชยคุรุ", "บทสวด", "อวยพร", "ขอพร", "สาธุ")):
        return "lotus.png"
    if any(k in t for k in ("เงิน", "ทรัพย์", "โชค", "เหรียญ", "เลข", "จับปลา")):
        return "coins.png"
    if any(k in t for k in ("ไพ่", "ทาโรต์", "ยิปซี", "เลือกไพ่")):
        return "tarot-sun.png"
    if any(k in t for k in ("ความรัก", "เนื้อคู่", "เสน่ห์", "เมตตา")):
        return "lotus.png"
    if any(k in t for k in ("ฝัน", "งู")):
        return "dream-snake.png"
    if any(k in t for k in ("ฮวงจุ้ย", "โต๊ะ", "บัว", "พระ", "สงบ")):
        return "lotus.png"
    if any(k in t for k in ("ลูกแก้ว", "ฤกษ์", "พลัง")):
        return "crystal-ball.png"
    return HERO_ASSETS[idx % len(HERO_ASSETS)]


def _load_deity_full_bg(deity_file: str, w: int, h: int) -> Image.Image | None:
    """Load sacred deity portrait as FULL-BLEED celestial background with subtle dark scrim for crisp Thai text."""
    p = _assets_dir() / "brand" / "deities" / deity_file
    if not p.exists():
        return None
    im = ImageOps.fit(Image.open(p).convert("RGB"), (w, h), Image.Resampling.LANCZOS, centering=(0.5, 0.35)).convert("RGBA")
    # Soft top + bottom dark gradient scrim so sacred deity shines brightly in center while captions remain razor-sharp
    scrim = np.zeros((h, w, 4), dtype=np.uint8)
    ys = np.linspace(0.0, 1.0, h)
    a = np.zeros(h, dtype=np.float32)
    top_n = int(h * 0.25)
    if top_n > 0:
        a[:top_n] = 165.0 * (1.0 - ys[:top_n] / 0.25) ** 1.3
    bot_s = int(h * 0.48)
    if bot_s < h:
        a[bot_s:] = np.maximum(a[bot_s:], 210.0 * ((ys[bot_s:] - 0.48) / 0.52) ** 1.25)
    scrim[:, :, 0] = 6
    scrim[:, :, 1] = 8
    scrim[:, :, 2] = 18
    scrim[:, :, 3] = a[:, None].astype(np.uint8)
    return Image.alpha_composite(im, Image.fromarray(scrim, "RGBA"))


def _wrap_text(text: str, font: ImageFont.FreeTypeFont, max_w: int, max_lines: int = 3) -> list[str]:
    raw = _clean_text(text)
    if not raw:
        return []
    lines: list[str] = []
    cur = ""
    i = 0
    while i < len(raw):
        ch = raw[i]
        if font.getlength(cur + ch) <= max_w:
            cur += ch
            i += 1
            continue
        sp = cur.rfind(" ")
        if sp > len(cur) // 2:
            lines.append(cur[:sp].strip())
            cur = cur[sp + 1 :] + ch
        else:
            # Keep Thai leading vowels (เ แ โ ใ ไ) attached to the following consonant cluster
            back = 0
            while back < min(2, len(cur) - 1) and cur[-1 - back] in _LEADING_VOWELS:
                back += 1
            if back:
                split_at = len(cur) - back
                lines.append(cur[:split_at].strip())
                cur = cur[split_at:] + ch
            else:
                lines.append(cur.strip())
                cur = ch
        i += 1
        if len(lines) >= max_lines - 1:
            rem = (cur + raw[i:]).strip()
            while rem and font.getlength(rem + "…") > max_w and len(rem) > 6:
                rem = rem[:-1]
            lines.append((rem + "…") if font.getlength(cur + raw[i:]) > max_w else rem)
            return lines[:max_lines]
    if cur.strip():
        lines.append(cur.strip())
    return lines[:max_lines]


def _draw_outlined_text(
    d: ImageDraw.ImageDraw,
    pos: tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
    stroke_fill: tuple[int, int, int, int] = (6, 10, 20, 255),
    stroke_width: int = 8,
) -> None:
    d.text(pos, _clean_text(text), font=font, fill=fill, stroke_width=stroke_width, stroke_fill=stroke_fill)


def _draw_blue_pill(
    canvas: Image.Image,
    cx: int,
    cy: int,
    text: str,
    font_path: Path,
    font_size: int = 36,
    max_width: int = 920,
    pad_x: int = 44,
    pad_y: int = 16,
    border_w: int = 3,
    pill_top: tuple[int, int, int] = (34, 122, 238),
    pill_bot: tuple[int, int, int] = (12, 58, 162),
    glow_color: tuple[int, int, int, int] = (56, 152, 255, 115),
) -> tuple[int, int, int, int]:
    """Draw the signature glowing white-bordered rounded pill centered at (cx, cy)."""
    clean = _clean_text(text)
    if not clean:
        return (cx, cy, cx, cy)
    sz = font_size
    font = ImageFont.truetype(str(font_path.resolve()), sz)
    while sz > 20 and font.getlength(clean) + pad_x * 2 > max_width:
        sz -= 2
        font = ImageFont.truetype(str(font_path.resolve()), sz)

    tw = int(math.ceil(font.getlength(clean)))
    bbox = font.getbbox(clean)
    th = max(sz, bbox[3] - bbox[1])
    pw = min(max_width, tw + pad_x * 2)
    ph = th + pad_y * 2
    radius = ph // 2

    # Soft outer glow
    pad = 18
    glow = Image.new("RGBA", (pw + pad * 2, ph + pad * 2), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.rounded_rectangle([pad, pad, pad + pw, pad + ph], radius=radius, fill=glow_color)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=10))

    # Gradient pill body
    pill = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    arr = np.zeros((ph, pw, 4), dtype=np.uint8)
    t_vals = np.linspace(0.0, 1.0, ph)[:, None]
    arr[:, :, 0] = (pill_top[0] + (pill_bot[0] - pill_top[0]) * t_vals).astype(np.uint8)
    arr[:, :, 1] = (pill_top[1] + (pill_bot[1] - pill_top[1]) * t_vals).astype(np.uint8)
    arr[:, :, 2] = (pill_top[2] + (pill_bot[2] - pill_top[2]) * t_vals).astype(np.uint8)
    arr[:, :, 3] = 248
    mask = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, pw - 1, ph - 1], radius=radius, fill=255)
    pill = Image.composite(Image.fromarray(arr, "RGBA"), pill, mask)
    pd = ImageDraw.Draw(pill)
    pd.rounded_rectangle([1, 1, pw - 2, ph - 2], radius=radius, outline=(255, 255, 255, 245), width=border_w)

    x0 = cx - pw // 2
    y0 = cy - ph // 2
    canvas.alpha_composite(glow, (x0 - pad, y0 - pad))
    canvas.alpha_composite(pill, (x0, y0))

    cd = ImageDraw.Draw(canvas)
    tx = cx - tw // 2
    ty = y0 + (ph - (bbox[3] - bbox[1])) // 2 - bbox[1]
    cd.text((tx, ty), clean, font=font, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(8, 24, 72, 160))
    return (x0, y0, x0 + pw, y0 + ph)


def _draw_medallion(
    canvas: Image.Image,
    cx: int,
    cy: int,
    radius: int,
    hero: Image.Image | None,
    tone: str = "gold",
) -> None:
    """Draw a celestial glowing circular medallion with metallic rim and masked hero emblem."""
    palettes = {
        "gold": ((255, 240, 150), (229, 175, 58), (154, 102, 20), (253, 224, 71, 95)),
        "blue": ((186, 230, 253), (59, 130, 246), (29, 78, 216), (96, 165, 250, 95)),
        "coral": ((254, 205, 211), (244, 63, 94), (159, 18, 57), (251, 113, 133, 100)),
        "emerald": ((167, 243, 208), (16, 185, 129), (4, 120, 87), (52, 211, 153, 100)),
        "amethyst": ((233, 213, 255), (139, 92, 246), (91, 33, 182), (167, 139, 250, 105)),
    }
    c_top, c_mid, c_bot, aura_col = palettes.get(tone, palettes["gold"])

    # Soft radial aura
    aura_pad = 90
    sz = (radius + aura_pad) * 2
    aura = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    ad = ImageDraw.Draw(aura)
    ad.ellipse([aura_pad - 24, aura_pad - 24, sz - aura_pad + 24, sz - aura_pad + 24], fill=aura_col)
    aura = aura.filter(ImageFilter.GaussianBlur(radius=38))
    canvas.alpha_composite(aura, (cx - sz // 2, cy - sz // 2))

    # Build medallion disk with metallic rim
    d_sz = radius * 2
    med = Image.new("RGBA", (d_sz, d_sz), (0, 0, 0, 0))
    arr = np.zeros((d_sz, d_sz, 4), dtype=np.uint8)
    t_vals = np.linspace(0.0, 1.0, d_sz)[:, None]
    for ch in range(3):
        arr[:, :, ch] = np.where(
            t_vals < 0.5,
            c_top[ch] + (c_mid[ch] - c_top[ch]) * (t_vals * 2.0),
            c_mid[ch] + (c_bot[ch] - c_mid[ch]) * ((t_vals - 0.5) * 2.0),
        ).astype(np.uint8)
    arr[:, :, 3] = 255
    outer_mask = Image.new("L", (d_sz, d_sz), 0)
    ImageDraw.Draw(outer_mask).ellipse([0, 0, d_sz - 1, d_sz - 1], fill=255)
    med = Image.composite(Image.fromarray(arr, "RGBA"), med, outer_mask)

    rim = max(12, int(radius * 0.075))
    inner_r = radius - rim
    inner_d = inner_r * 2

    # Inner deep midnight-navy gradient face
    inner_face = Image.new("RGBA", (d_sz, d_sz), (0, 0, 0, 0))
    yy, xx = np.ogrid[:d_sz, :d_sz]
    dist = np.sqrt((xx - radius) ** 2 + (yy - radius) ** 2) / max(1.0, float(inner_r))
    navy = np.zeros((d_sz, d_sz, 4), dtype=np.uint8)
    fac = np.clip(dist, 0.0, 1.0)
    navy[:, :, 0] = (18 - 13 * fac).astype(np.uint8)
    navy[:, :, 1] = (44 - 30 * fac).astype(np.uint8)
    navy[:, :, 2] = (102 - 66 * fac).astype(np.uint8)
    navy[:, :, 3] = 255
    inner_mask = Image.new("L", (d_sz, d_sz), 0)
    ImageDraw.Draw(inner_mask).ellipse([rim, rim, d_sz - rim - 1, d_sz - rim - 1], fill=255)
    med = Image.alpha_composite(med, Image.composite(Image.fromarray(navy, "RGBA"), inner_face, inner_mask))

    if hero is not None:
        h_rgba = hero.convert("RGBA")
        # Check if hero has mostly opaque square corners (like deity portraits) -> circularly mask to inner disk
        corners = [h_rgba.getpixel((0, 0))[3], h_rgba.getpixel((h_rgba.width - 1, 0))[3]]
        is_opaque_portrait = all(a > 230 for a in corners)
        if is_opaque_portrait:
            side = min(h_rgba.width, h_rgba.height)
            cropped = ImageOps.fit(h_rgba, (inner_d, inner_d), Image.Resampling.LANCZOS, centering=(0.5, 0.38))
            med_hero = Image.new("RGBA", (d_sz, d_sz), (0, 0, 0, 0))
            med_hero.paste(cropped, (rim, rim))
            med = Image.alpha_composite(med, Image.composite(med_hero, inner_face, inner_mask))
        else:
            fit_sz = int(inner_d * 0.82)
            scaled = h_rgba.copy()
            scaled.thumbnail((fit_sz, fit_sz), Image.Resampling.LANCZOS)
            med.alpha_composite(scaled, (radius - scaled.width // 2, radius - scaled.height // 2))

    # Crisp specular metallic inner rim border
    md = ImageDraw.Draw(med)
    md.ellipse([rim, rim, d_sz - rim - 1, d_sz - rim - 1], outline=(255, 248, 220, 210), width=3)
    md.ellipse([1, 1, d_sz - 2, d_sz - 2], outline=(255, 255, 255, 190), width=2)
    canvas.alpha_composite(med, (cx - radius, cy - radius))


def _medallion_tone(text: str, idx: int) -> str:
    if any(k in (text or "") for k in _CAUTION_WORDS):
        return "coral"
    return "blue" if idx % 3 == 1 else "gold"


def _medallion_sub_label(headline: str, tag: str, category: str) -> str:
    txt = f"{headline} {tag} {category}"
    for key, label in (
        ("พระพิฆเนศ", "พระพิฆเนศ"),
        ("พระแม่ลักษมี", "พระแม่ลักษมี"),
        ("ท้าวเวสสุวรรณ", "ท้าวเวสสุวรรณ"),
        ("พญานาค", "พญานาคราช"),
        ("สีเสื้อ", "สีเสื้อมงคล"),
        ("เลข", "เลขนำโชคมงคล"),
        ("ฝัน", "ทำนายฝันแม่นๆ"),
        ("ราศี", "ดวงชะตา 12 ราศี"),
        ("ไพ่", "เปิดไพ่ลิขิตฟ้า"),
    ):
        if key in txt:
            return label
    return _clean_text(tag) or "คำทำนายลิขิตฟ้า"


def render_likhitfa_photo_card(*, post: LikhitfaPost, fonts_dir: Path, output_path: Path, slot_time: str | None = None) -> Path:
    w, h = 1080, 1350
    pal = resolve_likhitfa_palette(slot_time)
    layout = str(pal.get("layout", "horoscope_split"))
    p_top = pal["pill_top"]  # type: ignore[assignment]
    p_bot = pal["pill_bot"]  # type: ignore[assignment]
    p_glow = pal["pill_glow"]  # type: ignore[assignment]
    hero_file = _pick_hero_for_text(post.title + post.category, 0)
    is_deity_bg = hero_file in DEITY_FILES
    deity_full = _load_deity_full_bg(hero_file, w, h) if is_deity_bg else None
    canvas = deity_full if deity_full is not None else _load_celestial_bg(0, w, h, preferred_bg=str(pal["bg_file"]))
    font_bold = fonts_dir / "Kanit-Bold.ttf"
    f_bold = ImageFont.truetype(str(font_bold.resolve()), 44)
    f_bul = ImageFont.truetype(str((fonts_dir / "Kanit-Medium.ttf").resolve()), 27)
    f_meta = ImageFont.truetype(str((fonts_dir / "Kanit-Medium.ttf").resolve()), 24)
    today = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%d/%m/%Y")
    hero = _load_png(hero_file)
    tone = "coral" if any(k in (post.title + post.summary) for k in _CAUTION_WORDS) else str(pal["tone"])
    head_col = (251, 113, 133, 255) if tone == "coral" else pal["head_fill"]  # type: ignore[assignment]
    sub_lbl = _medallion_sub_label(post.title, post.category, post.summary)

    if is_deity_bg and deity_full is not None:
        # FULL-BLEED DEITY PHOTO CARD: Sacred deity shines across top/center — zero medallion blocking the face!
        _draw_blue_pill(canvas, w // 2, 84, post.category, font_bold, font_size=34, max_width=860, pad_x=42, pad_y=12, pill_top=p_top, pill_bot=p_bot, glow_color=p_glow)  # type: ignore[arg-type]
        d = ImageDraw.Draw(canvas)
        top_date = f"ลิขิตฟ้า • {pal['label']} • {today}"
        _draw_outlined_text(d, ((w - f_meta.getlength(top_date)) / 2, 134), top_date, f_meta, fill=pal["head_fill"], stroke_width=5)  # type: ignore[arg-type]
        y = 665
        for line in _wrap_text(post.title, f_bold, w - 120, max_lines=2):
            _draw_outlined_text(d, ((w - f_bold.getlength(line)) / 2, y), line, f_bold, fill=head_col, stroke_width=8)  # type: ignore[arg-type]
            y += 58
        ctop, cbot = max(y + 18, 800), 1245
        glass = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(glass).rounded_rectangle([54, ctop, w - 54, cbot], radius=28, fill=(8, 12, 26, 178), outline=pal["glass_border"], width=2)  # type: ignore[arg-type]
        canvas = Image.alpha_composite(canvas, glass)
        d = ImageDraw.Draw(canvas)
        by = ctop + 32
        for sl in _wrap_text(post.summary, f_bul, w - 168, max_lines=2):
            d.text((86, by), sl, font=f_bul, fill=(254, 243, 199, 255))
            by += 38
        by += 14
        for b in post.bullets[:3]:
            for bl in _wrap_text(f"• {b}", f_bul, w - 168, max_lines=2):
                if by + 36 < cbot - 16:
                    d.text((86, by), bl, font=f_bul, fill=(255, 255, 255, 255))
                    by += 38
            by += 10

    elif layout == "horoscope_split":
        # 08:00 Editorial Split: Medallion TOP-LEFT, Headline RIGHT, Wide Glass Card Deck BELOW!
        _draw_blue_pill(canvas, 700, 92, post.category, font_bold, font_size=32, max_width=580, pad_x=38, pad_y=12, pill_top=p_top, pill_bot=p_bot, glow_color=p_glow)  # type: ignore[arg-type]
        _draw_medallion(canvas, 225, 290, 145, hero, tone=tone)
        _draw_blue_pill(canvas, 225, 445, sub_lbl, font_bold, font_size=24, max_width=320, pad_x=24, pad_y=8, border_w=2, pill_top=p_top, pill_bot=p_bot, glow_color=p_glow)  # type: ignore[arg-type]
        d = ImageDraw.Draw(canvas)
        top_date = f"ลิขิตฟ้า • {pal['label']} • {today}"
        _draw_outlined_text(d, (415, 148), top_date, f_meta, fill=pal["head_fill"], stroke_width=5)  # type: ignore[arg-type]
        y = 200
        for line in _wrap_text(post.title, f_bold, 600, max_lines=3):
            _draw_outlined_text(d, (415, y), line, f_bold, fill=head_col, stroke_width=8)  # type: ignore[arg-type]
            y += 58
        ctop, cbot = 520, 1230
        glass = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glass)
        gd.rounded_rectangle([54, ctop, w - 54, cbot], radius=30, fill=pal["glass_bg"], outline=pal["glass_border"], width=2)  # type: ignore[arg-type]
        canvas = Image.alpha_composite(canvas, glass)
        d = ImageDraw.Draw(canvas)
        by = ctop + 38
        for sl in _wrap_text(post.summary, f_bul, w - 168, max_lines=2):
            d.text((88, by), sl, font=f_bul, fill=(224, 234, 255, 255))
            by += 40
        by += 22
        for idx_b, b in enumerate(post.bullets[:3]):
            # Individual row cards inside the glass deck for editorial clarity
            rb_top = by
            row_lines = _wrap_text(b, f_bul, w - 210, max_lines=2)
            rb_h = max(88, len(row_lines) * 38 + 30)
            if rb_top + rb_h < cbot - 18:
                row_ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                ImageDraw.Draw(row_ov).rounded_rectangle([84, rb_top, w - 84, rb_top + rb_h], radius=18, fill=(255, 255, 255, 22), outline=pal["glass_border"], width=1)  # type: ignore[arg-type]
                canvas = Image.alpha_composite(canvas, row_ov)
                d = ImageDraw.Draw(canvas)
                d.ellipse([104, rb_top + (rb_h - 36) // 2, 140, rb_top + (rb_h + 36) // 2], fill=p_top)  # type: ignore[arg-type]
                d.text((115, rb_top + (rb_h - 26) // 2 - 2), str(idx_b + 1), font=f_meta, fill=(255, 255, 255, 255))
                ly = rb_top + 15
                for bl in row_lines:
                    d.text((158, ly), bl, font=f_bul, fill=(255, 255, 255, 255))
                    ly += 38
                by += rb_h + 20

    elif layout == "tarot_deck":
        # 18:30 3-Card Fanned Tarot Spread (ใบที่ 1 | ใบที่ 2 | ใบที่ 3) across center!
        _draw_blue_pill(canvas, w // 2, 82, post.category, font_bold, font_size=34, max_width=860, pad_x=42, pad_y=12, pill_top=p_top, pill_bot=p_bot, glow_color=p_glow)  # type: ignore[arg-type]
        d = ImageDraw.Draw(canvas)
        top_date = f"ลิขิตฟ้า • {pal['label']} • {today}"
        _draw_outlined_text(d, ((w - f_meta.getlength(top_date)) / 2, 132), top_date, f_meta, fill=pal["head_fill"], stroke_width=5)  # type: ignore[arg-type]
        # 3 tilted vertical Tarot cards side-by-side!
        card_specs = [
            (215, 440, -7.0, "ใบที่ 1"),
            (w // 2, 405, 0.0, "ใบที่ 2"),
            (w - 215, 440, 7.0, "ใบที่ 3"),
        ]
        f_card = ImageFont.truetype(str(font_bold.resolve()), 30)
        for idx_c, (ccx, ccy, ang, label) in enumerate(card_specs):
            cw, ch = 250, 390
            card = Image.new("RGBA", (cw + 40, ch + 40), (0, 0, 0, 0))
            cd = ImageDraw.Draw(card)
            cd.rounded_rectangle([24, 24, cw + 24, ch + 24], radius=24, fill=(6, 4, 18, 120))
            cd.rounded_rectangle([20, 20, cw + 20, ch + 20], radius=24, fill=pal["glass_bg"], outline=pal["glass_border"], width=4)  # type: ignore[arg-type]
            cd.rounded_rectangle([34, 34, cw + 6, ch + 6], radius=16, outline=(253, 224, 71, 180), width=2)
            # Vector 4-point mystic star center of tarot card (never tofu!)
            scx, scy = 20 + cw // 2, 20 + ch // 2 - 22
            cd.ellipse([scx - 46, scy - 46, scx + 46, scy + 46], outline=(253, 224, 71, 210), width=3)
            star_pts = [
                (scx, scy - 30), (scx + 8, scy - 8), (scx + 30, scy), (scx + 8, scy + 8),
                (scx, scy + 30), (scx - 8, scy + 8), (scx - 30, scy), (scx - 8, scy - 8),
            ]
            cd.polygon(star_pts, fill=(253, 224, 71, 235))
            if hero is not None and idx_c == 1:
                h_sm = hero.copy()
                h_sm.thumbnail((118, 118), Image.Resampling.LANCZOS)
                card.alpha_composite(h_sm, (20 + (cw - h_sm.width) // 2, 20 + (ch - h_sm.height) // 2 - 22))
            cd.text((20 + (cw - f_card.getlength(label)) / 2, ch - 52), label, font=f_card, fill=(255, 255, 255, 255))
            rot = card.rotate(ang, resample=Image.Resampling.BICUBIC, expand=True)
            canvas.alpha_composite(rot, (ccx - rot.width // 2, ccy - rot.height // 2))
        d = ImageDraw.Draw(canvas)
        y = 665
        for line in _wrap_text(post.title, f_bold, w - 120, max_lines=2):
            _draw_outlined_text(d, ((w - f_bold.getlength(line)) / 2, y), line, f_bold, fill=head_col, stroke_width=8)  # type: ignore[arg-type]
            y += 58
        ctop, cbot = max(y + 18, 800), 1235
        glass = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(glass).rounded_rectangle([56, ctop, w - 56, cbot], radius=30, fill=pal["glass_bg"], outline=pal["glass_border"], width=2)  # type: ignore[arg-type]
        canvas = Image.alpha_composite(canvas, glass)
        d = ImageDraw.Draw(canvas)
        by = ctop + 32
        for sl in _wrap_text(post.summary, f_bul, w - 170, max_lines=2):
            d.text((88, by), sl, font=f_bul, fill=(233, 213, 255, 255))
            by += 38
        by += 14
        for b in post.bullets[:3]:
            for bl in _wrap_text(f"• {b}", f_bul, w - 170, max_lines=2):
                if by + 36 < cbot - 18:
                    d.text((88, by), bl, font=f_bul, fill=(255, 255, 255, 255))
                    by += 38
            by += 10

    else:
        # Classic centered medallion layout
        _draw_blue_pill(canvas, w // 2, 86, post.category, font_bold, font_size=34, max_width=880, pad_x=42, pad_y=14, pill_top=p_top, pill_bot=p_bot, glow_color=p_glow)  # type: ignore[arg-type]
        d = ImageDraw.Draw(canvas)
        top_date = f"ลิขิตฟ้า • {pal['label']} • {today}"
        _draw_outlined_text(d, ((w - f_meta.getlength(top_date)) / 2, 136), top_date, f_meta, fill=pal["head_fill"], stroke_width=5)  # type: ignore[arg-type]
        _draw_medallion(canvas, w // 2, 365, 148, hero, tone=tone)
        _draw_blue_pill(canvas, w // 2, 515, sub_lbl, font_bold, font_size=28, max_width=520, pad_x=34, pad_y=10, border_w=2, pill_top=p_top, pill_bot=p_bot, glow_color=p_glow)  # type: ignore[arg-type]
        d = ImageDraw.Draw(canvas)
        y = 575
        for line in _wrap_text(post.title, f_bold, w - 120, max_lines=2):
            _draw_outlined_text(d, ((w - f_bold.getlength(line)) / 2, y), line, f_bold, fill=head_col, stroke_width=8)  # type: ignore[arg-type]
            y += 58
        ctop, cbot = max(y + 18, 725), 1235
        glass = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(glass).rounded_rectangle([56, ctop, w - 56, cbot], radius=30, fill=pal["glass_bg"], outline=pal["glass_border"], width=2)  # type: ignore[arg-type]
        canvas = Image.alpha_composite(canvas, glass)
        d = ImageDraw.Draw(canvas)
        by = ctop + 32
        for sl in _wrap_text(post.summary, f_bul, w - 170, max_lines=2):
            d.text((88, by), sl, font=f_bul, fill=(224, 234, 255, 255))
            by += 38
        by += 14
        for b in post.bullets[:3]:
            for bl in _wrap_text(f"• {b}", f_bul, w - 170, max_lines=2):
                if by + 36 < cbot - 18:
                    d.text((88, by), bl, font=f_bul, fill=(255, 255, 255, 255))
                    by += 38
            by += 10

    footer = "ลิขิตฟ้า • ดูดวง เสริมมงคล • เพื่อความบันเทิง"
    _draw_outlined_text(d, ((w - f_meta.getlength(footer)) / 2, h - 70), footer, f_meta, fill=(226, 232, 240, 255), stroke_width=5)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(output_path, "PNG", optimize=True)
    return output_path


_GEMINI_TTS_CIRCUIT_OPEN = False


def reset_gemini_tts_circuit() -> None:
    """Reset per-run Gemini TTS HTTP 429 circuit breaker (used by tests)."""
    global _GEMINI_TTS_CIRCUIT_OPEN
    _GEMINI_TTS_CIRCUIT_OPEN = False


def _synthesize_gemini_tts_female(text: str, out_raw: Path, api_key: str, is_chanting: bool = False) -> bool:
    """Natural human-like Thai female voice via Gemini 3.8 Flash TTS (Aoede) — serene slow chanting when is_chanting=True."""
    global _GEMINI_TTS_CIRCUIT_OPEN
    if _GEMINI_TTS_CIRCUIT_OPEN:
        return False
    model = os.environ.get("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts").strip()
    voice = os.environ.get("GEMINI_TTS_VOICE", GEMINI_TTS_VOICE).strip() or GEMINI_TTS_VOICE
    if is_chanting:
        style = (
            "A serene, reverent, gentle Thai female voice chanting a sacred Thai/Pali mantra calmly and slowly; "
            "warm meditative pacing, clear distinct syllable articulation, peaceful pauses between lines, "
            "like a comforting temple blessing chant at night."
        )
    else:
        style = (
            "A warm, calm, friendly young adult Thai female astrologer and storyteller (ลิขิตฟ้า); "
            "natural human-like intonation, soothing trustworthy tone, clear Thai pronunciation."
        )
    body = {
        "model": model,
        "input": [
            {
                "type": "user_input",
                "content": [
                    {
                        "type": "text",
                        "text": _clean_text(text),
                        "annotations": [{"type": "speech_metadata", "style": style}],
                    }
                ],
            }
        ],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice}]},
    }
    for attempt in range(3):
        try:
            resp = requests.post(
                GEMINI_TTS_ENDPOINT,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json=body,
                timeout=(15, 110),
            )
            if resp.ok:
                payload = resp.json()
                encoded = (payload.get("output_audio") or {}).get("data")
                if not encoded:
                    for step in reversed(payload.get("steps") or []):
                        if step.get("type") != "model_output":
                            continue
                        for part in step.get("content") or []:
                            if part.get("type") == "audio" and part.get("data"):
                                encoded = part["data"]
                                break
                        if encoded:
                            break
                if encoded:
                    out_raw.write_bytes(base64.b64decode(encoded))
                    return out_raw.exists() and out_raw.stat().st_size > 200
            if resp.status_code == 429:
                _GEMINI_TTS_CIRCUIT_OPEN = True
                logger.warning("Gemini TTS HTTP 429 — circuit breaker OPEN; switching remaining beats directly to female Edge-TTS.")
                return False
            logger.warning("Gemini TTS HTTP %s (attempt %d/3)", resp.status_code, attempt + 1)
            if resp.status_code in (400, 401, 403, 404):
                return False
        except Exception as exc:
            logger.warning("Gemini TTS error (attempt %d/3): %s", attempt + 1, exc)
        time.sleep(2 * (attempt + 1))
    return False


def synthesize_thai_voice(text: str, out_wav: Path, is_chanting: bool = False) -> float:
    """Gemini 3.8 Flash TTS (Aoede) first; strictly female th-TH-PremwadeeNeural fallback (slow -14% for chanting)."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        raw_audio = out_wav.with_suffix(".gemini_audio")
        if _synthesize_gemini_tts_female(text, raw_audio, api_key, is_chanting=is_chanting):
            try:
                subprocess.run(["ffmpeg", "-y", "-i", str(raw_audio), "-ar", "44100", "-ac", "2", str(out_wav)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                raw_audio.unlink(missing_ok=True)
                with wave.open(str(out_wav), "rb") as wf:
                    return wf.getnframes() / float(wf.getframerate() or 44100)
            except Exception as exc:
                logger.warning("Gemini TTS ffmpeg convert failed (%s); falling back to female Edge-TTS.", exc)
                raw_audio.unlink(missing_ok=True)

    mp3_path = out_wav.with_suffix(".mp3")
    rate_arg = "-14%" if is_chanting else "+0%"
    last_exc: Exception | None = None
    for attempt in range(1, 5):
        try:
            async def _run() -> None:
                await edge_tts.Communicate(_clean_text(text), VOICE_NAME, rate=rate_arg).save(str(mp3_path))

            asyncio.run(asyncio.wait_for(_run(), timeout=30 if is_chanting else 15))
            if mp3_path.exists() and mp3_path.stat().st_size > 0:
                last_exc = None
                break
        except Exception as exc:
            last_exc = exc
            time.sleep(1.5 * attempt)
    if last_exc is not None and not (mp3_path.exists() and mp3_path.stat().st_size > 0):
        raise last_exc
    subprocess.run(["ffmpeg", "-y", "-i", str(mp3_path), "-ar", "44100", "-ac", "2", str(out_wav)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    mp3_path.unlink(missing_ok=True)
    with wave.open(str(out_wav), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate() or 44100)


def _synth_temple_drone(out_wav: Path, duration_s: float, sr: int = 44100) -> Path:
    """Subtle sacred singing-bowl / warm harmonic drone mixed quietly under prayer chants."""
    n = max(sr, int(round(duration_s * sr)))
    t = np.arange(n, dtype=np.float32) / float(sr)
    # Deep calm harmonic singing bowl chord (136.1 Hz Om tone + fifth 204.15 Hz + octave 272.2 Hz)
    drone = (
        0.55 * np.sin(2.0 * math.pi * 136.1 * t)
        + 0.28 * np.sin(2.0 * math.pi * 204.15 * t)
        + 0.17 * np.sin(2.0 * math.pi * 272.2 * t)
    )
    # Gentle breathing shimmer + occasional soft temple chime every 9 seconds
    shimmer = 0.72 + 0.28 * np.sin(2.0 * math.pi * 0.14 * t)
    sig = drone * shimmer * 0.055
    for start_s in range(0, int(duration_s), 9):
        s_idx = int(start_s * sr)
        e_idx = min(n, s_idx + int(4.5 * sr))
        ct = t[s_idx:e_idx] - start_s
        bell = (np.sin(2.0 * math.pi * 528.0 * ct) + 0.3 * np.sin(2.0 * math.pi * 1056.0 * ct)) * np.exp(-ct * 1.15)
        sig[s_idx:e_idx] += bell * 0.06
    fade_n = min(n // 4, int(1.5 * sr))
    sig[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
    sig[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
    pcm = np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)
    stereo = np.column_stack((pcm, pcm)).ravel()
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())
    return out_wav


def _extract_env(wav_path: Path, n_frames: int, fps: int) -> np.ndarray:
    with wave.open(str(wav_path), "rb") as wf:
        pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
        if wf.getnchannels() > 1:
            pcm = pcm[:: wf.getnchannels()]
        sr = wf.getframerate() or 44100
    step = max(1, sr // fps)
    env = np.zeros(n_frames, dtype=np.float32)
    for i in range(n_frames):
        seg = np.abs(pcm[i * step : (i + 1) * step])
        if seg.size:
            env[i] = min(1.0, float(seg.mean()) / 7500.0)
    return env


def _split_subtitle_chunks(spoken_script: str) -> list[str]:
    clean = _clean_text(spoken_script)
    if len(clean) <= 58 or " " not in clean:
        return [clean] if clean else [""]
    mid = len(clean) // 2
    spaces = [m.start() for m in re.finditer(r"\s+", clean)]
    best = min(spaces, key=lambda idx: abs(idx - mid))
    if best < 15 or len(clean) - best < 15:
        return [clean]
    return [clean[:best].strip(), clean[best:].strip()]


def _render_subtitle_overlay(text: str, font_sub: ImageFont.FreeTypeFont, w: int, h: int) -> Image.Image:
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    lines = _wrap_text(text, font_sub, w - 130, max_lines=3)
    cy = 1435 - (len(lines) - 1) * 24
    for line in lines:
        tw = font_sub.getlength(line)
        _draw_outlined_text(
            d,
            ((w - tw) / 2, cy),
            line,
            font_sub,
            fill=(255, 255, 255, 255),
            stroke_fill=(5, 8, 16, 255),
            stroke_width=8,
        )
        cy += 58
    return layer


def _paint_twinkling_stars(frame: np.ndarray, gf: int) -> None:
    h, w, _ = frame.shape
    for xf, yf, sz, spd, ph, is_gold in _SPARKLES:
        tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(gf * spd + ph))
        if tw < 0.45:
            continue
        cx = int(xf * w)
        cy = int(yf * h)
        r = max(1, int(sz * tw))
        col = np.array([253, 224, 120], dtype=np.float32) if is_gold else np.array([235, 245, 255], dtype=np.float32)
        y0, y1 = max(0, cy - r), min(h, cy + r + 1)
        x0, x1 = max(0, cx - r), min(w, cx + r + 1)
        # Crosshair sparkle highlight
        alpha = min(0.85, tw * 0.85)
        frame[cy : cy + 1, x0:x1] = (frame[cy : cy + 1, x0:x1] * (1.0 - alpha) + col * alpha).astype(np.uint8)
        frame[y0:y1, cx : cx + 1] = (frame[y0:y1, cx : cx + 1] * (1.0 - alpha) + col * alpha).astype(np.uint8)


def _kb_crop(bg_oversized: Image.Image, progress: float, w: int, h: int) -> np.ndarray:
    ow, oh = bg_oversized.size
    zoom = 1.0 + 0.042 * progress
    cw = max(w, int(round(ow / zoom)))
    ch = max(h, int(round(oh / zoom)))
    left = max(0, (ow - cw) // 2)
    top = max(0, int(round((oh - ch) * (0.35 + 0.30 * progress))))
    cropped = bg_oversized.crop((left, top, left + cw, top + ch)).resize((w, h), Image.Resampling.BILINEAR)
    return np.asarray(cropped, dtype=np.uint8).copy()


def _blend_band(dst: np.ndarray, layer_rgb: np.ndarray, layer_a: np.ndarray, y0: int, y1: int, dy: int = 0, fade_u16: int = 256) -> None:
    """Fast banded uint16 alpha composite into dst[y0:y1]."""
    h = dst.shape[0]
    src_y0 = max(0, y0)
    src_y1 = min(h, y1)
    dst_y0 = src_y0 + dy
    dst_y1 = src_y1 + dy
    if dst_y0 < 0:
        src_y0 -= dst_y0
        dst_y0 = 0
    if dst_y1 > h:
        src_y1 -= dst_y1 - h
        dst_y1 = h
    if dst_y1 <= dst_y0 or src_y1 <= src_y0:
        return
    a = layer_a[src_y0:src_y1]
    if fade_u16 < 256:
        a = (a * fade_u16) >> 8
    inv = 256 - a
    d_slice = dst[dst_y0:dst_y1].astype(np.uint16)
    l_slice = layer_rgb[src_y0:src_y1]
    dst[dst_y0:dst_y1] = ((d_slice * inv + l_slice * a) >> 8).astype(np.uint8)




def _thai_wrap_tokens(text: str) -> list[str]:
    """Split text into Thai-safe word tokens (uses pythainlp if installed, else keeps clusters intact)."""
    text = ' '.join((text or '').split())
    if not text:
        return []
    try:
        from pythainlp import word_tokenize
        return [t for t in word_tokenize(text, keep_whitespace=True) if t]
    except Exception:
        pass
    import unicodedata
    # Group leading vowels + base consonant + following combining marks/vowels
    leading = set('เแโใไ')
    tokens: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == ' ':
            tokens.append(' ')
            i += 1
            continue
        tok = ch
        i += 1
        while tok[-1] in leading and i < len(text) and text[i] != ' ':
            tok += text[i]
            i += 1
        while i < len(text) and (unicodedata.category(text[i]).startswith('M') or text[i] in 'ะาำๅๆฯ'):
            tok += text[i]
            i += 1
        tokens.append(tok)
    return tokens


def _editorial_lines(
    canvas,
    text,
    font_path,
    x,
    y,
    width,
    height,
    size,
    color,
    center=False,
    stroke_width: int = 0,
    stroke_fill: str = '#05070d',
    shadow: bool = False,
):
    from PIL import ImageDraw, ImageFont
    draw = ImageDraw.Draw(canvas)
    text = ' '.join((text or '').split())
    if not text:
        return
    tokens = _thai_wrap_tokens(text)
    max_w = max(40, width - 14 - stroke_width * 2)
    lines: list[str] = []
    step = int(size * 1.48)
    font = ImageFont.truetype(str(font_path), size)
    for px in range(size, 23, -2):
        font = ImageFont.truetype(str(font_path), px)
        if px > (42 if size >= 60 else 34) and any(font.getlength(word) > max_w for word in text.split()):
            continue
        cand: list[str] = []
        part = ''
        for tok in tokens:
            if tok == ' ' and not part:
                continue
            if font.getlength(part + tok) > max_w and part.strip():
                cand.append(part.strip())
                part = '' if tok == ' ' else tok
            else:
                part += tok
        if part.strip():
            cand.append(part.strip())
        step = int(px * 1.48)
        lines = cand or [text]
        if len(lines) > 1 and len(lines[-1]) < 4 and px > 34:
            continue
        if step * len(lines) <= height:
            break
    cap = max(1, height // step)
    if len(lines) > cap:
        lines = lines[:cap]
        lines[-1] = lines[-1].rstrip(' ,.-') + '…'
    for j, line in enumerate(lines):
        left = x + (width - font.getlength(line)) / 2 if center else x
        top = y + (height - step * len(lines)) / 2 + j * step
        box = font.getbbox(line)
        ty = top + (step - box[3] - box[1]) / 2
        if shadow:
            for ox, oy in ((0, 5), (3, 4), (-3, 4), (0, -2)):
                draw.text((left + ox, ty + oy), line, font=font, fill='#03050a', stroke_width=max(2, stroke_width), stroke_fill='#03050a')
        draw.text((left, ty), line, font=font, fill=color, stroke_width=stroke_width, stroke_fill=stroke_fill)

def _portrait_for_beat(post, idx, work_dir: Path | None = None):
    """Return a visually verified FULL-BLEED 9:16 sacred deity/shrine portrait from
    assets/brand/deities/ (never showing a mismatched deity face)."""
    names = {
        'ganesha': ('พิฆเนศ', 'พิฆเณศ', 'คเณศ', 'คณปติ', 'ดั๊กดูเศรษฐ์', 'ganesha'),
        'lakshmi': ('ลักษมี', 'คชลักษมี', 'lakshmi'),
        'wessuwan': ('เวสสุวรรณ', 'เวสสุวัณ', 'ปู่เวส', 'เวสสุวรรณ์', 'จาตุมหาราช'),
        'guanyin': ('กวนอิม', 'กวนซืออิม', 'guanyin'),
        'rahu': ('ราหู', 'rahu'),
        'naga': ('พญานาค', 'นาคราช', 'ศรีสุทโธ', 'ศรีปทุมมา', 'อนันตนาค', 'มุจลินท์', 'เพชรภัทร'),
        'brahma': ('พระพรหม', 'ท้าวมหาพรหม'),
        'chinnarat': ('ชินราช', 'พระแก้วมรกต', 'แก้วมรกต', 'พระสยาม'),
        'luangpothuad': ('หลวงปู่ทวด',),
        'sothorn': ('โสธร', 'พระสังกัจจายน์', 'พระสีวลี'),
        'bhaisajya': ('ไภษัชยคุรุ',),
        'doikham': ('ดอยคำ', 'ทันใจ', 'ปิยมหาราช', 'รัชกาลที่5'),
        'tiger-shrine': ('เจ้าพ่อเสือ',),
    }
    local_map = {
        'ganesha': ['ganesha.png'],
        'lakshmi': ['lakshmi.png'],
        'naga': ['naga.png'],
        'brahma': ['brahma.jpg'],
        'wessuwan': ['vesuwan_shrine.jpg'],
        'guanyin': ['guanyin.png'],
        'rahu': ['rahu.png'],
        'chinnarat': ['chinnarat.jpg'],
        'luangpothuad': ['luangpothuad.jpg'],
        'sothorn': ['sothorn.jpg'],
        'bhaisajya': ['bhaisajya.jpg'],
        'doikham': ['doikham.jpg'],
        'tiger-shrine': ['tiger-shrine.jpg'],
    }
    def find(text):
        return [key for key, aliases in names.items() if any(a in text.lower() for a in aliases)]
    def scene(b):
        return f'{b.tag} {b.headline} {b.bullet} {b.spoken_script}'
    hits = find(scene(post.beats[idx])) or find(f'{post.title} {post.category}') or find(' '.join(map(scene, post.beats)))
    deities_dir = _assets_dir() / 'brand' / 'deities'
    if hits:
        key = hits[idx % len(hits)]
        candidates = local_map.get(key, [])
        if candidates:
            fname = candidates[idx % len(candidates)]
            p = deities_dir / fname
            if p.is_file():
                return p
    # Never fall back to flat cartoon candle/mountain silhouettes:
    # For general blessing/fortune/reflection topics, rotate across verified FULL-BLEED 9:16 sacred shrine & deity portraits!
    verified_pool = [
        'chinnarat.jpg', 'sothorn.jpg', 'doikham.jpg', 'brahma.jpg',
        'luangpothuad.jpg', 'guanyin.png', 'ganesha.png', 'lakshmi.png',
        'naga.png', 'vesuwan_shrine.jpg', 'bhaisajya.jpg', 'tiger-shrine.jpg',
    ]
    available = [fn for fn in verified_pool if (deities_dir / fn).is_file()]
    if available:
        import hashlib as _hl
        h_val = int(_hl.sha256(f"{getattr(post, 'title', '')}|{idx}".encode('utf-8')).hexdigest()[:8], 16)
        return deities_dir / available[h_val % len(available)]
    lotus = _assets_dir() / 'brand' / 'png' / 'lotus.png'
    return lotus if lotus.is_file() else None


_LIKHITFA_THEMES = (
    # (name, sky_mid, edge, gold, glow_rgb, ink)
    ("indigo_moon", "#1c2d54", "#0c1222", "#f6d379", (255, 198, 92), "#fff7e2"),
    ("mahogany_dusk", "#4b252e", "#120a10", "#f4c872", (255, 168, 76), "#fff6df"),
    ("emerald_temple", "#153d3d", "#081718", "#edd083", (144, 224, 178), "#f4fff7"),
    ("royal_plum", "#3d2250", "#10091c", "#f7cf86", (222, 166, 255), "#fff5ff"),
    ("golden_dawn", "#5c3b28", "#18100c", "#ffe08c", (255, 206, 108), "#fff8e6"),
    ("obsidian_gold", "#232a3a", "#0a0d14", "#ecc76c", (255, 208, 118), "#fff8e4"),
)


def _draw_kanok_corners(draw: ImageDraw.ImageDraw, w: int, h: int, gold: str, alpha: int = 210) -> None:
    """Delicate royal Thai gold corner flourish motifs matching Likhitfa editorial template."""
    import math
    col = gold
    # Corner ornamental L-lines + leaf arcs
    pad = 34
    arm = 76
    for sx, sy, dx, dy in ((pad, pad, 1, 1), (w - pad, pad, -1, 1), (pad, h - pad, 1, -1), (w - pad, h - pad, -1, -1)):
        draw.line((sx, sy, sx + dx * arm, sy), fill=col, width=3)
        draw.line((sx, sy, sx, sy + dy * arm), fill=col, width=3)
        draw.ellipse((sx + dx * 10 - 5, sy + dy * 10 - 5, sx + dx * 10 + 5, sy + dy * 10 + 5), fill=col)
        # Subtle petal leaves along corner
        for k in range(3):
            ox = sx + dx * (26 + k * 24)
            oy = sy + dy * (22 + (2 - k) * 14)
            pts = [
                (ox, oy),
                (ox + dx * 18, oy - dy * 6),
                (ox + dx * 26, oy + dy * 8),
                (ox + dx * 8, oy + dy * 12),
            ]
            draw.polygon(pts, outline=col)


def _draw_gold_divider(draw: ImageDraw.ImageDraw, cx: int, y: int, half_w: int, gold: str) -> None:
    """Ornamental gold divider ——— ❖ ———."""
    gap = 28
    draw.line((cx - half_w, y, cx - gap, y), fill=gold, width=3)
    draw.line((cx + gap, y, cx + half_w, y), fill=gold, width=3)
    draw.polygon([(cx, y - 14), (cx + 14, y), (cx, y + 14), (cx - 14, y)], fill=gold)
    draw.ellipse((cx - 38, y - 4, cx - 30, y + 4), fill=gold)
    draw.ellipse((cx + 30, y - 4, cx + 38, y + 4), fill=gold)


def _draw_celestial_backdrop(w: int, h: int, variant: int, edge: str = '#101827', halo_cx: int | None = None, halo_cy: int = 910, sky_override: str | None = None, glow_rgb: tuple[int, int, int] = (255, 184, 82)) -> tuple[Image.Image, str, int]:
    import math
    sky = sky_override or ['#1c2d54', '#4b252e', '#153d3d'][variant % 3]
    base = ImageOps.colorize(Image.linear_gradient('L').resize((w, h)), edge, edge, mid=sky)
    cx = [500, 700, 325][variant % 3] if halo_cx is None else halo_cx
    glow = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for r in range(380, 0, -8):
        a = int(112 * ((1 - r / 380) ** 2.6))
        gd.ellipse((cx - r, halo_cy - r, cx + r, halo_cy + r), fill=(*glow_rgb, a))
    # Subtle stars + crescent moon on non-emblem upper sky
    rng_seed = (variant * 97 + 13) % 997
    for s in range(42):
        sx = (s * 197 + rng_seed * 17) % w
        sy = (s * 113 + rng_seed * 29) % int(h * 0.52)
        sr = 1 + (s % 3 == 0)
        gd.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(255, 240, 200, 110 + (s * 19) % 120))
    # Crescent moon accent tucked cleanly into upper corner away from headlines
    mx, my = 862, 134
    mr = 40
    gd.ellipse((mx - mr, my - mr, mx + mr, my + mr), fill=(255, 224, 146, 225))
    gd.ellipse((mx - mr + 20, my - mr - 6, mx + mr + 20, my + mr - 6), fill=(*Image.new('RGB', (1, 1), sky).getpixel((0, 0)), 255))
    base = Image.alpha_composite(base.convert('RGBA'), glow).convert('RGB')
    d = ImageDraw.Draw(base)
    for k, col in enumerate(['#2c243a', '#171c2e', edge]):
        ridge = [(x, int(1020 + k * 78 + 46 * math.sin(x / 124 + k + variant) + 18 * math.sin(x / 49))) for x in range(0, w + 10, 6)]
        d.polygon(ridge + [(w, h), (0, h)], fill=col)
    for x in (96, 910):
        for tier in range(4):
            width = 46 + tier * 22
            y = 995 + tier * 38
            d.polygon([(x - width, y), (x, y - 76), (x + width, y)], fill=edge)
        d.polygon([(x - 9, 956), (x, 804), (x + 9, 956)], fill=edge)
    return base, sky, cx


def _resolve_likhitfa_visual_kind(post, slot_time: str | None = None) -> str:
    """Strict slot-to-visual separation — NEVER show random deity portraits on non-deity topics!

    - 'swatch': 06:00 morning สีเสื้อมงคล (wardrobe color swatches!)
    - 'zodiac': 11:30 lunch จัดอันดับราศี / ดวง 12 ราศี (golden rank cards!)
    - 'tarot':  18:30 evening เปิดไพ่ / ตัวเลขนำโชค / ทำนายฝัน (3 fanned tarot cards!)
    - 'deity':  21:00 night บทสวด & ขอพรองค์เทพ (full-bleed 9:16 photorealistic deity portrait!)
    """
    st = (slot_time or "").strip()
    blob = f"{getattr(post, 'title', '')} {getattr(post, 'category', '')}".lower()
    if any(k in blob for k in ("สีเสื้อ", "สีมงคล", "สีกาลกิณี", "แต่งตัว")):
        return "swatch"
    if any(k in blob for k in ("เปิดไพ่", "ไพ่", "เลขเด็ด", "เลขมงคล", "ทำนายฝัน", "เลือกทาง")):
        return "tarot"
    if any(k in blob for k in ("ราศี", "จัดอันดับ")):
        return "zodiac"
    if any(k in blob for k in ("บทสวด", "คาถา", "ขอพร", "อวยพร", "บูชา", "พระ", "ท้าว", "พญา", "เจ้าแม่", "หลวง", "เทพ")):
        return "deity"
    if st == "06:00":
        return "swatch"
    if st == "11:30":
        return "zodiac"
    if st == "18:30":
        return "tarot"
    return "deity"


def _draw_non_deity_scene(post, idx: int, visual_kind: str, font: Path, accent: str, sky_col: str, edge: str, glow_rgb: tuple[int, int, int], ink: str, variant: int) -> Image.Image:
    """Renders luxury non-deity visuals using real T-shirt SVGs, Zodiac SVGs, Crown/Medal SVGs & REAL likhitfa.online tarot PNGs."""
    from engine.content_writer import WEEKLY_LUCKY_COLORS
    from engine.svg_icons import render_rank_crown_icon, render_tshirt_icon, render_zodiac_icon

    beat = post.beats[idx]
    title = beat.headline or post.title
    bullet = (beat.bullet or '').strip()
    if bullet == title.strip():
        bullet = ''

    base, _, _ = _draw_celestial_backdrop(1080, 1920, variant, edge, halo_cx=540, halo_cy=760, sky_override=sky_col, glow_rgb=glow_rgb)
    base_rgba = base.convert("RGBA")
    d = ImageDraw.Draw(base_rgba)
    _draw_kanok_corners(d, 1080, 1920, accent)

    _editorial_lines(base_rgba, 'likhitfa.online', font, 84, 72, 460, 56, 38, accent, False, stroke_width=4, stroke_fill='#05070d', shadow=True)
    # Slot label badge top-right
    slot_labels = {"swatch": "สีเสื้อมงคลเช้า", "zodiac": "เช็กดวง 12 ราศี", "tarot": "เปิดไพ่จริง 3 ใบ"}
    f_pill = ImageFont.truetype(str(font), 26)
    sl_txt = slot_labels.get(visual_kind, "ลิขิตฟ้า")
    sl_w = int(f_pill.getlength(sl_txt)) + 38
    d.rounded_rectangle((1000 - sl_w, 72, 1000, 122), radius=25, fill="#10182b", outline=accent, width=3)
    d.text((1000 - sl_w + 19, 79), sl_txt, font=f_pill, fill=accent)

    _editorial_lines(base_rgba, title, font, 72, 158, 936, 156, 58, accent, True, stroke_width=5, stroke_fill='#05070d', shadow=True)
    _draw_gold_divider(d, 540, 326, 240, accent)
    if bullet:
        _editorial_lines(base_rgba, bullet, font, 86, 344, 908, 76, 34, ink, True, stroke_width=3, stroke_fill='#05070d', shadow=True)

    f_role = ImageFont.truetype(str(font), 28)
    f_num = ImageFont.truetype(str(font), 30)
    f_card_title = ImageFont.truetype(str(font), 32)
    f_card_sub = ImageFont.truetype(str(font), 24)

    dual_palette = {
        "เขียว": "#16A34A", "ม่วง": "#7C3AED", "ดำ": "#1E293B", "ฟ้า": "#38BDF8",
        "น้ำเงิน": "#1D4ED8", "แดง": "#DC2626", "ส้ม": "#EA580C", "ทอง": "#F59E0B",
        "ชมพู": "#EC4899", "เหลือง": "#FACC15", "ขาว": "#F8FAFC", "ครีม": "#FEF3C7",
        "น้ำตาล": "#92400E", "เทา": "#475569",
    }

    if visual_kind == "swatch":
        # Sequential 1 -> 2 -> 3 -> 4 vertical rows with crisp REAL vector T-SHIRT SVG icons!
        dt = datetime.now(ZoneInfo("Asia/Bangkok"))
        info = WEEKLY_LUCKY_COLORS.get(dt.weekday(), WEEKLY_LUCKY_COLORS[0])
        rows = [
            ("1. เสริมการงาน & บารมี", "ผู้ใหญ่หนุน ประชุม-สมัครงานราบรื่น", info["work"][0], info["work"][1], False),
            ("2. เสริมการเงิน & โชคลาภ", "เจรจาปิดดีล รับทรัพย์คล่องตัว", info["money"][0], info["money"][1], False),
            ("3. เสริมเมตตา & ความรัก", "พูดจามีเสน่ห์ คนรอบข้างเอ็นดู", info["love"][0], info["love"][1], False),
            ("4. สีที่ควรเลี่ยงวันนี้", "เลี่ยงใช้เป็นสีหลักในนัดสำคัญ", info["avoid"][0], info["avoid"][1], True),
        ]
        y_start = 456
        row_h = 186
        gap = 24
        for r_i, (role, desc, cname, hex_col, is_avoid) in enumerate(rows):
            y0 = y_start + r_i * (row_h + gap)
            border_col = "#ef4444" if is_avoid else accent
            bg_fill = (38, 16, 22, 232) if is_avoid else (15, 23, 42, 235)
            d.rounded_rectangle((78, y0, 1002, y0 + row_h), radius=30, fill=bg_fill, outline=border_col, width=4)
            # Soft glowing icon stage on the left
            d.rounded_rectangle((100, y0 + 18, 256, y0 + row_h - 18), radius=24, fill=(30, 41, 59, 210), outline=border_col, width=2)
            found_cols = [hx for kw, hx in dual_palette.items() if kw in cname]
            c_left = found_cols[0] if found_cols else hex_col
            c_right = found_cols[1] if len(found_cols) >= 2 else c_left
            shirt_img = render_tshirt_icon(c_left, c_right if not is_avoid else c_left, avoid=is_avoid, size=140)
            base_rgba.alpha_composite(shirt_img, (108, y0 + 23))
            # Razor-sharp aligned text column
            role_col = "#fca5a5" if is_avoid else "#fde68a"
            d.text((286, y0 + 24), role, font=f_role, fill=role_col)
            _editorial_lines(base_rgba, cname, font, 286, y0 + 68, 680, 56, 42, "#ffffff", False)
            d.text((286, y0 + 132), desc, font=f_card_sub, fill="#cbd5e1")

    elif visual_kind == "zodiac":
        # Clean aligned 3-row Zodiac leaderboard with REAL Zodiac SVG medallions + Crown/Medal SVG badges!
        bullets = list(getattr(post, "bullets", []) or [])
        default_zodiacs = [
            ("ราศีเมษ & ราศีสิงห์", "งานเด่น ผู้ใหญ่สนับสนุน มีเกณฑ์รับทรัพย์", "#facc15"),
            ("ราศีตุลย์ & ราศีมังกร", "คำพูดพารวย ปิดดีลเจรจาได้ข่าวดี", "#e2e8f0"),
            ("เลขมงคลภาพรวมวันนี้", "เด่น 4 – 5 – 9 (จับคู่ 45, 59, 459)", "#f59e0b"),
        ]
        parsed_rows = []
        for r_i in range(3):
            raw_b = (bullets[r_i] if r_i < len(bullets) else "").strip()
            if ":" in raw_b:
                head_txt, body_txt = [x.strip() for x in raw_b.split(":", 1)]
                head_txt = re.sub(r"^อันดับ\s*\d+\s*", "", head_txt).strip()
            else:
                head_txt, body_txt = default_zodiacs[r_i][0], (raw_b or default_zodiacs[r_i][1])
            parsed_rows.append((r_i + 1, head_txt, body_txt, default_zodiacs[r_i][2]))

        y_start = 468
        row_h = 240
        gap = 34
        for r_i, (rank_num, head_txt, body_txt, medal_col) in enumerate(parsed_rows):
            y0 = y_start + r_i * (row_h + gap)
            is_top = (r_i == idx % 3) or (idx == 0 and r_i == 0)
            fill_c = (23, 37, 68, 240) if is_top else (15, 23, 42, 228)
            d.rounded_rectangle((74, y0, 1006, y0 + row_h), radius=34, fill=fill_c, outline=medal_col, width=5 if is_top else 3)
            # Crisp vector Zodiac glyph medallion on left (or golden crown badge for lucky-number summary row)
            if any(z in head_txt for z in ("เมษ", "พฤษภ", "เมถุน", "กรกฎ", "สิงห์", "กันย์", "ตุลย์", "พิจิก", "ธนู", "มังกร", "กุมภ์", "มีน")):
                z_icon = render_zodiac_icon(head_txt, color=medal_col, bg="#10182b", size=144)
            else:
                z_icon = render_rank_crown_icon(rank_num, size=128)
            base_rgba.alpha_composite(z_icon, (104 if z_icon.width == 144 else 112, y0 + (48 if z_icon.height == 144 else 56)))
            # Crisp Crown / Silver / Bronze SVG rank icon cleanly aligned at top-right!
            crown = render_rank_crown_icon(rank_num, size=62)
            base_rgba.alpha_composite(crown, (912, y0 + 24))
            d.text((280, y0 + 30), f"อันดับ {rank_num}", font=f_num, fill=medal_col)
            _editorial_lines(base_rgba, head_txt, font, 280, y0 + 70, 610, 56, 40, "#ffffff", False)
            d.line((280, y0 + 134, 960, y0 + 134), fill=medal_col, width=2)
            _editorial_lines(base_rgba, body_txt, font, 280, y0 + 148, 690, 74, 29, "#e2e8f0", False)

    else:
        # REAL authentic Tarot card artwork pulled from the user's OWN likhitfa.online deck!
        tarot_dir = _assets_dir() / "brand" / "tarot"
        deck_sets = [
            [("sun.png", "The Sun", "ข่าวดีขยับตัว"), ("wheel.png", "Wheel of Fortune", "โอกาสใหม่เข้ามา"), ("star.png", "The Star", "ใจสงบลงตัว")],
            [("magician.png", "The Magician", "ลงมือแล้วปัง"), ("empress.png", "The Empress", "อุดมสมบูรณ์"), ("world.png", "The World", "สำเร็จครบจบ")],
            [("lovers.png", "The Lovers", "เมตตา-รักดี"), ("sun.png", "The Sun", "แสงสว่างเปิดทาง"), ("moon.png", "The Moon", "ฟังสัญชาตญาณ")],
        ]
        chosen_set = deck_sets[datetime.now(ZoneInfo("Asia/Bangkok")).toordinal() % len(deck_sets)]
        card_w, card_h = 286, 510
        xs = (64, 397, 730)
        ys = (540, 492, 540)
        for c_i, ((fn, eng_name, th_lbl), cx0, cy0) in enumerate(zip(chosen_set, xs, ys)):
            is_focus = (idx == c_i + 1) or (idx == 0 and c_i == 1)
            lift = -26 if is_focus else 0
            border = "#ffe066" if is_focus else accent
            bw = 8 if is_focus else 4
            # Drop shadow + luminous frame
            d.rounded_rectangle((cx0 + 8, cy0 + lift + 12, cx0 + card_w + 8, cy0 + card_h + lift + 12), radius=24, fill=(4, 6, 14, 210))
            d.rounded_rectangle((cx0 - 6, cy0 + lift - 6, cx0 + card_w + 6, cy0 + card_h + lift + 6), radius=26, fill=border)
            fp = tarot_dir / fn
            if fp.is_file():
                with Image.open(fp) as tc:
                    card_img = ImageOps.fit(tc.convert("RGB"), (card_w, card_h), Image.Resampling.LANCZOS)
                mask = Image.new("L", (card_w, card_h), 0)
                ImageDraw.Draw(mask).rounded_rectangle((0, 0, card_w, card_h), radius=20, fill=255)
                base_rgba.paste(card_img, (cx0, cy0 + lift), mask)
            # Clean bottom label pill right underneath each real card (roomy height so eng_name never clips!)
            ly = cy0 + lift + card_h + 18
            d.rounded_rectangle((cx0 + 6, ly, cx0 + card_w - 6, ly + 116), radius=20, fill=(15, 23, 42, 240), outline=border, width=3)
            f_t_top = ImageFont.truetype(str(font), 21)
            top_lbl = f"ใบที่ {c_i + 1} · {eng_name}"
            tw_t = f_t_top.getlength(top_lbl)
            if tw_t > card_w - 28:
                f_t_top = ImageFont.truetype(str(font), 18)
                tw_t = f_t_top.getlength(top_lbl)
            d.text((cx0 + (card_w - tw_t) / 2, ly + 14), top_lbl, font=f_t_top, fill=border)
            _editorial_lines(base_rgba, th_lbl, font, cx0 + 12, ly + 54, card_w - 24, 48, 26, "#ffffff", True)

    return base_rgba.convert("RGB")


def _motion_scene(post, idx, fonts_dir, env, fps, w, h, work_dir: Path | None = None, slot_time: str | None = None):
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    import hashlib, math
    beat = post.beats[idx]
    font = fonts_dir / 'Kanit-Bold.ttf'
    digest = int(hashlib.sha256(f"{post.title}|{idx}".encode("utf-8")).hexdigest()[:8], 16)
    theme_idx = (digest + datetime.now(ZoneInfo("Asia/Bangkok")).toordinal()) % len(_LIKHITFA_THEMES)
    _, sky_col, edge, accent, glow_rgb, ink = _LIKHITFA_THEMES[theme_idx]
    variant = (digest // 7) % 3
    n = len(env)
    title = beat.headline or post.title
    bullet = (beat.bullet or '').strip()
    if bullet == title.strip():
        bullet = ''
    def label(*args):
        _editorial_lines(base, args[0], font, *args[1:])
    visual_kind = _resolve_likhitfa_visual_kind(post, slot_time)
    portrait = _portrait_for_beat(post, idx, work_dir=work_dir) if visual_kind == "deity" else None
    is_deity_portrait = bool(visual_kind == "deity" and portrait and (portrait.parent.name in ('deities', 'wallpapers')))
    is_emblem = bool(visual_kind == "deity" and portrait and not is_deity_portrait)
    cx = [500, 690, 325][variant]
    if visual_kind != "deity":
        base = _draw_non_deity_scene(post, idx, visual_kind, font, accent, sky_col, edge, glow_rgb, ink, variant)
    elif is_deity_portrait and portrait:
        # TRUE FULL-BLEED 9:16 CINEMATIC PORTRAIT (edge-to-edge, NO box, NO white frame!)
        with Image.open(portrait) as src:
            art_rgb = src.convert('RGB')
        # Subtle slow zoom/pan Ken Burns feel per beat keeps video cinematic & alive
        scale = 1.0 + 0.03 * (idx % 2)
        sw, sh = int(1080 * scale), int(1920 * scale)
        fitted = ImageOps.fit(art_rgb, (sw, sh), Image.Resampling.LANCZOS, centering=(0.5, 0.42))
        crop_x = (sw - 1080) // 2
        crop_y = (sh - 1920) // 2
        base = fitted.crop((crop_x, crop_y, crop_x + 1080, crop_y + 1920))
        # Strong dual cinematic dark scrim so gold/white Thai text is 100% razor-sharp even over bright art!
        scrim = np.zeros((1920, 1080, 4), dtype=np.uint8)
        ys = np.linspace(0.0, 1.0, 1920)
        a = np.zeros(1920, dtype=np.float32)
        # Top zone (0..38%): deep dark fade backing "ลิขิตฟ้า.", headline, divider & bullet
        top_n = int(1920 * 0.38)
        t_norm = ys[:top_n] / 0.38
        a[:top_n] = 236.0 * (1.0 - t_norm) ** 0.85
        # Bottom zone (58..100%): strong dark fade backing subtitle / mantra
        bot_start = int(1920 * 0.58)
        b_norm = np.clip((ys[bot_start:] - 0.58) / 0.42, 0.0, 1.0)
        a[bot_start:] = np.maximum(a[bot_start:], 238.0 * (b_norm ** 0.85))
        # Subtle global edge vignette so corner Kanok gold stays crisp
        scrim[:, :, 0], scrim[:, :, 1], scrim[:, :, 2] = 5, 7, 15
        scrim[:, :, 3] = np.clip(a, 0, 244).astype(np.uint8)[:, None]
        base = Image.alpha_composite(base.convert('RGBA'), Image.fromarray(scrim, 'RGBA')).convert('RGB')
        d0 = ImageDraw.Draw(base)
        _draw_kanok_corners(d0, 1080, 1920, accent)
        # Floating borderless royal gold domain mark WITH crisp dark outline & shadow for 100% legibility!
        _editorial_lines(base, 'likhitfa.online', font, 84, 72, 460, 56, 38, accent, False, stroke_width=4, stroke_fill='#05070d', shadow=True)
        _editorial_lines(base, title, font, 70, 146, 940, 178, 70, accent, True, stroke_width=6, stroke_fill='#05070d', shadow=True)
        _draw_gold_divider(d0, 540, 344, 225, accent)
        if bullet:
            _editorial_lines(base, bullet, font, 80, 364, 920, 106, 42, ink, True, stroke_width=5, stroke_fill='#05070d', shadow=True)
    elif is_emblem and portrait:
        base, _, cx = _draw_celestial_backdrop(1080, 1920, variant, edge, halo_cx=500, halo_cy=825, sky_override=sky_col, glow_rgb=glow_rgb)
        with Image.open(portrait) as src:
            emblem = src.convert('RGBA')
        mcx, mcy, mr = 500, 825, 244
        glow = Image.new('RGBA', base.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        for rad in range(mr + 100, mr - 10, -8):
            alpha = int(56 * ((1.0 - max(0.0, (rad - mr)) / 100.0) ** 2))
            gd.ellipse((mcx - rad, mcy - rad, mcx + rad, mcy + rad), fill=(*glow_rgb, alpha))
        gd.ellipse((mcx - mr, mcy - mr, mcx + mr, mcy + mr), fill=(16, 22, 36, 228), outline=(*Image.new('RGB', (1, 1), accent).getpixel((0, 0)), 245), width=6)
        gd.ellipse((mcx - mr + 16, mcy - mr + 16, mcx + mr - 16, mcy + mr - 16), outline=(*Image.new('RGB', (1, 1), accent).getpixel((0, 0)), 115), width=2)
        base = Image.alpha_composite(base.convert('RGBA'), glow).convert('RGB')
        emblem = ImageOps.contain(emblem, (int(mr * 1.46), int(mr * 1.46)), Image.Resampling.LANCZOS)
        base.paste(emblem, (mcx - emblem.width // 2, mcy - emblem.height // 2), emblem)
        d0 = ImageDraw.Draw(base)
        _draw_kanok_corners(d0, 1080, 1920, accent)
        label('likhitfa.online', 84, 66, 440, 54, 36, accent, False)
        label(title, 84, 152, 832, 224, 66, ink, True)
        _draw_gold_divider(d0, 500, 412, 220, accent)
        label(bullet, 96, 1118, 808, 126, 37, accent, True)
    else:
        base, _, cx = _draw_celestial_backdrop(1080, 1920, variant, edge, sky_override=sky_col, glow_rgb=glow_rgb)
        d = ImageDraw.Draw(base)
        _draw_kanok_corners(d, 1080, 1920, accent)
        d.rounded_rectangle((cx - 52, 1004, cx + 52, 1190), 14, fill='#e39851')
        d.ellipse((cx - 52, 993, cx + 52, 1020), fill=accent)
        d.line((cx, 1004, cx, 968), fill=edge, width=6)
        label('likhitfa.online', 84, 66, 440, 54, 36, accent, False)
        center_align = (idx % 2 == 0)
        label(title, 90, 210, 820, 310, 84, accent if idx in (0, 2) else ink, center_align)
        _draw_gold_divider(d, 500, 550, 230, accent)
        label(bullet, 96, 586, 808, 150, 44, ink if idx in (0, 2) else accent, center_align)
    chunks = _split_subtitle_chunks(beat.spoken_script) or ['']
    weights = [max(1, len(c)) for c in chunks]
    ends = np.cumsum(weights) * n / sum(weights)
    last = -1
    for frame in range(n):
        t = frame / fps
        part = min(len(chunks) - 1, int(np.searchsorted(ends, frame, side='right')))
        if part != last:
            layer = base.copy()
            # Sleek compact translucent dark band tightly framing the subtitle line (does not cover deity art!)
            sub_band = Image.new('RGBA', layer.size, (0, 0, 0, 0))
            sd = ImageDraw.Draw(sub_band)
            sd.rounded_rectangle((78, 1344, 1002, 1478), radius=28, fill=(4, 6, 14, 148))
            layer = Image.alpha_composite(layer.convert('RGBA'), sub_band).convert('RGB')
            _editorial_lines(layer, chunks[part], font, 94, 1330, 892, 162, 44, ink, True, stroke_width=4, stroke_fill='#04060d', shadow=True)
            last = part
        out = layer.copy()
        pen = ImageDraw.Draw(out)
        if visual_kind == "deity" and not is_deity_portrait and not is_emblem:
            dx = int(9 * math.sin(t * 5) + 4 * math.sin(t * 13))
            pen.polygon([(cx - 27, 938), (cx + dx, 825 + dx), (cx + 27, 938)], fill='#ffba39')
            pen.ellipse((cx - 27, 910, cx + 27, 976), fill='#ffbd43')
            pen.ellipse((cx - 15, 897 + dx, cx + 16, 966), fill='#fff8ce')
        for k in range(0 if is_deity_portrait else 28):
            x = (k * 173 + int(15 * math.sin(k + t))) % 1080
            y = 1200 - (k * 73 + int(t * 30)) % 430
            pen.ellipse((x, y, x + 3, y + 3), fill=accent)
        pen.rectangle((100, 1550, 894, 1555), fill='#3a4258')
        pen.rectangle((100, 1550, 100 + int(794 * (idx + (frame + 1) / n) / len(post.beats)), 1555), fill=accent)
        if (w, h) != out.size:
            wide = Image.new('RGB', (w, h), edge)
            small = ImageOps.contain(out, (w, h))
            wide.paste(small, ((w - small.width) // 2, (h - small.height) // 2))
            out = wide
        yield out.tobytes()

def render_likhitfa_reel(*, post: LikhitfaPost, fonts_dir: Path, work_dir: Path, output_path: Path, slot_time: str | None = None) -> tuple[Path, float]:
    w, h, fps, fade_frames = 1080, 1920, 30, 9
    pal = resolve_likhitfa_palette(slot_time)
    p_top = pal["pill_top"]  # type: ignore[assignment]
    p_bot = pal["pill_bot"]  # type: ignore[assignment]
    p_glow = pal["pill_glow"]  # type: ignore[assignment]
    font_bold = fonts_dir / "Kanit-Bold.ttf"
    f_head = ImageFont.truetype(str(font_bold.resolve()), 60)
    f_sub = ImageFont.truetype(str(font_bold.resolve()), 44)
    f_date = ImageFont.truetype(str((fonts_dir / "Kanit-Medium.ttf").resolve()), 25)
    today_str = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%d/%m/%Y")

    is_post_chant = any(k in f"{post.title} {post.category}" for k in _CHANT_WORDS)
    beat_specs: list[dict[str, object]] = []
    aligned_wavs: list[Path] = []
    for idx, beat in enumerate(post.beats):
        is_beat_chant = is_post_chant or any(k in f"{beat.tag} {beat.headline} {beat.spoken_script}" for k in _CHANT_WORDS)
        wav = work_dir / f"beat_{idx:02d}.wav"
        dur = synthesize_thai_voice(beat.spoken_script, wav, is_chanting=is_beat_chant)
        n_f = max(fps, int(round((dur + (0.28 if (is_beat_chant and idx < len(post.beats) - 1) else (0.14 if idx < len(post.beats) - 1 else 0.45))) * fps)))
        env = _extract_env(wav, n_f, fps)
        pad_wav = work_dir / f"beat_aligned_{idx:02d}.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-af", f"apad=whole_dur={n_f / fps:.4f}", "-ar", "44100", "-ac", "2", str(pad_wav)], check=True)
        aligned_wavs.append(pad_wav)
        beat_specs.append({'env': env})

    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.resolve()}'" for p in aligned_wavs), encoding="utf-8")
    narration_wav = work_dir / "narration.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:a", "pcm_s16le", str(narration_wav)], check=True)
    with wave.open(str(narration_wav), "rb") as wf:
        total_dur = wf.getnframes() / float(wf.getframerate() or 44100)

    final_audio = narration_wav
    if is_post_chant:
        drone_wav = _synth_temple_drone(work_dir / "temple_drone.wav", total_dur + 1.0)
        mixed_wav = work_dir / "chant_mixed.wav"
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-i", str(narration_wav), "-i", str(drone_wav),
                    "-filter_complex", "[0:a]volume=1.0[v];[1:a]volume=0.80[b];[v][b]amix=inputs=2:duration=first:dropout_transition=2",
                    "-ar", "44100", "-ac", "2", str(mixed_wav),
                ],
                check=True,
            )
            final_audio = mixed_wav
        except Exception:
            final_audio = narration_wav

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
        "-i", str(final_audio),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(output_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for idx, spec in enumerate(beat_specs):
            for pixels in _motion_scene(post, idx, fonts_dir, spec['env'], fps, w, h, work_dir=work_dir, slot_time=slot_time):
                proc.stdin.write(pixels)
        proc.stdin.close()
    finally:
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg encoding failed for Likhitfa reel")
    return output_path, total_dur
