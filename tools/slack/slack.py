"""Small Slack cache and scanner used by the Slack Intelligence page."""

import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from http.client import IncompleteRead
from pathlib import Path
from threading import Lock, Thread

try:
    from slack_sdk import WebClient
    from slack_sdk.errors import SlackApiError
except ModuleNotFoundError:
    WebClient = None

    class SlackApiError(Exception):
        def __init__(self, message, response=None):
            super().__init__(message)
            self.response = response or {}

SAE = SlackApiError

try:
    from slack_sdk.socket_mode import SocketModeClient, SocketModeResponse
except ModuleNotFoundError:
    SocketModeClient = SocketModeResponse = None

try:
    from ai import ask_ai
except ModuleNotFoundError as error:
    if error.name != "ai":
        raise
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from ai import ask_ai


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.environ.get("SLACK_CACHE_DB", ROOT / "data" / "slack_cache.sqlite3"))
CACHE_DURATION = int(os.environ.get("SLACK_CACHE_DURATION", "300"))
client = WebClient(token=os.environ.get("SLACK_USER_TOKEN")) if WebClient else None

cache_lock = Lock()
scan_running = False
scan_progress = {"scanned": 0, "total": 0, "phase": "idle"}
scan_error = None
retry_at = 0
socket_started = False


class RateLimited(Exception):
    def __init__(self, seconds):
        self.seconds = max(1, int(seconds or 1))


class DatabaseConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def database():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=30, factory=DatabaseConnection)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY, name TEXT, kind TEXT, is_im INTEGER,
            last_read TEXT, count_status TEXT, detail TEXT, updated REAL
        );
        CREATE TABLE IF NOT EXISTS messages (
            message_key TEXT PRIMARY KEY, channel_id TEXT, channel TEXT,
            type TEXT, text TEXT, sender TEXT, sender_id TEXT, ts TEXT,
            source_url TEXT, updated REAL
        );
        CREATE TABLE IF NOT EXISTS ai_summaries (key TEXT PRIMARY KEY, text TEXT, updated REAL);
    """)
    return db


def get_setting(key, default=None):
    with database() as db:
        row = db.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value"])
    except (TypeError, ValueError):
        return row["value"]


def set_setting(key, value):
    with database() as db:
        db.execute("INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)", (key, json.dumps(value)))


def slack_error(error):
    response = getattr(error, "response", {}) or {}
    return response.get("error") if hasattr(response, "get") else str(error)


def retry_after(error):
    response = getattr(error, "response", {}) or {}
    headers = response.get("headers", {}) if hasattr(response, "get") else {}
    try:
        return int(float(headers.get("Retry-After", 1)))
    except (TypeError, ValueError):
        return 1


def slack_call(method, **kwargs):
    if client is None:
        raise RuntimeError("Install slack-sdk and set SLACK_USER_TOKEN to connect Slack.")
    for attempt in range(3):
        try:
            return method(**kwargs)
        except SlackApiError as error:
            if slack_error(error) == "ratelimited":
                raise RateLimited(retry_after(error))
            raise
        except (IncompleteRead, TimeoutError, ConnectionError, OSError):
            if attempt == 2:
                raise
            time.sleep(0.25 * (attempt + 1))


def valid_timestamp(value):
    if value is None or not re.fullmatch(r"\d+(?:\.\d{1,6})?", str(value).strip()):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    if number <= 0:
        return None
    whole, _, fraction = str(value).partition(".")
    return f"{int(whole)}.{(fraction + '000000')[:6]}"


# Keep the clearer name available to callers and tests from the first repair.
normalize_slack_ts = valid_timestamp


def slack_link(channel_id, ts):
    return f"https://app.slack.com/archives/{channel_id}/p{ts.replace('.', '')}"


@lru_cache(maxsize=2048)
def get_user_name(user_id):
    if not user_id:
        return "BOT / System"
    with database() as db:
        row = db.execute("SELECT name FROM conversations WHERE id = ?", (f"user:{user_id}",)).fetchone()
    if row:
        return row["name"]
    try:
        user = slack_call(client.users_info, user=user_id).get("user", {})
        profile = user.get("profile", {})
        name = profile.get("display_name") or user.get("real_name") or user.get("name") or user_id
    except (SlackApiError, RateLimited, RuntimeError, AttributeError):
        name = user_id
    with database() as db:
        db.execute("INSERT OR REPLACE INTO conversations(id, name, kind, updated) VALUES (?, ?, ?, ?)", (f"user:{user_id}", name, "user", time.time()))
    return name


def get_conversations():
    result, cursor = [], None
    while True:
        args = {"types": "public_channel,private_channel,im,mpim", "exclude_archived": True, "limit": 200}
        if cursor:
            args["cursor"] = cursor
        response = slack_call(client.users_conversations, **args)
        result.extend(response.get("channels", []))
        cursor = response.get("response_metadata", {}).get("next_cursor")
        if not cursor:
            break
    conversations = []
    for item in result:
        if item.get("is_im"):
            name, kind = get_user_name(item.get("user")), "Direct Message"
        elif item.get("is_mpim"):
            name, kind = item.get("name") or "Group DM", "Group DM"
        elif item.get("is_private"):
            name, kind = item.get("name") or item["id"], "Private Channel"
        else:
            name, kind = item.get("name") or item["id"], "Public Channel"
        conversations.append({**item, "display_name": name, "kind": kind})
    conversations.sort(key=lambda item: (not item.get("is_im", False), item["display_name"].lower()))
    return conversations


def get_unread_messages(conversation, detailed=False):
    if isinstance(conversation, str):
        conversation = {"id": conversation}
    marker = valid_timestamp(conversation.get("last_read"))
    if not marker:
        try:
            info = slack_call(client.conversations_info, channel=conversation["id"])
            marker = valid_timestamp(info.get("channel", {}).get("last_read"))
            conversation["last_read"] = marker
        except RateLimited:
            raise
        except Exception as error:
            result = ([], "unavailable", slack_error(error) or "Read marker unavailable")
            return result if detailed else result[0]
    if not marker:
        result = ([], "unavailable", "Slack did not provide a valid read marker")
        return result if detailed else result[0]

    messages, cursor = [], None
    for _ in range(3):
        args = {"channel": conversation["id"], "oldest": marker, "inclusive": False, "limit": 200}
        if cursor:
            args["cursor"] = cursor
        response = slack_call(client.conversations_history, **args)
        messages.extend(response.get("messages", []))
        if len(messages) >= 500:
            result = (messages[:500], "partial", "Unread message display capped")
            return result if detailed else result[0]
        cursor = response.get("response_metadata", {}).get("next_cursor")
        if not response.get("has_more") or not cursor:
            break
    result = (messages, "complete", None)
    return result if detailed else result[0]


def save_conversation(conversation, status, detail=None):
    with database() as db:
        db.execute("""INSERT OR REPLACE INTO conversations
            (id, name, kind, is_im, last_read, count_status, detail, updated)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (conversation["id"], conversation["display_name"], conversation["kind"], int(conversation.get("is_im", False)), valid_timestamp(conversation.get("last_read")), status, detail, time.time()))


