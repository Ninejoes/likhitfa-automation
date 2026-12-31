"""Facebook Page publisher for Likhitfa (with 3-attempt Reel retry + graph-video fallback + Photo 5xx retry)."""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import requests

from engine.content_writer import LikhitfaPost, clean_cut

logger = logging.getLogger(__name__)
GRAPH_VERSION = "v27.0"


def _facebook_link(video, post, token, fallback="published"):
    """Read-only lookup after upload. Never retry publishing for a link error."""
    from urllib.parse import urljoin, urlsplit
    import re
    video, post = str(video or ""), str(post or "")
    ids = list(dict.fromkeys(x for x in (video, post) if re.fullmatch(r"[0-9]+(?:_[0-9]+)?", x)))
    if token and ids:
        for attempt in range(3):
            for obj in ids:
                try:
                    result = requests.get(
                        f"https://graph.facebook.com/{GRAPH_VERSION}/{obj}",
                        params={"fields": "permalink_url"},
                        headers={"Authorization": f"Bearer {token}"}, timeout=5,
                    )
                    link = result.json().get("permalink_url") if result.ok else None
                    if not link:
                        continue
                    url = urljoin("https://www.facebook.com/", link)
                    parsed = urlsplit(url)
                    if parsed.scheme == "https" and parsed.hostname in ("facebook.com", "www.facebook.com", "m.facebook.com") and parsed.path.strip("/"):
                        return url
                except (requests.RequestException, ValueError, TypeError, AttributeError):
                    logger.warning("Facebook permalink lookup unavailable")
            if attempt < 2:
                time.sleep(3)
    logger.warning("Facebook permalink unconfirmed, using fallback")
    if video.isdigit():
        return f"https://www.facebook.com/watch/?v={video}"
    if re.fullmatch(r"[0-9]+_[0-9]+", post):
        page, item = post.split("_")
        return f"https://www.facebook.com/{page}/posts/{item}"
    return fallback


def publish_fb_photo_post(image_path: Path, post: LikhitfaPost) -> str:
    page_id = os.environ.get("FB_PAGE_ID", "").strip()
    token = os.environ.get("FB_PAGE_TOKEN", "").strip()
    if not (page_id and token):
        return "skipped"

    r = None
    for attempt in range(1, 4):
        with image_path.open("rb") as fh:
            r = requests.post(
                f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/photos",
                data={"caption": post.caption, "published": "true", "access_token": token},
                files={"source": (image_path.name, fh, "image/png")},
                timeout=60,
            )
        if r.ok or r.status_code < 500 or attempt >= 3:
            break
        logger.warning("FB Photo Post HTTP %s; retrying in %ds...", r.status_code, 10 * attempt)
        time.sleep(10 * attempt)
    if not r.ok:
        raise RuntimeError(f"FB Photo Post failed ({r.status_code}): {r.text[:300]}")
    pid = r.json().get("post_id") or r.json().get("id") or ""
    return f"https://www.facebook.com/{pid}" if pid else "published"


def publish_fb_reel(video_path: Path, post: LikhitfaPost) -> str:
    page_id = os.environ.get("FB_PAGE_ID", "").strip()
    token = os.environ.get("FB_PAGE_TOKEN", "").strip()
    if not (page_id and token):
        return "skipped"

    start_url = f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/video_reels"
    vbytes = video_path.read_bytes()
    raw_pid = vid = None
    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            sr = requests.post(start_url, data={"upload_phase": "START", "access_token": token}, timeout=30)
            if not sr.ok:
                raise RuntimeError(f"FB Reel START failed ({sr.status_code}): {sr.text[:300]}")
            sd = sr.json()
            vid, up_url = sd.get("video_id"), sd.get("upload_url")
            ur = requests.post(
                up_url,
                headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(vbytes)), "Content-Type": "application/octet-stream"},
                data=vbytes,
                timeout=300,
            )
            if not ur.ok:
                raise RuntimeError(f"FB Reel upload failed ({ur.status_code}): {ur.text[:300]}")
            fin = {"upload_phase": "FINISH", "video_id": vid, "video_state": "PUBLISHED", "title": clean_cut(post.title, 60), "description": post.caption, "access_token": token}
            fr = requests.post(start_url, data=fin, timeout=30)
            if not fr.ok and "1363143" in fr.text:
                fin.pop("title", None)
                fr = requests.post(start_url, data=fin, timeout=30)
            if not fr.ok:
                raise RuntimeError(f"FB Reel FINISH failed ({fr.status_code}): {fr.text[:300]}")
            raw_pid = fr.json().get("post_id") or fr.json().get("video_id")
            last_err = None
            break
        except Exception as exc:
            last_err = exc
            if "190" in str(exc) or attempt >= 3:
                break
            wait_s = 12 * attempt
            logger.warning("FB Reel attempt %d/3 failed (%s); retrying in %ds...", attempt, exc, wait_s)
            time.sleep(wait_s)

    if last_err is not None:
        logger.warning("FB Reel failed after 3 attempts (%s); falling back to /{page_id}/videos...", last_err)
        vr = None
        for host in ("graph-video.facebook.com", "graph.facebook.com"):
            with video_path.open("rb") as fh:
                vr = requests.post(
                    f"https://{host}/{GRAPH_VERSION}/{page_id}/videos",
                    data={"description": post.caption, "title": clean_cut(post.title, 60), "published": "true", "access_token": token},
                    files={"source": (video_path.name, fh, "video/mp4")},
                    timeout=300,
                )
            if vr.ok:
                break
            logger.warning("Fallback /{page_id}/videos on %s failed (%s): %s", host, vr.status_code, vr.text[:250])
        if not (vr and vr.ok):
            raise RuntimeError(f"{last_err} | fallback={vr.status_code if vr else 'none'}: {vr.text[:200] if vr else ''}")
        raw_pid = vr.json().get("id")
        vid = raw_pid

    return _facebook_link(vid, raw_pid, token)
