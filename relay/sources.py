"""Local, read-only adapters for explicitly selected desktop sessions."""
import json
import os
import re
import sqlite3
from collections import Counter, deque
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse
from uuid import UUID


def identifier(value):
    try:
        return str(UUID(value))
    except (ValueError, AttributeError):
        raise ValueError("需要完整的会话或交接 UUID") from None


def codex_home():
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()


def ag_home():
    return Path(os.environ.get("ANTIGRAVITY_HOME", Path.home() / ".gemini/antigravity")).expanduser()


def db_rows(path, sql, args=()):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return list(db.execute(sql, args))


def sessions(source, query="", sid=None, limit=20):
    """Search metadata only. Exact-ID recovery can also work without an index."""
    if source == "codex":
        files = sorted(codex_home().glob("state_*.sqlite"), key=lambda p: p.stat().st_mtime, reverse=True)
        for db in files:
            cols = {r[1] for r in db_rows(db, "pragma table_info(threads)")}
            if not {"id", "cwd", "title", "updated_at", "rollout_path"} <= cols:
                continue
            title = "coalesce(nullif(name,''),title)" if "name" in cols else "title"
            sql = "select id," + title + ",cwd,rollout_path from threads"
            break
        else:
            db = None
    else:
        db = ag_home() / "conversation_summaries.db"
        title = "title"
        sql = "select conversation_id,title,workspace_uris,'' from conversation_summaries"
    if db and db.is_file():
        key = "id" if source == "codex" else "conversation_id"
        order = "updated_at" if source == "codex" else "last_modified_time"
        where = key + "=?" if sid else "instr(lower(" + title + "),lower(?))>0"
        rows = db_rows(db, sql + " where " + where + " order by " + order + " desc limit ?", (sid or query, limit))
        return [(r[0], r[1] or r[0], r[2], r[3]) for r in rows]
    return []


def records(path):
    with path.open("rb") as stream:
        for number, line in enumerate(stream, 1):
            try:
                value = json.loads(line)
            except (ValueError, UnicodeError):
                if not line.endswith(b"\n"):
                    return  # A live writer may still be appending the last record.
                raise ValueError(f"无法读取记录 {path.name} 第 {number} 行") from None
            if isinstance(value, dict):
                yield value


