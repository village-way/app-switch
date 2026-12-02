import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import relay
from sources import clean, history, sessions


def log(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def event(typ, **data):
    return {"type": "event_msg", "payload": {"type": typ, **data}}


def text_item(typ, msg):
    return event("item_completed", item={"type": typ, "content": [{"type": "text", "text": msg}]})


class RelayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work = self.root / "项目 A&B"
        self.work.mkdir()
        self.env = patch.dict(os.environ, {"CODEX_HOME": str(self.root / "cx"),
                                           "ANTIGRAVITY_HOME": str(self.root / "ag"),
                                           "AGENT_RELAY_HOME": str(self.root / "relay")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.cx, self.ag = str(uuid4()), str(uuid4())
        self.codex_path = self.root / "cx/sessions" / f"rollout-{self.cx}.jsonl"
        self.ag_path = self.root / "ag/brain" / self.ag / ".system_generated/logs/transcript.jsonl"
        self.git("init", "-q")
        (self.work / "a").write_text("base")
        self.git("add", "a")
        self.git("-c", "user.name=Test", "-c", "user.email=test@invalid", "commit", "-qm", "base")
        (self.work / "a").write_text("未提交")
        (self.work / "untracked").write_text("new")
        self.rows = [
            {"type": "session_meta", "payload": {"id": self.cx, "cwd": str(self.work)}},
            event("task_started"), text_item("UserMessage", "完成中英文视图"),
            text_item("AgentMessage", "解析已完成，等待 UI 验证"),
            event("item_completed", item={"type": "FileChange", "changes": {str(self.work / "a"): {}}}),
            event("item_completed", item={"type": "CommandExecution", "cwd": self.work.as_uri(),
                                          "command": "PRIVATE_CMD", "aggregated_output": "PRIVATE_OUTPUT"}),
            event("item_completed", item={"type": "Reasoning", "raw_content": "PRIVATE_THINK"}),
            event("task_complete", error={"message": "usage limit reached"})]
        log(self.codex_path, self.rows)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.work), *args])

    def test_roundtrip_with_two_workspaces_and_no_model(self):
        second = self.root / "second"
        self.git("worktree", "add", "-q", "-b", "feature_test", str(second))
        before = self.git("status", "--porcelain", "-z")
        first = relay.create("codex", self.cx, [self.work, second])
        self.assertEqual([w["branch"] for w in first["workspaces"]][1], "feature_test")
        self.assertEqual(first["workspaces"][0]["change_count"], 2)
        packet = relay.store() / first["id"] / "HANDOFF.md"
        body = packet.read_text()
        for part in ("usage limit reached", "完成中英文视图", "解析已完成", "untracked"):
            self.assertIn(part, body)
        self.assertNotIn("PRIVATE_", body)
        self.assertEqual(packet.stat().st_mode & 0o777, 0o600)
        self.assertEqual(packet.parent.stat().st_mode & 0o777, 0o700)
        log(self.ag_path, [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>" + relay.prompt(first) +
             "</USER_REQUEST><ADDITIONAL_METADATA>PRIVATE_META</ADDITIONAL_METADATA>"},
            {"type": "PLANNER_RESPONSE", "step_index": 2, "content": "页面已生成", "thinking": "PRIVATE_THINK",
             "tool_calls": [{"name": "ask_question", "args": {"questions": '[{"question":"按钮文案？"}]'}}]},
            {"type": "GENERIC", "step_index": 3, "content": "Created At: today\nA1: 提交"},
            {"type": "GENERIC", "step_index": 4, "content": "A1: PRIVATE_TOOL_OUTPUT"},
            {"type": "PLANNER_RESPONSE", "tool_calls": [{"name": "update_steps", "args": {
                "steps": '[{"status":"pending","title":"验证 UI"}]'}}]}])
        (self.ag_path.parents[2] / "design.md").write_text("PRIVATE_ARTIFACT_CONTENT")
        final = relay.create("antigravity", self.ag)
        self.assertEqual(first["id"], final["previous"])
        self.assertEqual([w["path"] for w in final["workspaces"]], [str(self.work), str(second)])
        self.assertEqual(final["target"], "codex")
        body = (relay.store() / final["id"] / "HANDOFF.md").read_text()
        for part in ("页面已生成", "按钮文案", "提交", "验证 UI", "design.md", str(packet)):
            self.assertIn(part, body)
        self.assertNotIn("PRIVATE_", body)
        self.assertEqual(self.git("status", "--porcelain", "-z"), before)
        self.assertEqual((self.work / "a").read_text(), "未提交")

    def test_old_rollout_and_torn_tail(self):
        log(self.codex_path, [self.rows[0], event("task_started"),
            event("user_message", message="keep this"), {"type": "response_item", "payload":
             {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "keep this"}]}},
            event("agent_message", message="working"), event("task_complete"),
            event("task_started"), text_item("UserMessage", "new format")])
        with self.codex_path.open("ab") as out:
            out.write(b'{"unfinished"')
        h = history("codex", self.cx)
        self.assertEqual([p[1] for p in h.users], ["keep this", "new format"])
        self.assertEqual(h.reports[-1][1], "working")

    def test_invalid_id_and_corrupt_history_do_not_publish(self):
        with self.assertRaises(ValueError):
            relay.create("antigravity", "../another")
        with self.codex_path.open("ab") as out:
            out.write(b"corrupt\n")
        with self.assertRaises(ValueError):
            relay.create("codex", self.cx)
        self.assertFalse(relay.store().exists())

    def test_redaction_and_source_isolation(self):
        body = clean('password="secret word"\nAuthorization: Bearer PRIVATETOKEN\npostgres://user:pass@db/x')
        for secret in ("secret word", "PRIVATETOKEN", "user:pass@"):
            self.assertNotIn(secret, body)
        with self.assertRaises(ValueError):
            history("antigravity", self.cx)

    def test_index_search_and_direct_id_fallback(self):
        db = self.root / "ag/conversation_summaries.db"
        db.parent.mkdir(exist_ok=True)
        with sqlite3.connect(db) as conn:
            conn.execute("create table conversation_summaries(conversation_id,title,workspace_uris,last_modified_time)")
            conn.execute("insert into conversation_summaries values (?,?,?,1)", (self.ag, "周报", "[]"))
        self.assertEqual(sessions("antigravity", "周报")[0][0], self.ag)
        self.assertFalse(sessions("antigravity", "不存在"))
        self.assertEqual(history("codex", self.cx).roots, [self.work])

    def test_desktop_dispatch(self):
        first = relay.create("codex", self.cx)
        with patch("relay.sys.platform", "darwin"), patch("relay.subprocess.run") as run:
            relay.launch(first)
            self.assertEqual(run.call_args_list[0].args[0], ["open", "-a", "Antigravity"])
            self.assertEqual(run.call_args_list[1].kwargs["input"].decode(), relay.prompt(first))
            second = dict(first, target="codex")
            relay.launch(second)
            route = urlparse(run.call_args.args[0][1])
            self.assertEqual((route.scheme, route.netloc), ("codex", "new"))
            self.assertEqual(parse_qs(route.query), {"path": [str(self.work)], "prompt": [relay.prompt(second)]})

    def test_app_reads_packets_created_before_the_migration(self):
        info = relay.create("codex", self.cx)
        folder = relay.store() / info["id"]
        del info["title"]
        (folder / "packet.json").write_text(json.dumps(info))
        doc = folder / "HANDOFF.md"
        doc.write_text("# Existing handoff\n\nSaved before the GUI was installed.")
        row, = relay.packets()
        self.assertEqual(row["title"], "Existing handoff")
        self.assertEqual(row["path"], str(doc))
        self.assertEqual(row["prompt"], relay.prompt(info))
        self.assertNotIn("title", relay.load_packet(info["id"]))

    def test_gui_lists_the_workspace_of_both_adapters(self):
        for cwd in (str(self.work), json.dumps([self.work.as_uri()])):
            row = relay.session_row((self.cx, "同名会话", cwd, "unused"))
            self.assertEqual(row, {"id": self.cx, "title": "同名会话", "workspace": str(self.work)})


if __name__ == "__main__":
    unittest.main()
