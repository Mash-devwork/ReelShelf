"""One file that holds the whole library: categories, sorting, descriptions and ticks."""
import csv
import io
import json
import re

from store import FIELDS

STATUSES = {"new", "watched", "caption only", "no content", "failed"}


def make(posts, categories_text):
    data = {"app": "reelshelf", "version": 1, "categories": categories_text, "posts": posts}
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def read(raw):
    """Returns (posts, categories_text), or None if this is not a Reelshelf backup."""
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or data.get("app") != "reelshelf":
        return None
    posts = []
    for item in data.get("posts") or []:
        if not isinstance(item, dict):
            continue
        post = {f: item[f] if isinstance(item.get(f), str) else "" for f in FIELDS}
        # links are shown as buttons, so only real Instagram post links get through
        if not (re.fullmatch(r"[\w-]+", post["code"])
                and post["url"].startswith("https://www.instagram.com/")):
            continue
        try:
            if not isinstance(json.loads(post["collections"] or "[]"), list):
                post["collections"] = ""
        except json.JSONDecodeError:
            post["collections"] = ""
        if post["status"] not in STATUSES:
            post["status"] = "new"
        posts.append(post)
    text = data.get("categories")
    return posts, text if isinstance(text, str) else ""


def to_csv(posts):
    out = io.StringIO()
    columns = ["done", "category", "description", "username", "url", "tags", "saved_at", "collections"]
    writer = csv.DictWriter(out, columns, extrasaction="ignore")
    writer.writeheader()
    for post in posts:
        # a leading = + - @ would be run as a formula by spreadsheet programs
        writer.writerow({k: "'" + v if (v := post.get(k) or "").startswith(("=", "+", "-", "@")) else v
                         for k in columns})
    return out.getvalue().encode("utf-8-sig")
