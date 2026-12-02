import json
import io
import os
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import relay
from relay import history, sessions
from sources import clean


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
                                           "AGENT_RELAY_HOME": str(self.root / "relay"),
                                           "XDG_DATA_HOME": str(self.root / "xdg-data"),
                                           "XDG_STATE_HOME": str(self.root / "xdg-state"),
                                           "ZL_DB": ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.cx, self.ag = str(uuid4()), str(uuid4())
        self.zl = "ses_0123456789abABCDEF12345678"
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

    def zhanlu_db(self, path=None, prior_prompt=None):
        path = path or self.root / "xdg-data/zhanlu/zhanlu.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as db:
            db.executescript("""
                create table session(id text primary key, title text, directory text, time_updated integer);
                create table message(id text primary key, session_id text, time_created integer, data text);
                create table part(id text primary key, message_id text, session_id text, data text);
                create table todo(session_id text, status text, content text, position integer);
            """)
            db.execute("insert into session values (?,?,?,?)", (self.zl, "湛卢 UI 验证", str(self.work), 1))
            messages = [
                ("msg_1", "user", [
                    {"type": "text", "text": "PRIVATE_SYNTHETIC", "synthetic": True},
                    {"type": "text", "text": prior_prompt or "核对发布清单"},
                    {"type": "text", "text": "保留现有改动"},
                    {"type": "file", "url": (self.work / "design.md").as_uri()},
                ], {}),
                ("msg_2", "assistant", [
                    {"type": "reasoning", "text": "PRIVATE_THINK"},
                    {"type": "tool", "state": {"output": "PRIVATE_TOOL_OUTPUT"}},
                    {"type": "text", "text": "PRIVATE_IGNORED", "ignored": True},
                    {"type": "text", "text": "清单已更新"},
                ], {"error": {"data": {"message": "输出额度已用完"}}}),
            ]
            for index, (message_id, role, parts, fields) in enumerate(messages):
                metadata = json.dumps({"role": role, **fields})
                db.execute("insert into message values (?,?,?,?)",
                           (message_id, self.zl, 1730000000000 + index, metadata))
                for number, part in enumerate(parts):
                    db.execute("insert into part values (?,?,?,?)",
                               (f"{message_id}_{number}", message_id, self.zl, json.dumps(part)))
            db.execute("insert into todo values (?,?,?,?)", (self.zl, "pending", "验证新窗口", 0))
        return path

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
        with self.assertRaises(ValueError):
            history("zhanlu", self.cx)
        with self.assertRaises(ValueError):
            history("codex", self.zl)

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
            run.reset_mock()
            third = dict(first, target="zhanlu")
            relay.launch(third)
            self.assertEqual(run.call_args_list[0].args[0], ["open", "-b", "Ecloud.Zhanlu", str(self.work)])
            self.assertEqual(run.call_args_list[1].kwargs["input"].decode(), relay.prompt(third))

    def test_all_six_routes_and_same_app_rejection(self):
        self.zhanlu_db()
        log(self.ag_path, [{"type": "USER_INPUT", "content": "Antigravity 的任务"}])
        identifiers = {"codex": self.cx, "antigravity": self.ag, "zhanlu": self.zl}
        for source, sid in identifiers.items():
            for target in identifiers.keys() - {source}:
                with self.subTest(source=source, target=target):
                    info = relay.create(source, sid, target=target)
                    self.assertEqual(relay.load_packet(info["id"]), info)
                    self.assertEqual((info["source"], info["target"], info["session"]), (source, target, sid))
            with self.assertRaisesRegex(ValueError, "请选择不同的"):
                relay.create(source, sid, target=source)

    def test_zhanlu_source_preserves_context_and_links_earlier_packet(self):
        first = relay.create("codex", self.cx, target="zhanlu")
        path = self.zhanlu_db(prior_prompt=relay.prompt(first))
        before = path.read_bytes()
        self.assertEqual(sessions("zhanlu", "UI")[0][:3], (self.zl, "湛卢 UI 验证", str(self.work)))
        self.assertEqual(sessions("zhanlu", self.zl), sessions("zhanlu"))
        output = io.StringIO()
        with redirect_stdout(output):
            relay.main(["handoff", "zhanlu", self.zl, "--target", "antigravity", "--json"])
        row = json.loads(output.getvalue())
        self.assertEqual(row["previous"], first["id"])
        self.assertEqual(row["target"], "antigravity")
        document = Path(row["path"]).read_text()
        for text in ("保留现有改动", "清单已更新", "输出额度已用完", "验证新窗口", "design.md", str(self.work)):
            self.assertIn(text, document)
        self.assertNotIn("PRIVATE_", document)
        self.assertEqual(path.read_bytes(), before)
        with self.assertRaisesRegex(ValueError, "上一包的接收端"):
            relay.create("codex", self.cx, previous=first["id"], target="antigravity")

    def test_zhanlu_migrated_and_explicit_database_locations(self):
        active = self.root / "moved"
        path = self.zhanlu_db(active / "data/zhanlu.db")
        control = self.root / "xdg-state/zhanlu/storage-location"
        control.mkdir(parents=True)
        (control / "location.json").write_text(json.dumps({"active": {"root": str(active), "id": "volume"}}))
        marker = active / ".zhanlu-storage-id"
        marker.write_text("volume")
        self.assertEqual(history("zhanlu", self.zl).path, path)
        marker.write_text("another-volume")
        with self.assertRaisesRegex(ValueError, "迁移存储卷不可用"):
            sessions("zhanlu")
        with patch.dict(os.environ, {"ZL_DB": str(path)}):
            self.assertEqual(sessions("zhanlu")[0][0], self.zl)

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
