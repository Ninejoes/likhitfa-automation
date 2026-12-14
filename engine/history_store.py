"""History & 30-day anti-duplicate store for Likhitfa Automation."""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

DEFAULT_HISTORY_PATH = Path(__file__).resolve().parent.parent / "history" / "posted_items.json"
DEFAULT_REPLIED_PATH = Path(__file__).resolve().parent.parent / "history" / "replied_comments.json"


def load_posted_titles(history_path: Path | None = None, days: int = 30) -> list[str]:
    path = history_path or DEFAULT_HISTORY_PATH
    titles: list[str] = []
    cutoff = datetime.now(ZoneInfo("Asia/Bangkok")).timestamp() - days * 86400
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            for row in data.get("posted", []):
                if not isinstance(row, dict) or not row.get("title"):
                    continue
                pub = str(row.get("published_at") or "").strip()
                if pub:
                    try:
                        if datetime.fromisoformat(pub).timestamp() < cutoff:
                            continue
                    except Exception:
                        pass
                titles.append(str(row["title"]))
        except Exception:
            pass
    page_id = os.environ.get("FB_PAGE_ID", "").strip()
    token = os.environ.get("FB_PAGE_TOKEN", "").strip()
    if page_id and token:
        try:
            r = requests.get(
                f"https://graph.facebook.com/v27.0/{page_id}/posts",
                params={"fields": "message", "limit": 15, "access_token": token},
                timeout=10,
            )
            if r.ok:
                for row in r.json().get("data", []):
                    msg = str(row.get("message") or "").splitlines()[0].strip()
                    if msg:
                        titles.append(msg)
        except Exception:
            pass
    return titles


def record_posted_item(title: str, mode: str, fb_url: str, history_path: Path | None = None) -> None:
    path = history_path or DEFAULT_HISTORY_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"posted": []}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {"posted": []}
    data.setdefault("posted", []).append(
        {
            "title": title,
            "mode": mode,
            "facebook": fb_url,
            "published_at": datetime.now(ZoneInfo("Asia/Bangkok")).isoformat(),
        }
    )
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_replied_comments(replied_path: Path | None = None) -> dict[str, dict[str, str]]:
    path = replied_path or DEFAULT_REPLIED_PATH
    if path.is_file():
        try:
            return dict(json.loads(path.read_text(encoding="utf-8")).get("replied", {}))
        except Exception:
            pass
    return {}


def save_replied_comments(replied: dict[str, dict[str, str]], replied_path: Path | None = None) -> None:
    path = replied_path or DEFAULT_REPLIED_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"replied": replied}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
