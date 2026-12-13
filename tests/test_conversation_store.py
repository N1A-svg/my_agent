import json
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

from conversation_store import (
    MAX_STORED_MESSAGES,
    Conversation,
    ConversationStore,
)


class ConversationStoreTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir()) / f"dsh-store-{uuid.uuid4().hex}"
        self.root.mkdir(parents=True)
        self.path = self.root / "conversations.json"
        self.store = ConversationStore(self.path)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_round_trip(self):
        conversations = [
            Conversation("t1", "第一个", [("user", "你好"), ("assistant", "你好呀")]),
            Conversation("t2", "第二个", [("user", "再问一句")]),
        ]
        self.assertTrue(self.store.save(conversations))

        loaded = ConversationStore(self.path).load()
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0].thread_id, "t1")
        self.assertEqual(loaded[0].title, "第一个")
        self.assertEqual(
            loaded[0].messages, [("user", "你好"), ("assistant", "你好呀")]
        )
        self.assertEqual(loaded[1].thread_id, "t2")
        self.assertEqual(loaded[1].title, "第二个")

    def test_missing_file_returns_empty(self):
        self.assertEqual(self.store.load(), [])

    def test_corrupt_file_returns_empty(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(self.store.load(), [])

    def test_invalid_entries_are_skipped(self):
        self.path.write_text(
            json.dumps(
                [
                    {"title": "缺 thread_id"},
                    {
                        "thread_id": "ok",
                        "title": "",
                        "messages": [["user", "hi"], ["bad", "x"], "junk"],
                    },
                    "not a dict",
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        loaded = self.store.load()
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].thread_id, "ok")
        self.assertEqual(loaded[0].title, "新对话")
        self.assertEqual(loaded[0].messages, [("user", "hi")])

    def test_messages_are_capped(self):
        messages = [("user", f"m{index}") for index in range(MAX_STORED_MESSAGES + 10)]
        self.store.save([Conversation("t", "x", messages)])

        loaded = self.store.load()
        self.assertEqual(len(loaded[0].messages), MAX_STORED_MESSAGES)
        self.assertEqual(loaded[0].messages[-1][1], f"m{MAX_STORED_MESSAGES + 9}")

    def test_save_failure_returns_false(self):
        blocker = self.root / "blocked"
        blocker.write_text("x", encoding="utf-8")
        store = ConversationStore(blocker / "conversations.json")

        self.assertFalse(store.save([Conversation("t", "x", [])]))

    def test_saved_file_is_readable_json(self):
        self.store.save([Conversation("t", "标题", [("user", "内容")])])

        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(raw, [{"thread_id": "t", "title": "标题", "messages": [["user", "内容"]]}])

    def test_tool_entries_round_trip(self):
        messages = [
            ("user", "问题"),
            ("tool", "🔧 count_text_stats({'text': 'abc'}) → 字符数：3"),
            ("assistant", "回答"),
        ]
        self.store.save([Conversation("t", "标题", messages)])

        loaded = self.store.load()

        self.assertEqual(loaded[0].messages, messages)

    def test_provider_round_trip(self):
        self.store.save(
            [Conversation("t", "标题", [("user", "hi")], provider="ChatGPT (OpenAI)")]
        )

        loaded = self.store.load()

        self.assertEqual(loaded[0].provider, "ChatGPT (OpenAI)")

    def test_missing_provider_defaults_to_empty(self):
        self.path.write_text(
            json.dumps([{"thread_id": "t", "title": "x", "messages": []}]),
            encoding="utf-8",
        )

        self.assertEqual(self.store.load()[0].provider, "")


if __name__ == "__main__":
    unittest.main()
