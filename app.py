"""Reelshelf: your Instagram saves as a clean, sorted to-do library.

Start with:  streamlit run app.py
"""
import json
import os
from datetime import date
from pathlib import Path

import streamlit as st

import backup
import pipeline
from analyze import DEFAULT_MODEL, UNSORTED, Analyzer, parse_categories
from parser import parse_export
from store import Store

CATEGORY_FILE = Path("categories.txt")
DEFAULT_CATEGORIES = """Scholarships: funding, study abroad, application tips
Tech: tools, coding, AI
Video editing: transitions, filming, editing tutorials
Career: jobs, internships, CV and interviews
Lifestyle: food, travel, health, home"""
PER_PAGE = 24
COLORS = ["violet", "blue", "green", "orange", "red", "yellow"]

st.set_page_config(page_title="Reelshelf", page_icon="🗂️", layout="wide")
store = Store(os.environ.get("REELSHELF_DB", "library.db"))
state = st.session_state
if "categories_text" not in state:
    state.categories_text = (CATEGORY_FILE.read_text(encoding="utf-8")
                             if CATEGORY_FILE.exists() else DEFAULT_CATEGORIES)


def escape(text):
    for char in "\\`*_[]<>#:$~|":
        text = text.replace(char, "\\" + char)
    return text


def import_files():
    """Takes an Instagram export or a Reelshelf backup."""
    exports, messages = [], []
    for file in state.get("uploads") or []:
        found = backup.read(file.getvalue()) if file.name.lower().endswith(".json") else None
        if found is None:
            exports.append((file.name, file.getvalue()))
            continue
        posts, categories_text = found
        store.restore(posts)
        if categories_text.strip():
            state.categories_text = categories_text
            CATEGORY_FILE.write_text(categories_text, encoding="utf-8")
        messages.append(f"Restored {len(posts)} posts from your backup.")
    if exports:
        try:
            posts, warnings = parse_export(exports)
            added = store.add(posts)
            messages += warnings + [f"Found {len(posts)} posts, {added} new."]
        except Exception as error:
            messages.append(f"Could not read that file: {error}")
    state.message = " ".join(messages)


def import_box():
    st.file_uploader("Instagram export (ZIP or JSON) or a Reelshelf backup", type=["zip", "json"],
                     accept_multiple_files=True, key="uploads")
    st.button("Import", on_click=import_files, disabled=not state.get("uploads"), type="primary")


def set_done(code):
    ticked = state[f"done_{code}"]
    store.update(code, done="yes" if ticked else "")
    st.toast("Marked as done" if ticked else "Moved back to to-do")


def set_category(code):
    store.update(code, category=state[f"cat_{code}"] or "")


def go_to(page):
    state.page = page


posts = store.all()

with st.sidebar:
    st.markdown("### 🗂️ Reelshelf")
    st.caption("Version 4")
    if posts:
        with st.expander("Import"):
            import_box()
        with st.expander("Export"):
            st.download_button("Backup file", backup.make(posts, state.categories_text),
                               f"reelshelf-backup-{date.today()}.json", "application/json",
                               help="Import this later to get everything back, ticks included.")
            st.download_button("Spreadsheet (CSV)", backup.to_csv(posts), "reelshelf.csv", "text/csv")
    with st.expander("AI settings", expanded=not os.environ.get("GEMINI_API_KEY")):
        api_key = st.text_input("Gemini API key", value=os.environ.get("GEMINI_API_KEY", ""), type="password",
                                help="Free key from aistudio.google.com. It is not saved by this app.")
        model = st.text_input("Model", DEFAULT_MODEL)
        sort_limit = st.number_input("Posts to sort per run", 40, 20000, 400, step=40)
        limit = st.number_input("Videos to watch per run", 1, 500, 5)
        auto_download = st.checkbox("Download videos from Instagram automatically", value=False)
        if auto_download:
            st.warning("Instagram's terms do not allow automated downloading, and it can block you.")
        keep_videos = st.checkbox("Keep downloaded videos", value=False)
    with st.expander("Categories"):
        st.text_area("One per line, 'Name: what goes in it'", key="categories_text", height=220,
                     on_change=lambda: CATEGORY_FILE.write_text(state.categories_text, encoding="utf-8"))

categories = parse_categories(state.categories_text)
if "message" in state:
    st.info(state.pop("message"))

if not posts:
    st.title("Your saves, finally organized")
    st.write("Import your Instagram export to begin, or a backup to pick up where you left off.")
    import_box()
    st.stop()

# ---- filters ----
options = list(categories) + [UNSORTED]
options += sorted({p["category"] for p in posts if p["category"]} - set(options))
saved_in = {p["code"]: json.loads(p["collections"] or "[]") for p in posts}