def decoded(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def local_path(value):
    if not isinstance(value, str) or not value or "\0" in value:
        return None
    if value.startswith("file:"):
        uri = urlparse(value)
        if uri.netloc not in ("", "localhost"):
            return None
        value = unquote(uri.path)
    p = Path(value)
    return p if p.is_absolute() else None


def strings(parts):
    return "\n".join(v["text"] for v in parts if isinstance(v, dict)
                     and str(v.get("type")).lower() in ("text", "input_text", "output_text")
                     and isinstance(v.get("text"), str))


def clean(value):
    value = re.sub(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*\x07)", "", value)
    value = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", value.replace("\r\n", "\n"))
    value = re.sub(r"-----BEGIN [^\n]*PRIVATE KEY-----.*?(?:-----END [^\n]*PRIVATE KEY-----|\Z)", "[已遮盖私钥]", value, flags=re.S)
    value = re.sub(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}", r"\1 [已遮盖]", value)
    value = re.sub(r"(?i)(://[^/\s:@]+:)[^@\s/]+@", r"\1[已遮盖]@", value)
    value = re.sub(r"""(?i)(["']?(?:[\w.-]*(?:api[_-]?key|password|passwd|access[_-]?token|refresh[_-]?token|client[_-]?secret)|token|secret|密码|密钥)["']?\s*[:=：]\s*)(?:"[^"\n]*"|'[^'\n]*'|[^\s,;}\]]+)""", r"\1[已遮盖]", value)
    return re.sub(r"\b(?:sk-[\w-]{14,}|glpat-[\w-]{10,}|gh[pousr]_[\w]{15,}|AIza[\w-]{30,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)\b", "[已遮盖]", value).strip()


@dataclass
class History:
    title: str
    path: Path
    roots: list = field(default_factory=list)
    dirs: Counter = field(default_factory=Counter)
    edits: Counter = field(default_factory=Counter)
    users: list = field(default_factory=list)
    reports: deque = field(default_factory=lambda: deque(maxlen=8))
    plan: str = ""
    stop: str = ""
    artifacts: list = field(default_factory=list)
    prior: str = ""
    activity: deque = field(default_factory=lambda: deque(maxlen=8))
    operations: deque = field(default_factory=lambda: deque(maxlen=10))

    def user(self, text, stamp):
        if "## My request:" in text and text.lstrip().startswith(("# Files mentioned", "## Referenced chats")):
            preamble, text = text.split("## My request:", 1)
            for value in re.findall(r"^## [^\n]+?: (/[^\n]+)$", preamble, re.M):
                self.artifacts.append(Path(value.strip()))
        if text.lstrip().startswith(("# AGENTS.md instructions for ", "<environment_context>", "<turn_aborted>", "<subagent_notification>")):
            return
        text = clean(text)
        if text:
            marker = re.match(r"^\[agent-relay ([0-9a-f-]{36})\]", text)
            if marker:
                self.prior = identifier(marker[1])
            self.users.append((stamp, text))

    def directory(self, value, file=False):
        p = local_path(value)
        if p:
            if file:
                self.edits[p.parent] += 1
            else:
                self.dirs[p] += 1

    def report(self, text, stamp):
        if text and text.strip():
            self.reports.append((stamp, clean(text)))

    def update_plan(self, args):
        if isinstance(args, dict) and isinstance(args.get("plan"), list):
            self.plan = "\n".join(f"- [{s.get('status','?')}] {s.get('step','')}"
                                  for s in args["plan"] if isinstance(s, dict))


def codex_history(sid, title, path, cwd):
    h = History(title, path)
    legacy = []
    modern_roles = set()

    def flush():
        # Older formats mirror the same message in event_msg and response_item.
        seen = set()
        for role, text, stamp in legacy:
            if role not in modern_roles and (role, text) not in seen:
                (h.user if role == "user" else h.report)(text, stamp)
                seen.add((role, text))
        legacy.clear()

    for row in records(path):
        typ, p, stamp = row.get("type"), row.get("payload") or {}, row.get("timestamp", "")
        k = p.get("type")
        if typ == "session_meta":
            if (p.get("id") or p.get("session_id")) not in (None, sid):
                raise ValueError("会话文件的 ID 与选择不符")
            cwd = p.get("cwd") or cwd
        elif typ == "event_msg" and k == "task_started":
            flush()
            modern_roles.clear()
            h.stop = ""
        elif typ == "event_msg" and k == "item_completed":
            i = p.get("item") or {}
            kind = i.get("type")
            if kind in ("UserMessage", "AgentMessage"):
                modern_roles.add("user" if kind == "UserMessage" else "assistant")
                handler = h.user if kind == "UserMessage" else h.report
                handler(strings(i.get("content", [])), stamp)
                if kind == "UserMessage":
                    for v in i.get("content", []):
                        if v.get("type") == "local_image" and (p_image := local_path(v.get("path"))):
                            h.artifacts.append(p_image)
            elif kind == "Plan":
                h.plan = clean(i.get("text", ""))
            elif kind == "CommandExecution":
                h.directory(i.get("cwd"))
            elif kind == "FileChange":
                changes = i.get("changes") or {}
                for change in changes:
                    h.directory(change if isinstance(change, str) else change.get("path"), file=True)
            elif kind == "McpToolCall" and i.get("tool") == "update_running_summary":
                args = decoded(i.get("arguments"))
                if isinstance(args, dict) and isinstance(args.get("labels"), list):
                    h.activity.append(" / ".join(str(v) for v in args["labels"]))
            elif kind == "McpToolCall" and i.get("tool") == "update_plan":
                h.update_plan(decoded(i.get("arguments")))
        elif typ == "event_msg" and k in ("user_message", "agent_message"):
            legacy.append(("user" if k == "user_message" else "assistant", p.get("message", ""), stamp))
        elif typ == "response_item" and k == "message" and p.get("role") in ("user", "assistant"):
            legacy.append((p["role"], strings(p.get("content", [])), stamp))
        elif typ == "response_item" and k == "function_call" and p.get("name") == "exec_command":
            args = decoded(p.get("arguments"))
            if isinstance(args, dict):
                h.directory(args.get("workdir"))
        elif typ == "response_item" and k == "function_call" and p.get("name") == "update_plan":
            h.update_plan(decoded(p.get("arguments")))
        elif typ == "event_msg" and k in ("task_complete", "error", "turn_aborted"):
            error = p.get("error") or p.get("message")
            if isinstance(error, dict):
                error = error.get("message")
            h.stop = clean(error) if isinstance(error, str) else ("用户中断" if k == "turn_aborted" else "")
    flush()
    if local_path(cwd):
        h.roots.append(local_path(cwd))
    return h


def ag_history(title, path, cwd):
    h = History(title, path)
    expected = {}
    roots = decoded(cwd)
    if isinstance(roots, list):
        h.roots.extend(p for v in roots if (p := local_path(v)))
    for row in records(path):
        kind = row.get("type")
        body = row.get("content") or ""
        stamp = row.get("created_at", "")
        step = row.get("step_index")
        if kind == "USER_INPUT":
            if "<USER_REQUEST>" in body:
                body = body.partition("<USER_REQUEST>")[2].partition("</USER_REQUEST>")[0]
            body = re.split(r"<(?:ADDITIONAL_METADATA|USER_SETTINGS_CHANGE)>", body)[0]
            h.user(body, stamp)
            h.stop = ""
            for media in row.get("media", []):
                if isinstance(media, dict) and (p_media := local_path(media.get("uri"))):
                    h.artifacts.append(p_media)
        elif kind == "PLANNER_RESPONSE":
            h.report(body, stamp)
            for offset, call in enumerate(row.get("tool_calls", []), 1):
                args = call.get("args") or {}
                name = call.get("name")
                if name in ("write_file", "edit_file"):
                    p_file = local_path(decoded(args.get("Path")))
                    if p_file:
                        h.directory(str(p_file), file=True)
                        h.operations.append(name + " " + str(p_file))
                elif name == "run_command":
                    h.directory(decoded(args.get("Cwd")))
                    label = decoded(args.get("toolSummary"))
                    if isinstance(label, str):
                        h.operations.append("run_command · " + clean(label))
                elif name == "update_steps":
                    steps = decoded(args.get("steps"))
                    if isinstance(steps, list):
                        h.plan = "\n".join(f"- [{s.get('status', '?')}] {s.get('title','')}" for s in steps if isinstance(s, dict))
                elif name == "update_focus":
                    focus = decoded(args.get("focus"))
                    if isinstance(focus, str):
                        h.activity.append(clean(focus))
                elif name == "ask_question" and isinstance(step, int):
                    questions = decoded(args.get("questions"))
                    if isinstance(questions, list):
                        expected[step + offset] = questions
        elif kind == "GENERIC" and step in expected:
            # Accept only the shaped answers for a matching ask_question call.
            answers = re.sub(r"^(?:(?:Created|Completed) At: [^\n]+\n)+", "", body)
            qs = expected.pop(step)
            for number, answer in re.findall(r"^A(\d+): ([^\n]+)$", answers, re.M):
                idx = int(number) - 1
                if 0 <= idx < len(qs) and isinstance(qs[idx], dict):
                    h.user(f"{qs[idx].get('question', '')}\n{answer}", stamp)
        elif kind in ("ERROR", "ERROR_MESSAGE"):
            h.stop = clean(body)
    brain = path.parents[2]
    h.artifacts.extend(sorted(p for p in brain.iterdir() if p.is_file() and not p.name.startswith(".")
                              and not p.name.endswith(".metadata.json")))
    return h


def history(source, sid):
    sid = identifier(sid)
    try:
        rows = sessions(source, sid=sid)
    except sqlite3.Error:
        rows = []
    _, title, cwd, stored_path = rows[0] if rows else (sid, sid, "", "")
    if source == "codex":
        path = Path(stored_path)
        if not stored_path or not path.is_file():
            matches = [p for folder in ("sessions", "archived_sessions")
                       for p in (codex_home() / folder).rglob(f"*{sid}.jsonl")]
            if len(matches) != 1:
                raise ValueError("未找到唯一的本地 Codex 会话日志，请核对 ID 和 CODEX_HOME")
            path = matches[0]
        h = codex_history(sid, title, path, cwd)
    else:
        logs = ag_home() / "brain" / sid / ".system_generated/logs"
        path = next((logs / n for n in ("transcript.jsonl", "transcript_full.jsonl")
                     if (logs / n).is_file() and (logs / n).stat().st_size), None)
        if path is None:
            raise ValueError("该 Antigravity 桌面会话没有可读的本地 transcript")
        h = ag_history(title, path, cwd)
    if not h.users and not h.reports:
        raise ValueError("会话没有可识别的公开消息，请核对日志格式")
    return h
