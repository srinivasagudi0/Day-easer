import tempfile
import threading
import time
import unittest
from pathlib import Path

import tools.slack.slack as slack


class FakeSlack:
    def __init__(self, conversations=None, messages=None, fail_channel=None, rate_limited=False):
        self.conversations = conversations or []
        self.messages = messages or {}
        self.fail_channel = fail_channel
        self.rate_limited = rate_limited
        self.calls = []
        self.active_scans = 0
        self.max_active_scans = 0

    def users_conversations(self, **kwargs):
        self.calls.append(("conversations", kwargs))
        if self.rate_limited:
            raise slack.SAE("rate limited", {"error": "ratelimited", "headers": {"Retry-After": "9"}})
        self.active_scans += 1
        self.max_active_scans = max(self.max_active_scans, self.active_scans)
        time.sleep(0.02)
        self.active_scans -= 1
        return {"channels": self.conversations}

    def users_info(self, user):
        self.calls.append(("user", {"user": user}))
        return {"user": {"profile": {"display_name": {"U1": "Alex", "U2": "Sam"}.get(user, user)}}}

    def conversations_history(self, **kwargs):
        self.calls.append(("history", kwargs))
        channel = kwargs["channel"]
        if channel == self.fail_channel:
            raise ConnectionError("interrupted")
        return {"messages": self.messages.get(channel, [])}

    def conversations_info(self, channel):
        self.calls.append(("info", {"channel": channel}))
        return {"channel": {"last_read": "invalid"}}


class SlackIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        slack.DB_PATH = Path(self.tempdir.name) / "cache.sqlite3"
        slack.client = None
        slack.get_user_name.cache_clear()
        slack.scan_running = False
        slack.scan_progress.update({"scanned": 0, "total": 0, "phase": "idle"})
        slack.scan_error = None
        slack.retry_at = 0
        slack.socket_started = True

    def tearDown(self):
        self.tempdir.cleanup()

    def wait_for_scan(self):
        for _ in range(200):
            if not slack.scan_running:
                return
            time.sleep(0.01)
        self.fail("scan did not finish")

    def test_dm_first_and_invalid_timestamp_is_explicit(self):
        fake = FakeSlack(
            conversations=[
                {"id": "D1", "is_im": True, "user": "U1", "last_read": "100.000000"},
                {"id": "C1", "name": "general", "last_read": "0000000000.000000"},
            ],
            messages={"D1": [{"ts": "101.000001", "user": "U1", "text": "hello"}, {"ts": "bad", "text": "skip"}]},
        )
        slack.client = fake
        first = slack.get_cached_inbox()
        self.assertTrue(first["refreshing"])
        self.wait_for_scan()
        result = slack.get_cached_inbox()
        self.assertEqual(result["messages"][0]["channel_id"], "D1")
        self.assertEqual(result["messages"][0]["source_url"], "https://app.slack.com/archives/D1/p101000001")
        self.assertEqual(result["count_status"], "partial")
        self.assertEqual([name for name, _ in fake.calls[:3]], ["conversations", "user", "history"])
        self.assertTrue(any(name == "info" and args["channel"] == "C1" for name, args in fake.calls))
        self.assertIsNone(slack.normalize_slack_ts("0000000000.000000"))
        self.assertIsNone(slack.normalize_slack_ts("1.1234567"))

    def test_empty_inbox_becomes_known_zero_after_scan(self):
        slack.client = FakeSlack(conversations=[])
        slack.get_cached_inbox()
        self.wait_for_scan()
        result = slack.get_cached_inbox()
        self.assertEqual(result["unread_count"], 0)
        self.assertEqual(result["dm_count"], 0)
        self.assertTrue(result["counts_known"])
        self.assertEqual(result["count_status"], "complete")

    def test_retry_after_is_preserved_and_no_second_scan_starts(self):
        fake = FakeSlack(rate_limited=True)
        slack.client = fake
        slack.get_cached_inbox()
        self.wait_for_scan()
        result = slack.get_cached_inbox()
        self.assertEqual(result["count_status"], "rate_limited")
        self.assertEqual(result["error"], "rate_limited")
        self.assertGreaterEqual(result["rate_limited_until"], time.time() + 7)
        self.assertEqual(len([call for call in fake.calls if call[0] == "conversations"]), 1)

    def test_interrupted_scan_keeps_previous_conversation_result(self):
        old_conversation = {"id": "C1", "display_name": "general", "kind": "Public Channel", "is_im": False, "is_mpim": False, "last_read": "10.000000"}
        slack.save_conversation(old_conversation, "complete", None)
        slack.replace_messages(old_conversation, [{"ts": "11.000001", "user": "U2", "text": "old cached message"}])
        slack.set_setting("last_scan", time.time())
        fake = FakeSlack(
            conversations=[{"id": "D1", "is_im": True, "user": "U1", "last_read": "100.000000"}, {"id": "C1", "name": "general", "last_read": "10.000000"}],
            messages={"D1": [{"ts": "101.000001", "user": "U1", "text": "new"}]},
            fail_channel="C1",
        )
        slack.client = fake
        slack.get_cached_inbox(force_refresh=True)
        self.wait_for_scan()
        messages = slack.get_cached_inbox()["messages"]
        self.assertTrue(any(message["text"] == "old cached message" for message in messages))
        self.assertEqual(slack.get_cached_inbox()["count_status"], "partial")

    def test_simultaneous_requests_share_one_scan(self):
        fake = FakeSlack(conversations=[{"id": "D1", "is_im": True, "user": "U1", "last_read": "100.000000"}], messages={"D1": []})
        slack.client = fake
        threads = [threading.Thread(target=slack.get_cached_inbox) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.wait_for_scan()
        self.assertEqual(len([call for call in fake.calls if call[0] == "conversations"]), 1)

    def test_summary_is_cached_by_message_content(self):
        fake = FakeSlack(conversations=[{"id": "D1", "is_im": True, "user": "U1", "last_read": "100.000000"}], messages={"D1": [{"ts": "101.000001", "user": "U1", "text": "please review"}]})
        slack.client = fake
        slack.get_cached_inbox()
        self.wait_for_scan()
        calls = []
        slack.ask_ai = lambda prompt, instructions: calls.append((prompt, instructions)) or "cached summary"
        first = slack.summarize_unread(consent=True)
        second = slack.summarize_unread(consent=True)
        self.assertFalse(first["cached"])
        self.assertTrue(second["cached"])
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