st.title("Your library")
search_box, category_box, collection_box = st.columns([2, 1, 1])
query = search_box.text_input("Search", placeholder="Topic, creator or word in the caption").lower().strip()
chosen = category_box.multiselect("Category", options)
picked = collection_box.multiselect("Instagram collection", sorted({c for v in saved_in.values() for c in v}))
view = st.segmented_control("Show", ["To do", "Done", "All"], default="To do", required=True,
                            label_visibility="collapsed")

matching = [p for p in posts
            if (not chosen or p["category"] in chosen)
            and (not picked or set(picked) & set(saved_in[p["code"]]))
            and query in " ".join([p["username"], p["caption"], p["description"], p["tags"]]).lower()]
finished = sum(p["done"] == "yes" for p in matching)
st.progress(finished / len(matching) if matching else 0.0, f"{finished} of {len(matching)} done")
rows = [p for p in matching if view == "All" or (p["done"] == "yes") == (view == "Done")]

# ---- AI actions ----
waiting = sum(p["status"] in ("new", "failed") and bool(p["caption"]) for p in matching)
with st.expander(f"✨ Sort with AI · {waiting} not sorted yet in this selection", expanded=waiting > 0):
    ready = bool(api_key and categories)
    if not api_key:
        st.caption("Add your Gemini API key under AI settings in the sidebar.")
    one, two, three = st.columns(3)
    sort = one.button(f"Sort {min(waiting, int(sort_limit))} from captions", type="primary",
                      disabled=not (ready and waiting), width="stretch")
    watch = two.button(f"Watch next {int(limit)} videos", disabled=not ready, width="stretch")
    resort = three.button("Re-sort with current categories", disabled=not ready, width="stretch")
    codes = {p["code"] for p in matching}
    if sort or watch:
        bar = st.progress(0.0)
        show = lambda done, total, text: bar.progress(done / total if total else 1.0, text)
        analyzer = Analyzer(api_key, model)
        if sort:
            state.message = pipeline.sort_captions(store, analyzer, categories, int(sort_limit),
                                                   codes=codes, progress=show)
        else:
            state.message = pipeline.run(store, analyzer, categories, int(limit), auto_download,
                                         keep_videos, codes=codes, progress=show)
        st.rerun()
    if resort:
        described = [p for p in matching if p["description"]]
        try:
            for code, category in Analyzer(api_key, model).resort(described, categories).items():
                store.update(code, category=category)
            state.message = f"Re-sorted {len(described)} posts."
            st.rerun()
        except Exception as error:
            st.error(f"Could not re-sort: {error}")

# ---- cards ----
filters = (query, tuple(chosen), tuple(picked), view)
if state.get("filters") != filters:
    state.filters, state.page = filters, 1
pages = max(1, -(-len(rows) // PER_PAGE))
state.page = min(state.get("page", 1), pages)

if not rows:
    st.info("Nothing here. Try another filter, or switch between To do, Done and All.")

shown = rows[(state.page - 1) * PER_PAGE: state.page * PER_PAGE]
for start in range(0, len(shown), 3):
    for column, post in zip(st.columns(3), shown[start:start + 3]):
        code = post["code"]
        with column.container(border=True, height="stretch"):
            category = post["category"]
            color = COLORS[options.index(category) % len(COLORS)] if category and category != UNSORTED else "gray"
            st.badge(escape(category or "Not sorted"), color=color)
            title = post["description"] or " ".join(post["caption"].split()) or "No caption"
            st.markdown(f"**{escape(title[:150] + ('…' if len(title) > 150 else ''))}**")
            details = [f"@{post['username']}" if post["username"] else "", post["saved_at"]]
            st.caption(escape(" · ".join(d for d in details if d)))
            if post["tags"]:
                st.caption(escape(post["tags"].replace(", ", " · ")))
            tick, link, more = st.columns([1, 1, 1], vertical_alignment="center")
            state[f"done_{code}"] = post["done"] == "yes"
            tick.checkbox("Done", key=f"done_{code}", on_change=set_done, args=(code,))
            link.link_button("Open", post["url"], width="stretch")
            with more.popover("More", width="stretch"):
                state[f"cat_{code}"] = category if category in options else None
                st.selectbox("Category", options, key=f"cat_{code}", placeholder="Not sorted",
                             on_change=set_category, args=(code,))
                st.text(post["caption"] or "No caption")
                if saved_in[code]:
                    st.caption(escape("In: " + ", ".join(saved_in[code])))
                if post["note"]:
                    st.caption(escape("Problem: " + post["note"]))

if pages > 1:
    back, label, forward = st.columns([1, 2, 1], vertical_alignment="center")
    back.button("← Previous", on_click=go_to, args=(state.page - 1,), disabled=state.page == 1, width="stretch")
    label.markdown(f"<div style='text-align:center'>Page {state.page} of {pages}</div>", unsafe_allow_html=True)
    forward.button("Next →", on_click=go_to, args=(state.page + 1,), disabled=state.page == pages, width="stretch")
