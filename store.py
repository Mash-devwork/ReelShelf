"""Progress is saved after every post, so you can stop and continue any time."""
import json
import sqlite3
from contextlib import closing

FIELDS = ["code", "url", "kind", "username", "caption", "saved_at", "collections",
          "status", "category", "description", "tags", "note", "fetch_tried", "done"]


class Store:
    def __init__(self, path="library.db"):
        self.path = path
        columns = ", ".join(f"{f} TEXT DEFAULT ''" for f in FIELDS if f != "code")
        self._run(f"CREATE TABLE IF NOT EXISTS posts (code TEXT PRIMARY KEY, {columns})")
        # libraries made by an older version get the new columns, keeping their data
        have = {r["name"] for r in self._run("PRAGMA table_info(posts)")}
        for field in FIELDS:
            if field not in have:
                self._run(f"ALTER TABLE posts ADD COLUMN {field} TEXT DEFAULT ''")

    def _run(self, sql, args=()):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(sql, args).fetchall()]

    def add(self, posts):
        """Add new posts and fill blanks on known ones. Never wipes analysis."""
        with closing(sqlite3.connect(self.path)) as db, db:
            known = {r[0] for r in db.execute("SELECT code FROM posts")}
            for p in posts:
                collections = json.dumps(p["collections"], ensure_ascii=False)
                if p["code"] not in known:
                    db.execute("INSERT OR IGNORE INTO posts (code, url, kind, username, caption, saved_at, "
                               "collections, status) VALUES (?,?,?,?,?,?,?,'new')",
                               (p["code"], p["url"], p["kind"], p["username"], p["caption"], p["saved_at"],
                                collections))
                    continue
                for key in ("username", "caption", "saved_at"):
                    if p[key]:
                        db.execute(f"UPDATE posts SET {key}=? WHERE code=? AND {key}=''", (p[key], p["code"]))
                if p["collections"]:
                    db.execute("UPDATE posts SET collections=? WHERE code=?", (collections, p["code"]))
        return len({p["code"] for p in posts} - known)

    def restore(self, posts):
        """Load a backup. Blank values in it never erase what is already here."""
        marks = ",".join("?" * len(FIELDS))
        with closing(sqlite3.connect(self.path)) as db, db:
            for p in posts:
                db.execute(f"INSERT OR IGNORE INTO posts ({','.join(FIELDS)}) VALUES ({marks})",
                           [p[f] for f in FIELDS])
                keep = {f: p[f] for f in FIELDS if f != "code" and p[f] not in ("", "[]")}
                if keep.get("status") == "new":
                    del keep["status"]
                if keep:
                    sets = ", ".join(f"{f}=?" for f in keep)
                    db.execute(f"UPDATE posts SET {sets} WHERE code=?", (*keep.values(), p["code"]))

    def update(self, code, **values):
        assert set(values) <= set(FIELDS)
        sets = ", ".join(f"{k}=?" for k in values)
        self._run(f"UPDATE posts SET {sets} WHERE code=?", (*values.values(), code))

    def all(self):
        return self._run("SELECT * FROM posts ORDER BY saved_at DESC, code")
