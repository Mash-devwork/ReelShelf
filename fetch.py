"""Get the video file for a post.

A file you put in videos/ named after the post code always wins. Automatic
download is optional: it uses no login or cookies, and Instagram's terms do not
allow automated collection.
"""
from pathlib import Path

VIDEO_TYPES = {".mp4", ".mov", ".webm", ".mkv"}
VIDEO_DIR = Path("videos")


class Blocked(Exception):
    """Instagram is refusing anonymous requests. Stop and try again much later."""


def local_video(code):
    if VIDEO_DIR.exists():
        for path in VIDEO_DIR.iterdir():
            if path.stem == code and path.suffix.lower() in VIDEO_TYPES:
                return path
    return None


def download(url, code):
    """Returns (path or None, caption, username)."""
    import yt_dlp

    VIDEO_DIR.mkdir(exist_ok=True)
    options = {
        "outtmpl": str(VIDEO_DIR / f"{code}.%(ext)s"),
        "format": "b[height<=720]/b",  # one file with sound, no ffmpeg needed
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "max_filesize": 200 * 1024 * 1024,
    }
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
    except yt_dlp.utils.DownloadError as error:
        message = str(error).lower()
        if any(s in message for s in ("rate-limit", "login required", "429", "login page")):
            raise Blocked(str(error)) from error
        return None, "", ""  # deleted, private or a photo post
    return local_video(code), info.get("description") or "", info.get("channel") or ""
