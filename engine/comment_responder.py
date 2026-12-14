"""Facebook comment auto-responder for Likhitfa Page (Anti-Spam)."""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from engine.history_store import load_replied_comments, save_replied_comments

logger = logging.getLogger(__name__)
GRAPH_VERSION = "v27.0"
GEMINI_MODELS = ("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-pro-preview")
_SPAM_RE = re.compile(r"(http|line\.me|bit\.ly|slot|casino|บาคาร่า|เว็บพนัน|เงินกู้|คลิกลิงก์)", re.IGNORECASE)


def _generate_reply(comment_text: str, api_key: str) -> str:
    if api_key:
        for model in GEMINI_MODELS:
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                    json={
                        "systemInstruction": {"parts": [{"text": "คุณคือแอดมินเพจ 'ลิขิตฟ้า' ตอบคอมเมนต์ลูกเพจอย่างสุภาพ อบอุ่น ส่งพลังบวก สั้นกระชับ 1-2 ประโยค ห้ามใส่ลิงก์หรือสัญญาเรื่องดวงเกินจริง"}]},
                        "contents": [{"role": "user", "parts": [{"text": f"คอมเมนต์: {comment_text}"}]}],
                        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 200},
                    },
                    timeout=15,
                )
                if r.ok:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                    if txt:
                        return txt
            except Exception:
                continue
    return "ขอบคุณที่แวะมารับพลังดีๆ กับลิขิตฟ้านะครับ ขอให้วันนี้ราบรื่นและสมหวังครับ ✨"


def process_pending_comments(*, replied_path: Path | None = None, dry_run: bool = False) -> dict[str, object]:
    page_id = os.environ.get("FB_PAGE_ID", "").strip()
    token = os.environ.get("FB_PAGE_TOKEN", "").strip()
    if not (page_id and token):
        return {"status": "skipped", "replied": 0}

    replied = load_replied_comments(replied_path)
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    r = requests.get(
        f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/posts",
        params={"fields": "id,comments{id,message,from{id,name}}", "limit": 8, "access_token": token},
        timeout=20,
    )
    if not r.ok:
        raise RuntimeError(f"FB comments fetch failed ({r.status_code}): {r.text[:250]}")

    sent = 0
    for post in r.json().get("data", []):
        for c in (post.get("comments") or {}).get("data", []):
            cid = str(c.get("id") or "")
            msg = str(c.get("message") or "").strip()
            uid = str((c.get("from") or {}).get("id") or "")
            if not cid or not msg or uid == page_id or cid in replied or _SPAM_RE.search(msg):
                continue
            reply = _generate_reply(msg, api_key)
            if not dry_run:
                rr = requests.post(
                    f"https://graph.facebook.com/{GRAPH_VERSION}/{cid}/comments",
                    data={"message": reply, "access_token": token},
                    timeout=15,
                )
                if not rr.ok:
                    continue
            replied[cid] = {"reply": reply, "at": datetime.now(ZoneInfo("Asia/Bangkok")).isoformat()}
            sent += 1
            if sent >= 5:
                break
        if sent >= 5:
            break

    if not dry_run and sent:
        save_replied_comments(replied, replied_path)
    return {"status": "ok", "replied": sent}
