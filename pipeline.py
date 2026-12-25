"""Work through unprocessed posts, one at a time."""
import time

import fetch
from analyze import QuotaReached

DONE = "watched"


def queue(posts, auto_download):
    todo = []
    for p in posts:
        if p["status"] in ("new", "failed"):
            todo.append(p)
        elif p["status"] != DONE:
            # try again only if there is now a way to get the video
            if fetch.local_video(p["code"]) or (auto_download and not p["fetch_tried"]):
                todo.append(p)
    return todo


def sort_captions(store, analyzer, categories, limit, batch=40, pause=5,
                  progress=lambda done, total, text: None, sleep=time.sleep, codes=None):
    posts = [p for p in store.all()
             if p["status"] in ("new", "failed") and (codes is None or p["code"] in codes)]
    for p in posts:
        if not p["caption"]:
            store.update(p["code"], status="no content")
    todo = [p for p in posts if p["caption"]][:limit]
    done = errors_in_a_row = 0
    for start in range(0, len(todo), batch):
        chunk = todo[start:start + batch]
        progress(start, len(todo), f"{start} of {len(todo)}")
        try:
            results = analyzer.describe_batch(chunk, categories)
        except QuotaReached:
            return f"Google's usage limit was reached after {done} posts. Run again later; progress is saved."
        except Exception as error:
            errors_in_a_row += 1
            if errors_in_a_row == 3:
                return f"Stopped after 3 errors in a row. Sorted {done} posts. Last error: {str(error)[:200]}"
            continue
        errors_in_a_row = 0
        for code, result in results.items():
            store.update(code, status="caption only", category=result["category"],
                         description=result["description"], tags=", ".join(result["tags"]), note="")
        done += len(results)
        sleep(pause)
    progress(len(todo), len(todo), "done")
    left = len(todo) - done
    return f"Sorted {done} posts from captions." + (f" {left} were skipped; press again to retry." if left else "")


def run(store, analyzer, categories, limit, auto_download=False, keep_videos=False,
        pause=8, progress=lambda done, total, text: None, sleep=time.sleep, codes=None):
    """Returns a short message about how the run ended."""
    todo = [p for p in queue(store.all(), auto_download) if codes is None or p["code"] in codes][:limit]
    blocked = False
    for i, post in enumerate(todo):
        progress(i, len(todo), f"{post['username'] or post['code']}")
        video = fetch.local_video(post["code"])
        downloaded = False
        if not video and auto_download and not blocked and not post["fetch_tried"]:
            try:
                video, caption, username = fetch.download(post["url"], post["code"])
                downloaded = video is not None
                post["caption"] = post["caption"] or caption
                post["username"] = post["username"] or username
                store.update(post["code"], caption=post["caption"], username=post["username"], fetch_tried="yes")
            except fetch.Blocked:
                blocked = True  # carry on with captions, request nothing more
            sleep(pause)

        if not video and post["status"] == "caption only":
            continue  # already sorted from its caption, nothing new to learn
        if not video and not post["caption"]:
            store.update(post["code"], status="no content")
            continue
        try:
            result = analyzer.describe(post, categories, video)
        except QuotaReached:
            return f"Google's usage limit was reached after {i} posts. Run again later; progress is saved."
        except Exception as error:  # one bad post must not stop the run
            store.update(post["code"], status="failed", note=str(error)[:300])
            continue
        store.update(post["code"], status=DONE if video else "caption only", category=result["category"],
                     description=result["description"], tags=", ".join(result["tags"]), note="")
        if downloaded and not keep_videos:
            video.unlink(missing_ok=True)
    progress(len(todo), len(todo), "done")
    message = f"Processed {len(todo)} posts."
    if blocked:
        message += " Instagram refused more downloads, so the rest used captions only. Wait a day before retrying."
    return message
