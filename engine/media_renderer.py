"""Likhitfa Editorial Mystic Photo Card (1080x1350) & Khidhaikhum-style 30fps Reel (1080x1920) with Female Voice."""
from __future__ import annotations

import asyncio
import math
import subprocess
import wave
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from engine.content_writer import LikhitfaPost

VOICE_NAME = "th-TH-PremwadeeNeural"  # Warm Thai female narrator
HERO_ASSETS = ("zodiac-wheel.png", "coins.png", "tarot-sun.png", "crystal-ball.png", "dream-snake.png", "lotus.png")


def _png_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "assets" / "brand" / "png"


def _load_png(name: str) -> Image.Image | None:
    for p in (_png_dir() / name, Path(__file__).resolve().parent.parent / "assets" / "brand" / "deities" / name):
        if p.exists():
            return Image.open(p).convert("RGBA")
    return None


def _paste_contain(canvas: Image.Image, img: Image.Image, box: tuple[int, int, int, int]) -> None:
    x0, y0, x1, y1 = box
    mw, mh = max(1, x1 - x0), max(1, y1 - y0)
    im = img.copy()
    im.thumbnail((mw, mh), Image.Resampling.LANCZOS)
    canvas.alpha_composite(im, (x0 + (mw - im.width) // 2, y0 + (mh - im.height) // 2))


def _pick_hero_for_text(text: str, idx: int) -> str:
    t = text or ""
    if any(k in t for k in ("พิฆเนศ", "คเณศ")):
        return "ganesha.png"
    if any(k in t for k in ("ลักษมี", "ความรัก", "เมตตา")):
        return "lakshmi.png"
    if any(k in t for k in ("เวสสุวรรณ", "คุ้มครอง", "ปู่เวส")):
        return "wessuwan.png"
    if any(k in t for k in ("พญานาค", "นาคราช")):
        return "dream-snake.png"
    if any(k in t for k in ("บทสวด", "อวยพร", "ขอพร", "สาธุ")):
        deities = ("ganesha.png", "lakshmi.png", "wessuwan.png")
        return deities[idx % len(deities)]
    if any(k in t for k in ("ฝัน", "งู")):
        return "dream-snake.png"
    if any(k in t for k in ("ไพ่", "ทาโรต์", "ยิปซี", "เลือกไพ่")):
        return "tarot-sun.png"
    if any(k in t for k in ("เงิน", "ทรัพย์", "โชค", "เหรียญ", "เลข")):
        return "coins.png"
    if any(k in t for k in ("ฮวงจุ้ย", "โต๊ะ", "บัว", "พระ", "สงบ")):
        return "lotus.png"
    if any(k in t for k in ("ลูกแก้ว", "ฤกษ์", "พลัง")):
        return "crystal-ball.png"
    return HERO_ASSETS[idx % len(HERO_ASSETS)]


def _wrap_text(text: str, font: ImageFont.FreeTypeFont, max_w: int, max_lines: int = 3) -> list[str]:
    raw = " ".join((text or "").split())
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


def _draw_mystic_bg(w: int, h: int) -> Image.Image:
    bg_img = _load_png("background-vertical.png")
    if bg_img is not None:
        return bg_img.resize((w, h), Image.Resampling.LANCZOS)
    return Image.new("RGBA", (w, h), (28, 22, 54, 255))


def _draw_corner_brackets(d: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, color: tuple[int, int, int, int], arm: int = 90) -> None:
    d.line([(x0, y0 + arm), (x0, y0), (x0 + arm, y0)], fill=color, width=3)
    d.line([(x1 - arm, y0), (x1, y0), (x1, y0 + arm)], fill=color, width=3)
    d.line([(x0, y1 - arm), (x0, y1), (x0 + arm, y1)], fill=color, width=3)
    d.line([(x1 - arm, y1), (x1, y1), (x1, y1 - arm)], fill=color, width=3)


def render_likhitfa_photo_card(*, post: LikhitfaPost, fonts_dir: Path, output_path: Path) -> Path:
    w, h = 1080, 1350
    canvas = _draw_mystic_bg(w, h)
    d = ImageDraw.Draw(canvas)
    f_bold = ImageFont.truetype(str((fonts_dir / "Kanit-Bold.ttf").resolve()), 46)
    f_tag = ImageFont.truetype(str((fonts_dir / "Kanit-Bold.ttf").resolve()), 26)
    f_sum = ImageFont.truetype(str((fonts_dir / "Kanit-Medium.ttf").resolve()), 27)
    f_bul = ImageFont.truetype(str((fonts_dir / "Kanit-Medium.ttf").resolve()), 26)
    f_meta = ImageFont.truetype(str((fonts_dir / "Kanit-Medium.ttf").resolve()), 22)

    pw = int(f_tag.getlength(post.category)) + 48
    d.rounded_rectangle([56, 52, 56 + pw, 104], radius=26, fill=(229, 193, 108, 255))
    d.text((80, 60), post.category, font=f_tag, fill=(28, 22, 54, 255))

    today = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%d/%m/%Y")
    top_r = f"LIKHITFA • {today}"
    d.text((w - 56 - f_meta.getlength(top_r), 64), top_r, font=f_meta, fill=(229, 193, 108, 255))

    y = 140
    for line in _wrap_text(post.title, f_bold, w - 112, max_lines=3):
        d.text((56, y), line, font=f_bold, fill=(229, 193, 108, 255))
        y += 60

    y += 10
    for line in _wrap_text(post.summary, f_sum, w - 112, max_lines=2):
        d.text((56, y), line, font=f_sum, fill=(226, 220, 240, 255))
        y += 38

    # Cream hero showcase box (matching likhitfa_vector_v2)
    ctop = max(y + 20, 390)
    cbot = 820
    d.rounded_rectangle([56, ctop, w - 56, cbot], radius=34, fill=(248, 241, 222, 255))
    _draw_corner_brackets(d, 86, ctop + 26, w - 86, cbot - 26, (120, 96, 152, 200), arm=80)
    hero = _load_png(_pick_hero_for_text(post.title + post.category, 0))
    if hero is not None:
        _paste_contain(canvas, hero, (220, ctop + 36, w - 220, cbot - 36))

    # Bottom bullets box + Oracle presenter
    d = ImageDraw.Draw(canvas)
    btop, bbot = 850, 1220
    d.rounded_rectangle([56, btop, w - 56, bbot], radius=28, fill=(46, 37, 78, 235), outline=(145, 124, 182, 160), width=2)
    by = btop + 32
    for b in post.bullets[:3]:
        for bl in _wrap_text(f"• {b}", f_bul, w - 330, max_lines=2):
            if by + 34 < bbot - 18:
                d.text((88, by), bl, font=f_bul, fill=(248, 250, 252, 255))
                by += 36
        by += 14

    oracle = _load_png("oracle-presenter.png")
    if oracle is not None:
        _paste_contain(canvas, oracle, (w - 300, 960, w - 36, 1300))

    d = ImageDraw.Draw(canvas)
    d.text((56, h - 78), "เรื่องความเชื่อ • เพื่อความบันเทิง", font=f_meta, fill=(185, 174, 212, 255))
    d.text((56, h - 48), "likhitfa.online", font=f_tag, fill=(229, 193, 108, 255))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(output_path, "PNG", optimize=True)
    return output_path


def synthesize_thai_voice(text: str, out_wav: Path) -> float:
    import time
    mp3_path = out_wav.with_suffix(".mp3")
    last_exc: Exception | None = None
    for attempt in range(1, 5):
        voice = VOICE_NAME if attempt <= 3 else "th-TH-NiwatNeural"
        try:
            async def _run() -> None:
                await edge_tts.Communicate(text, voice, rate="+4%").save(str(mp3_path))

            asyncio.run(_run())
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


def _waveform_strip(level: float, frame_idx: int, width: int = 240, height: int = 40) -> np.ndarray:
    strip = np.zeros((height, width, 3), dtype=np.uint8)
    strip[:, :] = (46, 37, 78)
    cy = height // 2
    for b in range(16):
        amp = max(4, int((0.25 + 0.75 * max(0.15, level)) * (height // 2 - 4) * (0.55 + 0.45 * math.sin(frame_idx * 0.35 + b * 0.7))))
        x0 = b * 14 + 6
        strip[max(0, cy - amp) : min(height, cy + amp), x0 : x0 + 8] = (229, 193, 108)
    return strip


def render_likhitfa_reel(*, post: LikhitfaPost, fonts_dir: Path, work_dir: Path, output_path: Path) -> tuple[Path, float]:
    w, h, fps, fade_frames = 1080, 1920, 30, 9
    f_brand = ImageFont.truetype(str((fonts_dir / "Kanit-Bold.ttf").resolve()), 38)
    f_tag = ImageFont.truetype(str((fonts_dir / "Kanit-Bold.ttf").resolve()), 26)
    f_hook = ImageFont.truetype(str((fonts_dir / "Kanit-Bold.ttf").resolve()), 58)
    f_sub = ImageFont.truetype(str((fonts_dir / "Kanit-Medium.ttf").resolve()), 33)
    f_msg = ImageFont.truetype(str((fonts_dir / "Kanit-Bold.ttf").resolve()), 36)
    f_meta = ImageFont.truetype(str((fonts_dir / "Kanit-Medium.ttf").resolve()), 24)

    oracle = _load_png("oracle-presenter.png")
    beat_arrays, beat_envs, aligned_wavs = [], [], []
    for idx, beat in enumerate(post.beats):
        wav = work_dir / f"beat_{idx:02d}.wav"
        dur = synthesize_thai_voice(beat.spoken_script, wav)
        n_f = max(fps, int(round((dur + (0.12 if idx < len(post.beats) - 1 else 0.35)) * fps)))
        beat_envs.append(_extract_env(wav, n_f, fps))
        pad_wav = work_dir / f"beat_aligned_{idx:02d}.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-af", f"apad=whole_dur={n_f / fps:.4f}", "-ar", "44100", "-ac", "2", str(pad_wav)], check=True)
        aligned_wavs.append(pad_wav)

        canvas = _draw_mystic_bg(w, h)
        d = ImageDraw.Draw(canvas)

        # Top header bar + gold corners matching likhitfa_vector_v2
        d.line([(56, 165), (56, 70), (225, 70)], fill=(229, 193, 108, 200), width=3)
        d.line([(w - 225, 70), (w - 56, 70), (w - 56, 165)], fill=(229, 193, 108, 200), width=3)
        d.text((134, 88), "ลิขิตฟ้า", font=f_brand, fill=(255, 255, 255, 255))
        today_str = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%d/%m/%Y")
        step_lbl = f"{today_str} • 0{idx + 1}"
        d.text((w - 86 - f_meta.getlength(step_lbl), 96), step_lbl, font=f_meta, fill=(229, 193, 108, 255))

        # Gold category pill
        tw = int(f_tag.getlength(beat.tag)) + 52
        d.rounded_rectangle([68, 200, 68 + tw, 254], radius=27, fill=(229, 193, 108, 255))
        d.text((94, 208), beat.tag, font=f_tag, fill=(28, 22, 54, 255))

        # Bold Headline + subtitle (Khidhaikhum editorial hierarchy)
        hy = 285
        for hl in _wrap_text(beat.headline or post.title, f_hook, 944, max_lines=2):
            d.text((68, hy), hl, font=f_hook, fill=(229, 193, 108, 255))
            hy += 74
        sy = max(hy + 12, 460)
        for bl in _wrap_text(beat.bullet or post.summary, f_sub, 944, max_lines=2):
            d.text((68, sy), bl, font=f_sub, fill=(214, 208, 234, 255))
            sy += 44

        # Cream Hero Card in center with vector illustration
        d.rounded_rectangle([68, 590, w - 68, 1300], radius=44, fill=(248, 241, 222, 255))
        _draw_corner_brackets(d, 104, 626, w - 104, 1264, (132, 108, 166, 200), arm=110)
        hero = _load_png(_pick_hero_for_text((beat.headline or "") + (beat.spoken_script or ""), idx))
        if hero is not None:
            _paste_contain(canvas, hero, (200, 660, w - 200, 1230))

        # Bottom mystic message box with narration subtitle
        d = ImageDraw.Draw(canvas)
        d.rounded_rectangle([68, 1345, w - 68, 1625], radius=34, fill=(46, 37, 78, 235), outline=(145, 124, 182, 160), width=2)
        badge_txt = f"ช่วงที่ {idx + 1} / {len(post.beats)}"
        bw = int(f_meta.getlength(badge_txt)) + 44
        d.rounded_rectangle([104, 1378, 104 + bw, 1424], radius=23, fill=(138, 194, 174, 255))
        d.text((126, 1384), badge_txt, font=f_meta, fill=(28, 22, 54, 255))

        cy = 1445
        for sline in _wrap_text(beat.spoken_script, f_msg, 868, max_lines=3):
            d.text((104, cy), sline, font=f_msg, fill=(255, 255, 255, 255))
            cy += 50

        # Footer & Oracle Presenter character
        d.line([(56, 1675), (56, 1850), (225, 1850)], fill=(229, 193, 108, 200), width=3)
        d.line([(w - 225, 1850), (w - 56, 1850), (w - 56, 1675)], fill=(229, 193, 108, 200), width=3)
        d.text((84, 1705), "เรื่องความเชื่อ • เพื่อความบันเทิง", font=f_meta, fill=(185, 174, 212, 255))
        d.text((84, 1752), "likhitfa.online", font=f_brand, fill=(229, 193, 108, 255))
        if oracle is not None:
            _paste_contain(canvas, oracle, (w - 310, 1605, w - 50, 1850))

        beat_arrays.append(np.asarray(canvas.convert("RGB"), dtype=np.uint8))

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
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(output_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        global_idx = 0
        for b_idx, (arr, env) in enumerate(zip(beat_arrays, beat_envs)):
            prev_arr = beat_arrays[b_idx - 1] if b_idx > 0 else None
            for lf in range(len(env)):
                if prev_arr is not None and lf < fade_frames:
                    alpha = (lf + 1) / float(fade_frames)
                    frame = np.clip(prev_arr * (1.0 - alpha) + arr * alpha, 0, 255).astype(np.uint8)
                else:
                    frame = arr.copy()
                frame[1380 : 1380 + 40, w - 340 : w - 100] = _waveform_strip(float(env[lf]), global_idx)
                proc.stdin.write(frame.tobytes())
                global_idx += 1
        proc.stdin.close()
    finally:
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg encoding failed for Likhitfa reel")
    return output_path, total_dur
