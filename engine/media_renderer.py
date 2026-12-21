"""Likhitfa Celestial Night-Sky Infographic Photo Card (1080x1350) & Motion Reel (1080x1920) renderer."""
from __future__ import annotations

import asyncio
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
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from engine.content_writer import LikhitfaPost

VOICE_NAME = "th-TH-PremwadeeNeural"  # Calm warm Thai female narrator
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
    "06:00": {  # สีเสื้อมงคลประจำวัน — Dawn Indigo & Champagne Gold
        "bg_file": "bg_04_golden_horizon.jpg",
        "pill_top": (29, 111, 232),
        "pill_bot": (11, 71, 161),
        "pill_glow": (56, 152, 255, 115),
        "tone": "gold",
        "head_fill": (253, 224, 71, 255),
        "glass_bg": (12, 20, 48, 175),
        "glass_border": (253, 224, 71, 150),
        "label": "สีเสื้อมงคลเช้า",
    },
    "08:00": {  # ดวงวันนี้ 12 ราศี — Milky Way Royal Blue & Starlight Silver
        "bg_file": "bg_01_milkyway.jpg",
        "pill_top": (37, 99, 235),
        "pill_bot": (30, 58, 138),
        "pill_glow": (96, 165, 250, 115),
        "tone": "blue",
        "head_fill": (254, 240, 138, 255),
        "glass_bg": (8, 20, 51, 178),
        "glass_border": (147, 197, 253, 170),
        "label": "ดวงวันนี้ 12 ราศี",
    },
    "11:30": {  # จัดอันดับราศีดวงเด่น — Aurora Emerald & Bright Gold
        "bg_file": "bg_03_aurora_sky.jpg",
        "pill_top": (13, 148, 136),
        "pill_bot": (15, 118, 110),
        "pill_glow": (45, 212, 191, 120),
        "tone": "emerald",
        "head_fill": (110, 231, 183, 255),
        "glass_bg": (6, 36, 36, 176),
        "glass_border": (94, 234, 212, 165),
        "label": "จัดอันดับดวงเด่น",
    },
    "15:00": {  # เลขนำโชค & ศาสตร์ความเชื่อ — Starry Ruby & Rose Gold
        "bg_file": "bg_02_lake_stars.jpg",
        "pill_top": (225, 29, 72),
        "pill_bot": (159, 18, 57),
        "pill_glow": (251, 113, 133, 120),
        "tone": "coral",
        "head_fill": (253, 230, 138, 255),
        "glass_bg": (45, 10, 24, 176),
        "glass_border": (253, 164, 175, 165),
        "label": "เลขนำโชคบ่าย",
    },
    "18:30": {  # กิจกรรมทำนายดวง / เลือกไพ่ — Twilight Amethyst & Orchid
        "bg_file": "bg_01_milkyway.jpg",
        "pill_top": (124, 58, 237),
        "pill_bot": (76, 29, 149),
        "pill_glow": (167, 139, 250, 125),
        "tone": "amethyst",
        "head_fill": (233, 213, 255, 255),
        "glass_bg": (27, 16, 53, 180),
        "glass_border": (196, 181, 253, 170),
        "label": "เลือกไพ่ค่ำนี้",
    },
    "21:00": {  # บทสวด & อวยพรก่อนนอน — Sacred Gold & Midnight Lotus
        "bg_file": "bg_04_golden_horizon.jpg",
        "pill_top": (217, 119, 6),
        "pill_bot": (146, 64, 14),
        "pill_glow": (251, 191, 36, 125),
        "tone": "gold",
        "head_fill": (254, 243, 199, 255),
        "glass_bg": (34, 20, 8, 176),
        "glass_border": (252, 211, 77, 170),
        "label": "บทสวดอวยพร",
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
    if any(k in t for k in ("พิฆเนศ", "คเณศ")):
        return "ganesha.png"
    if any(k in t for k in ("เวสสุวรรณ", "คุ้มครอง", "ปู่เวส")):
        return "wessuwan.png"
    if any(k in t for k in ("พญานาค", "นาคราช", "ฝันเห็นงู", "งูใหญ่")):
        return "dream-snake.png"
    if any(k in t for k in ("ลักษมี", "พระแม่")):
        return "lakshmi.png"
    if any(k in t for k in ("บทสวด", "อวยพร", "ขอพร", "สาธุ")):
        deities = ("ganesha.png", "lakshmi.png", "wessuwan.png")
        return deities[idx % len(deities)]
    if any(k in t for k in ("เงิน", "ทรัพย์", "โชค", "เหรียญ", "เลข", "จับปลา")):
        return "coins.png"
    if any(k in t for k in ("ไพ่", "ทาโรต์", "ยิปซี", "เลือกไพ่")):
        return "tarot-sun.png"
    if any(k in t for k in ("ความรัก", "เนื้อคู่", "เสน่ห์", "เมตตา")):
        return "lakshmi.png"
    if any(k in t for k in ("ฝัน", "งู")):
        return "dream-snake.png"
    if any(k in t for k in ("ฮวงจุ้ย", "โต๊ะ", "บัว", "พระ", "สงบ")):
        return "lotus.png"
    if any(k in t for k in ("ลูกแก้ว", "ฤกษ์", "พลัง")):
        return "crystal-ball.png"
    return HERO_ASSETS[idx % len(HERO_ASSETS)]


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
    p_top = pal["pill_top"]  # type: ignore[assignment]
    p_bot = pal["pill_bot"]  # type: ignore[assignment]
    p_glow = pal["pill_glow"]  # type: ignore[assignment]
    canvas = _load_celestial_bg(0, w, h, preferred_bg=str(pal["bg_file"]))
    font_bold = fonts_dir / "Kanit-Bold.ttf"
    f_bold = ImageFont.truetype(str(font_bold.resolve()), 44)
    f_bul = ImageFont.truetype(str((fonts_dir / "Kanit-Medium.ttf").resolve()), 27)
    f_meta = ImageFont.truetype(str((fonts_dir / "Kanit-Medium.ttf").resolve()), 24)

    # Top Slot-Themed Category Pill & Date Stamp
    _draw_blue_pill(canvas, w // 2, 86, post.category, font_bold, font_size=34, max_width=880, pad_x=42, pad_y=14, pill_top=p_top, pill_bot=p_bot, glow_color=p_glow)  # type: ignore[arg-type]
    today = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%d/%m/%Y")
    d = ImageDraw.Draw(canvas)
    top_date = f"ลิขิตฟ้า • {pal['label']} • {today}"
    _draw_outlined_text(d, ((w - f_meta.getlength(top_date)) / 2, 136), top_date, f_meta, fill=pal["head_fill"], stroke_width=5)  # type: ignore[arg-type]

    # Center Metallic Medallion + Sub-pill
    hero = _load_png(_pick_hero_for_text(post.title + post.category, 0))
    tone = "coral" if any(k in (post.title + post.summary) for k in _CAUTION_WORDS) else str(pal["tone"])
    _draw_medallion(canvas, w // 2, 365, 148, hero, tone=tone)
    sub_lbl = _medallion_sub_label(post.title, post.category, post.summary)
    _draw_blue_pill(canvas, w // 2, 515, sub_lbl, font_bold, font_size=28, max_width=520, pad_x=34, pad_y=10, border_w=2, pill_top=p_top, pill_bot=p_bot, glow_color=p_glow)  # type: ignore[arg-type]

    # Bold Slot-Themed Outlined Headline over starry sky
    d = ImageDraw.Draw(canvas)
    y = 575
    head_col = (251, 113, 133, 255) if tone == "coral" else pal["head_fill"]  # type: ignore[assignment]
    for line in _wrap_text(post.title, f_bold, w - 120, max_lines=2):
        _draw_outlined_text(d, ((w - f_bold.getlength(line)) / 2, y), line, f_bold, fill=head_col, stroke_width=8)  # type: ignore[arg-type]
        y += 58

    # Translucent Starlight Details Card over misty mountain base
    ctop = max(y + 18, 725)
    cbot = 1235
    glass = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glass)
    gd.rounded_rectangle([56, ctop, w - 56, cbot], radius=30, fill=pal["glass_bg"], outline=pal["glass_border"], width=2)  # type: ignore[arg-type]
    canvas = Image.alpha_composite(canvas, glass)
    d = ImageDraw.Draw(canvas)
    by = ctop + 32
    sum_lines = _wrap_text(post.summary, f_bul, w - 170, max_lines=2)
    for sl in sum_lines:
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


def synthesize_thai_voice(text: str, out_wav: Path) -> float:
    mp3_path = out_wav.with_suffix(".mp3")
    last_exc: Exception | None = None
    for attempt in range(1, 5):
        voice = VOICE_NAME if attempt <= 3 else "th-TH-NiwatNeural"
        try:
            async def _run() -> None:
                await edge_tts.Communicate(_clean_text(text), voice, rate="+0%").save(str(mp3_path))

            asyncio.run(asyncio.wait_for(_run(), timeout=15))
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

    beat_specs: list[dict[str, object]] = []
    aligned_wavs: list[Path] = []
    for idx, beat in enumerate(post.beats):
        wav = work_dir / f"beat_{idx:02d}.wav"
        dur = synthesize_thai_voice(beat.spoken_script, wav)
        n_f = max(fps, int(round((dur + (0.14 if idx < len(post.beats) - 1 else 0.38)) * fps)))
        env = _extract_env(wav, n_f, fps)
        pad_wav = work_dir / f"beat_aligned_{idx:02d}.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-af", f"apad=whole_dur={n_f / fps:.4f}", "-ar", "44100", "-ac", "2", str(pad_wav)], check=True)
        aligned_wavs.append(pad_wav)

        # Oversized celestial background themed per slot
        bg_oversized = _load_celestial_bg(idx, int(w * 1.06), int(h * 1.06), preferred_bg=str(pal["bg_file"])).convert("RGB")

        # Build crisp transparent infographic overlay for this beat
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        top_title = _clean_text(beat.tag) or _clean_text(post.category)
        _draw_blue_pill(overlay, w // 2, 130, top_title, font_bold, font_size=40, max_width=860, pad_x=48, pad_y=16, border_w=3, pill_top=p_top, pill_bot=p_bot, glow_color=p_glow)  # type: ignore[arg-type]

        d = ImageDraw.Draw(overlay)
        date_lbl = f"ลิขิตฟ้า • {pal['label']} • {today_str} ({idx + 1}/{len(post.beats)})"
        _draw_outlined_text(d, ((w - f_date.getlength(date_lbl)) / 2, 186), date_lbl, f_date, fill=(226, 232, 240, 235), stroke_width=5)

        hero_query = f"{beat.tag or ''} {beat.headline or ''} {beat.bullet or ''}"
        if idx == 0:
            hero_query = f"{hero_query} {post.title or ''}"
        hero = _load_png(_pick_hero_for_text(hero_query, idx))
        tone = "coral" if any(k in f"{beat.headline} {beat.bullet} {beat.tag}" for k in _CAUTION_WORDS) else str(pal["tone"])
        _draw_medallion(overlay, w // 2, 515, 190, hero, tone=tone)
        sub_lbl = _medallion_sub_label(beat.headline, beat.tag, post.category)
        _draw_blue_pill(overlay, w // 2, 705, sub_lbl, font_bold, font_size=32, max_width=540, pad_x=38, pad_y=11, border_w=3, pill_top=p_top, pill_bot=p_bot, glow_color=p_glow)  # type: ignore[arg-type]

        # Focal Slot-Themed Headline directly under medallion
        d = ImageDraw.Draw(overlay)
        hy = 785
        head_fill = (251, 113, 133, 255) if tone == "coral" else pal["head_fill"]  # type: ignore[assignment]
        for hl in _wrap_text(beat.headline or post.title, f_head, 920, max_lines=2):
            _draw_outlined_text(d, ((w - f_head.getlength(hl)) / 2, hy), hl, f_head, fill=head_fill, stroke_fill=(6, 10, 20, 255), stroke_width=9)  # type: ignore[arg-type]
            hy += 78

        # Actionable supporting pill beneath headline
        if beat.bullet:
            _draw_blue_pill(overlay, w // 2, max(hy + 44, 985), beat.bullet, font_bold, font_size=30, max_width=920, pad_x=40, pad_y=13, border_w=3, pill_top=p_top, pill_bot=p_bot, glow_color=p_glow)  # type: ignore[arg-type]

        ov_arr = np.asarray(overlay, dtype=np.uint8)
        ov_nz = np.where(ov_arr[:, :, 3].any(axis=1))[0]
        ov_y0, ov_y1 = (int(ov_nz[0]), int(ov_nz[-1]) + 1) if ov_nz.size else (0, 0)

        # Pre-render 1 or 2 burned-in subtitle overlays for mid-beat narration sync
        chunks = _split_subtitle_chunks(beat.spoken_script)
        sub_specs = []
        for ch in chunks:
            s_arr = np.asarray(_render_subtitle_overlay(ch, f_sub, w, h), dtype=np.uint8)
            s_nz = np.where(s_arr[:, :, 3].any(axis=1))[0]
            s_y0, s_y1 = (int(s_nz[0]), int(s_nz[-1]) + 1) if s_nz.size else (0, 0)
            sub_specs.append((s_arr[:, :, :3].astype(np.uint16), ((s_arr[:, :, 3:4].astype(np.uint16) * 256) // 255), s_y0, s_y1))

        beat_specs.append({
            "n_f": len(env),
            "bg": bg_oversized,
            "ov_rgb": ov_arr[:, :, :3].astype(np.uint16),
            "ov_a": (ov_arr[:, :, 3:4].astype(np.uint16) * 256) // 255,
            "ov_band": (ov_y0, ov_y1),
            "sub_specs": sub_specs,
        })

    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.resolve()}'" for p in aligned_wavs), encoding="utf-8")
    narration_wav = work_dir / "narration.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:a", "pcm_s16le", str(narration_wav)], check=True)
    with wave.open(str(narration_wav), "rb") as wf:
        total_dur = wf.getnframes() / float(wf.getframerate() or 44100)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
        "-i", str(narration_wav),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(output_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        global_idx = 0
        prev_tail_frame: np.ndarray | None = None
        for spec in beat_specs:
            n_f = int(spec["n_f"])
            bg_ov: Image.Image = spec["bg"]  # type: ignore[assignment]
            ov_rgb: np.ndarray = spec["ov_rgb"]  # type: ignore[assignment]
            ov_a: np.ndarray = spec["ov_a"]  # type: ignore[assignment]
            ov_y0, ov_y1 = spec["ov_band"]  # type: ignore[misc]
            sub_specs = spec["sub_specs"]  # type: ignore[assignment]

            last_frame = None
            for lf in range(n_f):
                prog = lf / max(1, n_f - 1)
                cur = _kb_crop(bg_ov, prog, w, h)
                _paint_twinkling_stars(cur, global_idx)

                if lf < 12:
                    t = 1.0 - (1.0 - (lf + 1) / 12.0) ** 3
                    dy = int(round(26 * (1.0 - t)))
                    fade_u16 = int(round(256 * t))
                else:
                    dy = int(round(5 * math.sin(global_idx * 0.08)))
                    fade_u16 = 256

                _blend_band(cur, ov_rgb, ov_a, ov_y0, ov_y1, dy=dy, fade_u16=fade_u16)

                sub_idx = min(len(sub_specs) - 1, int(prog * len(sub_specs)))
                s_rgb, s_a, s_y0, s_y1 = sub_specs[sub_idx]
                _blend_band(cur, s_rgb, s_a, s_y0, s_y1)

                if prev_tail_frame is not None and lf < fade_frames:
                    cf = int(round(256 * (lf + 1) / float(fade_frames)))
                    cur = ((prev_tail_frame.astype(np.uint16) * (256 - cf) + cur.astype(np.uint16) * cf) >> 8).astype(np.uint8)

                proc.stdin.write(cur.tobytes())
                last_frame = cur
                global_idx += 1
            prev_tail_frame = last_frame
        proc.stdin.close()
    finally:
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg encoding failed for Likhitfa reel")
    return output_path, total_dur
