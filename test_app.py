"""Offline checks with made-up data. No Instagram or Google calls.  Run: python test_app.py"""
import io
import json
import sqlite3
import os
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

from google.genai import types

import fetch
import pipeline
from analyze import Analyzer, parse_categories
from parser import parse_export
from store import Store

NEW_LAYOUT = [{"timestamp": 1788756559, "media": [], "label_values": [
    {"label": "URL", "value": "https://www.instagram.com/reel/NEW111/"},
    {"label": "Caption", "value": "Fully funded masters ð\u009f\u008e\u0093"},
    {"title": "Owner", "dict": [{"dict": [{"label": "Username", "value": "study.page"}]}]}]}]
OLD_LAYOUT = {"saved_saved_media": [{"title": "some.editor", "string_map_data": {
    "Saved on": {"href": "https://www.instagram.com/reel/OLD222/", "timestamp": 1760140800}}}]}
COLLECTIONS = {"saved_saved_collections": [
    {"title": "Collection", "string_map_data": {"Name": {"value": "Transitions"}}},
    {"string_map_data": {"Name": {"href": "https://www.instagram.com/reel/OLD222/", "value": "some.editor"}}}]}


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in files.items():
            z.writestr(f"your_instagram_activity/saved/{name}", json.dumps(data))
    return buffer.getvalue()


class FakeClient:
    def __init__(self):
        self.prompts, self.deleted = [], []
        self.models = SimpleNamespace(generate_content=self.generate)
        self.files = SimpleNamespace(
            upload=lambda file: SimpleNamespace(name="files/1", state=types.FileState.PROCESSING),
            get=lambda name: SimpleNamespace(name=name, state=types.FileState.ACTIVE),
            delete=lambda name: self.deleted.append(name))

    def generate(self, model, contents, config):
        self.prompts.append(contents)
        return SimpleNamespace(text=json.dumps({"category": "Tech", "description": "A tip.", "tags": ["a"]}))


def main():
    posts, warnings = parse_export([("export.zip", make_zip(
        {"saved_posts.json": NEW_LAYOUT, "saved_collections.json": COLLECTIONS}))])
    by_code = {p["code"]: p for p in posts}
    assert not warnings and set(by_code) == {"NEW111", "OLD222"}
    assert by_code["NEW111"]["username"] == "study.page"
    assert by_code["NEW111"]["caption"] == "Fully funded masters \U0001F393"
    assert by_code["OLD222"]["collections"] == ["Transitions"]

    old, _ = parse_export([("saved_posts.json", json.dumps(OLD_LAYOUT).encode())])
    assert old[0]["username"] == "some.editor" and old[0]["saved_at"] == "2025-10-11"

    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        store = Store("t.db")
        assert store.add(posts) == 2 and store.add(posts) == 0
        client = FakeClient()
        analyzer = Analyzer("x", client=client, sleep=lambda s: None)
        categories = parse_categories("Tech: tools\nScholarships")

        pipeline.run(store, analyzer, categories, 10, sleep=lambda s: None)
        state = {p["code"]: p["status"] for p in store.all()}
        assert state == {"NEW111": "caption only", "OLD222": "no content"}, state

        Path("videos").mkdir()
        Path("videos/OLD222.mp4").write_bytes(b"fake")
        pipeline.run(store, analyzer, categories, 10, sleep=lambda s: None)
        state = {p["code"]: p["status"] for p in store.all()}
        assert state["OLD222"] == "watched" and client.deleted == ["files/1"], state
        assert Path("videos/OLD222.mp4").exists(), "your own files must never be deleted"

        def blocked(url, code):
            raise fetch.Blocked("rate-limit")

        real, fetch.download = fetch.download, blocked
        message = pipeline.run(store, analyzer, categories, 10, auto_download=True, sleep=lambda s: None)
        fetch.download = real
        assert "refused" in message, message
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        store = Store("b.db")
        many = [{"code": f"C{i}", "url": "u", "kind": "reel", "username": "n", "caption": "" if i == 0 else "text",
                 "saved_at": "2026-01-01", "collections": []} for i in range(101)]
        assert store.add(many) == 101

        class Batch:
            calls = 0

            def describe_batch(self, posts, categories):
                Batch.calls += 1
                return {p["code"]: {"category": "Tech", "description": "d", "tags": []} for p in posts}

        pipeline.sort_captions(store, Batch(), {"Tech": ""}, 1000, codes={"C2", "C3"}, sleep=lambda s: None)
        assert sum(p["status"] == "caption only" for p in store.all()) == 2
        Batch.calls = 0
        pipeline.sort_captions(store, Batch(), {"Tech": ""}, 1000, sleep=lambda s: None)
        status = [p["status"] for p in store.all()]
        assert Batch.calls == 3 and status.count("caption only") == 100 and status.count("no content") == 1
        analyzer = Analyzer("x", client=FakeClient(), sleep=lambda s: None)
        pipeline.run(store, analyzer, {"Tech": ""}, 5, codes={"C1"}, sleep=lambda s: None)
        assert analyzer.client.prompts == [], "no video, so no second request"
    print("All checks passed.")


if __name__ == "__main__":
    main()


def test_backup():
    import backup

    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        old = sqlite3.connect("old.db")  # a library made before ticks existed
        old.execute("CREATE TABLE posts (code TEXT PRIMARY KEY, url TEXT DEFAULT '', category TEXT DEFAULT '')")
        old.execute("INSERT INTO posts VALUES ('A1', 'https://www.instagram.com/reel/A1/', 'Tech')")
        old.commit()
        old.close()
        store = Store("old.db")
        assert store.all()[0]["category"] == "Tech" and store.all()[0]["done"] == ""
        store.update("A1", done="yes", description="A tip.")
        saved = backup.make(store.all(), "Tech: tools")

        fresh = Store("new.db")
        posts, categories = backup.read(saved)
        fresh.restore(posts)
        row = fresh.all()[0]
        assert (row["done"], row["category"], row["description"], categories) == ("yes", "Tech", "A tip.", "Tech: tools")

        blank = {**posts[0], "done": "", "category": "", "description": ""}
        fresh.restore([blank])
        assert fresh.all()[0]["done"] == "yes", "blank values must not erase work"
        assert backup.read(b'{"app":"reelshelf","posts":[{"code":"x","url":"javascript:alert(1)"}]}')[0] == []
        assert backup.read(b"[1, 2]") is None
    print("Backup checks passed.")


if __name__ == "__main__":
    test_backup()
