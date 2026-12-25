"""Read an Instagram export (ZIP or JSON files) into a list of saved posts.

Instagram has used more than one JSON layout, so this walks the whole tree
instead of expecting fixed keys.
"""
import io
import json
import re
import zipfile
from datetime import datetime, timezone

POST_URL = re.compile(r"instagram\.com/(?:[\w.]+/)?(p|reel|reels|tv)/([\w-]+)")


def fix_text(s):
    """Meta exports often store UTF-8 as Latin-1, which breaks emoji and accents."""
    if not isinstance(s, str):
        return ""
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def _walk(node):
    yield node
    children = node.values() if isinstance(node, dict) else node if isinstance(node, list) else []
    for child in children:
        yield from _walk(child)


def _urls(node):
    """Every Instagram post URL under this node, as (kind, shortcode)."""
    found = []
    for n in _walk(node):
        if isinstance(n, str):
            m = POST_URL.search(n)
            if m:
                kind = "reel" if m.group(1).startswith("reel") else m.group(1)
                found.append((kind, m.group(2)))
    return list(dict.fromkeys(found))


def _labelled(node, label):
    """First value stored under a label, in either layout."""
    for n in _walk(node):
        if not isinstance(n, dict):
            continue
        if n.get("label") == label and n.get("value"):
            return fix_text(n["value"])
        data = n.get("string_map_data")
        if isinstance(data, dict) and isinstance(data.get(label), dict) and data[label].get("value"):
            return fix_text(data[label]["value"])
    return ""


def _owner(entry):
    for n in _walk(entry):
        if isinstance(n, dict) and n.get("title") == "Owner":
            return _labelled(n, "Username") or _labelled(n, "Name")
    title = entry.get("title")
    return fix_text(title) if title and title != "Collection" else ""


def _saved_at(entry):
    for n in _walk(entry):
        if isinstance(n, dict) and isinstance(n.get("timestamp"), (int, float)) and n["timestamp"] > 0:
            return datetime.fromtimestamp(n["timestamp"], tz=timezone.utc).strftime("%Y-%m-%d")
    return ""


def _entries(data):
    """The list of records inside a file, whatever the wrapper key is called."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list):
                return value
        return [data]
    return []


def _parse_saved(data, posts):
    for entry in _entries(data):
        if not isinstance(entry, dict):
            continue
        for kind, code in _urls(entry)[:1]:
            post = posts.setdefault(code, _blank(kind, code))
            post["username"] = post["username"] or _owner(entry)
            post["caption"] = post["caption"] or _labelled(entry, "Caption")
            post["saved_at"] = post["saved_at"] or _saved_at(entry)


def _parse_collections(data, posts):
    current = ""
    for entry in _entries(data):
        if not isinstance(entry, dict):
            continue
        urls = _urls(entry)
        name = _labelled(entry, "Name")
        if not urls:  # older layout: a header row, followed by its posts
            current = name or current
            continue
        is_item_row = len(urls) == 1 and "string_map_data" in entry
        collection = current if is_item_row else name or fix_text(entry.get("title", "")) or current
        for kind, code in urls:
            post = posts.setdefault(code, _blank(kind, code))
            if collection and collection not in post["collections"]:
                post["collections"].append(collection)


def _blank(kind, code):
    return {"code": code, "url": f"https://www.instagram.com/{kind}/{code}/", "kind": kind,
            "username": "", "caption": "", "saved_at": "", "collections": []}


def parse_export(files):
    """files: list of (filename, bytes). Returns (posts, warnings)."""
    documents, warnings = [], []
    for name, raw in files:
        if name.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for member in z.namelist():
                    base = member.rsplit("/", 1)[-1].lower()
                    if base.startswith("saved") and base.endswith(".json"):
                        documents.append((base, z.read(member)))
        else:
            documents.append((name.rsplit("/", 1)[-1].lower(), raw))

    if not documents:
        warnings.append("No saved_*.json found. Ask Instagram for JSON, not HTML, with Saved ticked.")

    posts = {}
    # posts first, so collection rows only add collection names to them
    for name, raw in sorted(documents, key=lambda d: "collection" in d[0]):
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            warnings.append(f"Could not read {name}: it is not valid JSON.")
            continue
        (_parse_collections if "collection" in name else _parse_saved)(data, posts)

    if documents and not posts:
        warnings.append("The files were read but no post links were found in them.")
    return list(posts.values()), warnings