def replace_messages(conversation, messages):
    rows = []
    for message in messages:
        ts = valid_timestamp(message.get("ts"))
        if not ts:
            continue
        sender_id = message.get("user") or message.get("bot_id")
        rows.append((f"{conversation['id']}:{ts}", conversation["id"], conversation["display_name"], conversation["kind"], message.get("text") or "(message has no text)", get_user_name(sender_id), sender_id, ts, message.get("permalink") or slack_link(conversation["id"], ts), time.time()))
    with database() as db:
        db.execute("DELETE FROM messages WHERE channel_id = ?", (conversation["id"],))
        db.executemany("INSERT OR REPLACE INTO messages(message_key, channel_id, channel, type, text, sender, sender_id, ts, source_url, updated) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)


def cached_messages():
    with database() as db:
        rows = db.execute("SELECT message_key, channel_id, channel, type, text, sender, sender_id, ts, source_url FROM messages ORDER BY CAST(ts AS REAL)").fetchall()
    result = []
    for number, row in enumerate(rows, 1):
        item = dict(row)
        item["number"], item["url"] = number, item["source_url"]
        result.append(item)
    return result


def cached_conversations():
    with database() as db:
        return [dict(row) for row in db.execute("SELECT id, name AS display_name, kind, is_im, last_read, count_status, detail FROM conversations WHERE kind != 'user' ORDER BY is_im DESC, name COLLATE NOCASE")]


def scan_inbox():
    global scan_running, scan_error, retry_at
    try:
        conversations = get_conversations()
        with cache_lock:
            scan_progress.update({"scanned": 0, "total": len(conversations), "phase": "scanning"})
        errors = []
        for conversation in conversations:
            try:
                messages, status, detail = get_unread_messages(conversation, detailed=True)
                save_conversation(conversation, status, detail)
                if status in ("complete", "partial"):
                    replace_messages(conversation, messages)
                else:
                    errors.append(f"{conversation['display_name']}: {detail}")
            except RateLimited as error:
                retry_at = time.time() + error.seconds
                scan_error = "rate_limited"
                break
            except Exception as error:
                detail = slack_error(error) or str(error)
                save_conversation(conversation, "error", detail)
                errors.append(f"{conversation['display_name']}: {detail}")
            with cache_lock:
                scan_progress["scanned"] += 1
        if scan_error != "rate_limited":
            scan_error = "incomplete_scan" if errors else None
            set_setting("last_scan", time.time())
            set_setting("scan_errors", errors[:20])
            scan_progress["phase"] = "partial" if errors else "complete"
    except RateLimited as error:
        retry_at = time.time() + error.seconds
        scan_error = "rate_limited"
        scan_progress["phase"] = "rate_limited"
    except Exception as error:
        scan_error = str(error)
        scan_progress["phase"] = "error"
    finally:
        with cache_lock:
            scan_running = False


def start_scan(force=False):
    global scan_running, scan_error
    with cache_lock:
        last_scan = get_setting("last_scan")
        if scan_running or time.time() < retry_at:
            return
        if not force and last_scan and time.time() - float(last_scan) < CACHE_DURATION:
            return
        scan_running = True
        scan_error = None
        scan_progress.update({"scanned": 0, "total": len(cached_conversations()), "phase": "loading_conversations"})
        Thread(target=scan_inbox, daemon=True, name="slack-scan").start()


def snapshot():
    messages, conversations = cached_messages(), cached_conversations()
    last_scan = get_setting("last_scan")
    with cache_lock:
        loading, progress, error = scan_running, dict(scan_progress), scan_error
    if error == "rate_limited":
        status, known = "rate_limited", bool(last_scan)
    elif loading:
        status, known = "scanning", bool(last_scan)
    elif not last_scan:
        status, known = "unavailable", False
    elif error or any(item["count_status"] not in ("complete", "partial") for item in conversations):
        status, known = "partial", False
    else:
        status, known = "complete", True
    return {"messages": messages, "conversations": conversations, "unread_count": len(messages) if (known or messages) else None, "dm_count": sum(item["type"] == "Direct Message" for item in messages) if (known or messages) else None, "count_status": status, "counts_known": known, "refreshing": loading, "scanned": progress["scanned"], "total": max(progress["total"], len(conversations)), "phase": progress["phase"], "error": error, "rate_limited_until": retry_at if retry_at > time.time() else None, "offline": error in ("offline", "connection_error")}


def start_socket_mode():
    global socket_started
    if socket_started or os.environ.get("SLACK_SOCKET_MODE_ENABLED", "").lower() not in ("1", "true", "yes"):
        return
    token = os.environ.get("SLACK_APP_TOKEN")
    if not token or not client or not SocketModeClient:
        return
    try:
        socket = SocketModeClient(app_token=token, web_client=client)

        def receive(sock, request):
            if request.type == "events_api":
                sock.send_socket_mode_response(SocketModeResponse(envelope_id=request.envelope_id))
                event = (request.payload or {}).get("event", {})
                if event.get("type") in {"message", "message.channels", "message.groups", "message.im", "message.mpim", "message_changed", "message_deleted", "channel_marked", "group_marked", "im_marked", "channel_history_changed", "group_history_changed", "im_history_changed"}:
                    set_setting("last_scan", 0)
                    start_scan()

        socket.socket_mode_request_listeners.append(receive)
        Thread(target=socket.connect, daemon=True, name="slack-socket-mode").start()
        socket_started = True
    except Exception:
        socket_started = False


def get_cached_inbox(force_refresh=False):
    start_socket_mode()
    start_scan(force_refresh)
    return snapshot()


def print_unread_messages():
    return get_cached_inbox()["messages"]


def process_unread_messages():
    grouped, dms = {}, {}
    for message in get_cached_inbox()["messages"]:
        target = dms if message["type"] == "Direct Message" else grouped
        target.setdefault(message["channel"], []).append(message)
    return grouped, dms


def summarize_unread(consent=False):
    if not consent:
        return {"error": "consent_required", "message": "Cloud processing consent required."}
    messages = [item for item in get_cached_inbox()["messages"] if item["type"] == "Direct Message"]
    if not messages:
        return {"summary": "No unread direct messages.", "cached": False}
    key = hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()
    with database() as db:
        row = db.execute("SELECT text FROM ai_summaries WHERE key = ?", (key,)).fetchone()
    if row:
        return {"summary": row["text"], "cached": True}
    prompt = "\n".join(f"- {item['sender']}: {item['text']}" for item in messages[:100])
    summary = ask_ai(prompt, "Summarize unread Slack DMs. Mention senders and actions. Use only the supplied messages.")
    with database() as db:
        db.execute("INSERT OR REPLACE INTO ai_summaries(key, text, updated) VALUES (?, ?, ?)", (key, summary, time.time()))
    return {"summary": summary, "cached": False}


def search_messages(query):
    response = slack_call(client.search_messages, query=query, count=20, sort="timestamp", sort_dir="desc")
    result = []
    for message in response.get("messages", {}).get("matches", []):
        ts = valid_timestamp(message.get("ts"))
        channel = message.get("channel", {})
        channel_id = channel.get("id", "")
        result.append({"channel": channel.get("name", channel_id), "text": message.get("text", ""), "user": get_user_name(message.get("user")), "ts": ts, "url": message.get("permalink") or (slack_link(channel_id, ts) if channel_id and ts else None)})
    return result


def ask_slack(question, consent=False):
    if not consent:
        return {"error": "consent_required", "message": "Cloud processing consent required."}
    question = (question or "").strip()
    if not question:
        return {"error": "question_required", "message": "Ask a Slack question first."}
    query = ask_ai(question, "Turn this into a focused Slack search query. Return only the query.").strip()[:500]
    messages = search_messages(query)
    if not messages:
        return {"answer": "No relevant Slack messages found.", "query": query, "sources": []}
    evidence = "\n".join(f"{item['user']} in {item['channel']}: {item['text']} | {item['url']}" for item in messages)
    answer = ask_ai(f"Question: {question}\nMessages:\n{evidence}", "Answer only from these Slack messages. Do not invent facts.")
    return {"answer": answer, "query": query, "sources": [item["url"] for item in messages if item.get("url")]}


def mark_read(channel_id, ts=None):
    ts = valid_timestamp(ts)
    if not ts:
        messages = [item for item in cached_messages() if item["channel_id"] == channel_id]
        ts = messages[-1]["ts"] if messages else None
    if not ts:
        return {"supported": False, "message": "There is no valid message timestamp to mark read."}
    try:
        slack_call(client.conversations_mark, channel=channel_id, ts=ts)
    except (SlackApiError, RateLimited, RuntimeError) as error:
        return {"supported": False, "error": slack_error(error) or str(error)}
    with database() as db:
        db.execute("UPDATE conversations SET last_read = ? WHERE id = ?", (ts, channel_id))
        db.execute("DELETE FROM messages WHERE channel_id = ? AND CAST(ts AS REAL) <= CAST(? AS REAL)", (channel_id, ts))
    return {"supported": True, "last_read": ts}


def announcements():
    return [item for item in get_cached_inbox()["messages"] if "announce" in item["channel"].lower()]
