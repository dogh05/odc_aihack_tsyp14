"""Agent conversations, saved per user on the EC2 workspace (app_data/chats/<user>.json, git-ignored).

They survive logout / login, page reloads, tab switches and other browsers of the same user.
"""
import json
import os
import re
import threading
import time
import uuid

from store import APP

DIR = APP + "chats/"
MAX_CONV, MAX_MSG = 100, 200
_lock = threading.Lock()


def _path(user):
    return DIR + re.sub(r"[^A-Za-z0-9_-]", "_", user)[:40] + ".json"


def _load(user):
    p = _path(user)
    return json.load(open(p)) if os.path.exists(p) else []


def _save(user, convs):
    os.makedirs(DIR, exist_ok=True)
    tmp = _path(user) + ".tmp"
    json.dump(convs[-MAX_CONV:], open(tmp, "w"), ensure_ascii=False)
    os.replace(tmp, _path(user))  # atomic: a crash never leaves a half-written file


def list_chats(user):
    return [{"id": c["id"], "title": c["title"], "updated": c["updated"], "n": len(c["messages"])}
            for c in sorted(_load(user), key=lambda c: -c["updated"])]


def get_chat(user, cid):
    return next((c for c in _load(user) if c["id"] == cid), None)


def new_chat(user, title="Nouvelle conversation"):
    with _lock:
        convs = _load(user)
        c = {"id": uuid.uuid4().hex[:12], "title": title, "created": time.time(), "updated": time.time(), "messages": []}
        convs.append(c)
        _save(user, convs)
        return c


def delete_chat(user, cid):
    with _lock:
        _save(user, [c for c in _load(user) if c["id"] != cid])


def rename_chat(user, cid, title):
    with _lock:
        convs = _load(user)
        for c in convs:
            if c["id"] == cid:
                c["title"] = str(title)[:80]
        _save(user, convs)


def append(user, cid, *messages):
    with _lock:
        convs = _load(user)
        c = next((c for c in convs if c["id"] == cid), None)
        if c is None:
            return None
        for m in messages:
            c["messages"].append({**m, "ts": time.time()})
        c["messages"] = c["messages"][-MAX_MSG:]
        if c["title"] == "Nouvelle conversation":
            first = next((m["text"] for m in c["messages"] if m["role"] == "user"), "")
            c["title"] = (first[:60] + "…") if len(first) > 60 else (first or c["title"])
        c["updated"] = time.time()
        _save(user, convs)
        return c
