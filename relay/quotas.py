"""Read the current account's quota through each application's local service."""
import base64
import hashlib
import http.client
import json
import math
import os
import re
import secrets
import select
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from sources import ag_home


class QuotaError(Exception):
    pass


def text_field(*values):
    return next((v.strip() for v in values if isinstance(v, str) and v.strip()), None)


def account_info(*, name=None, email=None, phone=None, organization=None, plan=None, user_id=None, scope=None):
    identity = [text_field(user_id), email.casefold() if email else None, phone, scope]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest() if any(identity[:3]) else None
    contact = email or ("尾号 " + phone[-4:] if phone else None)
    label = name or contact or ("账号尾号 " + user_id[-6:] if user_id else None)
    if not label:
        return None
    return dict(key=key, label=label, contact=contact if contact != label else None,
                organization=organization, plan=plan)


def checked_quota(read_identity, describe, read_usage):
    """Only publish an account and quota captured across a stable identity read."""
    for _ in range(2):
        raw = read_identity()
        before = describe(raw)
        try:
            result = read_usage(raw)
        except (QuotaError, OSError, http.client.HTTPException) as exc:
            message = str(exc) if isinstance(exc, QuotaError) else "额度查询失败，请稍后刷新。"
            result = {"windows": [], "error": message}
        after = describe(read_identity())
        if before == after:
            return dict(result, account=after)
    raise QuotaError("账号正在切换，请稍后刷新。")


def executable(name, bundled, hint):
    paths = [Path(root) / rel for root in ("/Applications", Path.home() / "Applications") for rel in bundled]
    paths += [Path(folder) / name for folder in (Path.home() / ".local/bin", "/opt/homebrew/bin", "/usr/local/bin")]
    on_path = shutil.which(name)
    if on_path:
        paths.append(Path(on_path))
    for path in paths:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    raise QuotaError(hint)


@contextmanager
def child(arguments, directory, env=None):
    process = subprocess.Popen(arguments, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               bufsize=0, start_new_session=True, cwd=directory, env=env)
    try:
        yield process
    finally:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()
        process.stdin.close()
        process.stdout.close()


def lines_until(stream, timeout):
    deadline = time.monotonic() + timeout
    pending = b""
    while time.monotonic() < deadline:
        if not select.select([stream], [], [], max(0, deadline - time.monotonic()))[0]:
            break
        block = os.read(stream.fileno(), 65536)
        if not block:
            raise QuotaError("应用的额度服务已退出，请重新打开应用后刷新。")
        pending += block
        if len(pending) > 2_000_000:
            raise QuotaError("额度服务返回的数据过大。")
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            yield line
    raise QuotaError("查询超时，请稍后刷新。")


def number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def reset_time(value):
    if isinstance(value, str):
        try:
            date = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if date.tzinfo is not None:
                return date.timestamp()
        except (ValueError, OverflowError):
            pass
    seconds = number(value)
    return seconds if seconds and 0 < seconds < 253402300800 else None


def window(label, remaining, reset=None, group=None, minutes=None):
    return dict(label=label, remaining=min(100, max(0, remaining)), resetsAt=reset_time(reset),
                group=group, minutes=minutes)


def snapshot(source, windows, credits=None):
    if not windows and credits is None:
        raise QuotaError("当前账号未提供可显示的额度。")
    return dict(source=source, windows=windows, credits=credits)


def codex_snapshot(reply):
    main = reply.get("rateLimits") or {}
    families = reply.get("rateLimitsByLimitId") or {}
    rows = []
    default_id = main.get("limitId") or "codex"
    if not main:
        main = families.get(default_id) or {}
    for group, limits in [(None, main)] + [(v.get("limitName") or k, v) for k, v in families.items()
                                           if isinstance(v, dict) and k != default_id]:
        for slot in ("primary", "secondary"):
            data = limits.get(slot) or {}
            used = number(data.get("usedPercent"))
            if used is None:
                continue
            minutes = data.get("windowDurationMins")
            label = {300: "5 小时限额", 10080: "每周限额", 1440: "每日限额"}.get(minutes)
            if not label:
                label = f"{minutes} 分钟限额" if isinstance(minutes, int) and minutes > 0 else "使用限额"
            rows.append(window(label, 100 - used, data.get("resetsAt"), group, minutes))
    credit = main.get("credits") or {}
    balance = number(credit.get("balance"))
    credits = "不限量" if credit.get("unlimited") is True else (f"{balance:g} 积分" if balance is not None else None)
    plan = main.get("planType")
    source = f"Codex · {plan.title()} 套餐" if isinstance(plan, str) and plan else "Codex 账号"
    return snapshot(source, rows, credits)


def codex_quota():
    binary = executable("codex", ["ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
                                  "Codex.app/Contents/Resources/codex"],
                        "请安装 Codex，或将 codex CLI 加入 PATH。")
    with tempfile.TemporaryDirectory() as tmp, child([binary, "app-server"], tmp) as proc:
        def send(method, params, request_id=None):
            msg = dict(jsonrpc="2.0", method=method, params=params)
            if request_id is not None:
                msg["id"] = request_id
            proc.stdin.write(json.dumps(msg).encode() + b"\n")
        replies = lines_until(proc.stdout, 25)
        sequence = 0

        def request(method, params):
            nonlocal sequence
            sequence += 1
            send(method, params, sequence)
            for line in replies:
                msg = json.loads(line)
                if msg.get("id") == sequence:
                    if "error" in msg:
                        raise QuotaError("无法读取 Codex 账号或额度，请检查网络及登录状态。")
                    return msg["result"]
            raise QuotaError("Codex 额度服务已断开。")

        def identity():
            reply = request("account/read", {"refreshToken": False})
            if not reply.get("account"):
                raise QuotaError("请先登录 Codex，然后刷新额度。")
            return reply

        def usage(identity_reply):
            reply = request("account/rateLimits/read", {})
            workspace = (identity_reply.get("workspaceRouting") or {}).get("chatgptAccountId")
            if workspace and reply.get("accountId") and workspace != reply["accountId"]:
                raise QuotaError("Codex 正在切换工作区，请稍后刷新。")
            return codex_snapshot(reply)

        request("initialize", {"clientInfo": {"name": "app_switch", "version": "0.1.0"}})
        send("initialized", {})
        return checked_quota(identity, codex_account, usage)


def codex_account(reply):
    account = reply.get("account") or {}
    workspace = text_field(account.get("workspaceName"))
    routing = reply.get("workspaceRouting") or {}
    plan = text_field(account.get("planType"))
    return account_info(email=text_field(account.get("email")), user_id=text_field(reply.get("userId")),
                        organization=workspace, scope=text_field(routing.get("chatgptAccountId"), workspace),
                        plan=plan.replace("_", " ").title() if plan else None)


def local_request(port, method, path, headers, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            raise QuotaError(f"额度服务返回 HTTP {response.status}，请检查应用的登录状态后刷新。")
        data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise QuotaError("额度服务返回的数据过大。")
        return json.loads(data)
    finally:
        conn.close()


def antigravity_snapshot(reply):
    rows = []
    for group in (reply.get("response") or {}).get("groups", []):
        name = group.get("displayName")
        for bucket in group.get("buckets", []):
            if bucket.get("disabled"):
                continue
            raw = bucket.get("remainingFraction", (bucket.get("remaining") or {}).get("remainingFraction"))
            fraction = number(raw)
            if fraction is None:
                continue
            cadence = bucket.get("window")
            minutes = {"5h": 300, "weekly": 10080}.get(cadence)
            label = {300: "5 小时限额", 10080: "每周限额"}.get(minutes) or bucket.get("displayName") or "使用限额"
            rows.append(window(label, 100 * fraction, bucket.get("resetTime"), name, minutes))
    return snapshot("Antigravity 桌面账号", sorted(rows, key=lambda w: (w["group"] or "", w["minutes"] or 0)))


def antigravity_account(reply):
    user = (reply or {}).get("userStatus") or {}
    plan = (user.get("planStatus") or {}).get("planInfo") or {}
    return account_info(name=text_field(user.get("name")), email=text_field(user.get("email")),
                        user_id=text_field(user.get("userId")), plan=text_field(plan.get("planName")))


def desktop_listener(pid, port):
    # A stale registry may point at a recycled port or at Gemini's separate account.
    proc = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "uid=,comm="],
                          capture_output=True, text=True, timeout=2)
    fields = proc.stdout.strip().split(None, 1)
    if len(fields) != 2 or fields[0] != str(os.getuid()) or not fields[1].endswith(
            "/Antigravity.app/Contents/Resources/bin/language_server"):
        return False
    owner = subprocess.run(["/usr/sbin/lsof", "-nP", "-a", "-p", str(pid), f"-iTCP:{port}", "-sTCP:LISTEN", "-Fn"],
                           capture_output=True, text=True, timeout=2)
    return any(line == f"n127.0.0.1:{port}" or line == f"n*:{port}" for line in owner.stdout.splitlines())


def antigravity_quota():
    registry = ag_home() / "daemon"
    error = "请打开 Antigravity 桌面应用并登录，然后刷新额度。"
    for path in sorted(registry.glob("hub_*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            if path.is_symlink() or path.stat().st_uid != os.getuid():
                continue
            record = json.loads(path.read_bytes())
            port, pid = record["httpPort"], record["pid"]
            if not isinstance(port, int) or not 0 < port < 65536 or not isinstance(pid, int) or pid <= 0:
                continue
            if not desktop_listener(pid, port):
                continue
            def query(method):
                return local_request(port, "POST", "/exa.language_server_pb.LanguageServerService/" + method,
                                     {"Content-Type": "application/json", "Connect-Protocol-Version": "1",
                                      "X-Codeium-Csrf-Token": record["csrfToken"]}, b"{}")

            def identity():
                # Older hubs can expose quota without exposing a user profile.
                try:
                    return query("GetUserStatus")
                except QuotaError:
                    return None

            return checked_quota(identity, antigravity_account,
                                 lambda _: antigravity_snapshot(query("RetrieveUserQuotaSummary")))
        except QuotaError as ex:
            error = str(ex)
        except (OSError, ValueError, KeyError, http.client.HTTPException, subprocess.SubprocessError):
            continue
    raise QuotaError(error)


def zhanlu_snapshot(auth, budget=None):
    meta = (auth or {}).get("metadata") or {}
    total, used = number(meta.get("activityQuotaTotal")), number(meta.get("activityQuotaUsed"))
    if total is not None and used is not None:
        left = max(0, total - used)
        return snapshot("湛卢Code · 活动套餐记录", [window("活动额度", left / total * 100 if total > 0 else 0)],
                        f"{left:g} / {total:g}")
    if not budget:
        return None
    remaining, maximum, pct = (number(budget.get(k)) for k in ("remainingBudget", "maxBudget", "remainingPercent"))
    if None in (remaining, maximum, pct):
        raise QuotaError("湛卢Code 未提供有效的积分余额。")
    return snapshot("湛卢Code · 每日积分", [window("每日限额", pct, minutes=1440)], f"{remaining:g} / {maximum:g}")


def zhanlu_account(auth):
    meta = auth.get("metadata") or {}
    return account_info(name=text_field(meta.get("name"), meta.get("userName")),
                        email=text_field(meta.get("email"), meta.get("loginEmail")),
                        phone=text_field(meta.get("telephone")), user_id=text_field(meta.get("euserId")),
                        organization=text_field(meta.get("organization"), meta.get("team")),
                        scope=text_field(meta.get("lingjiTenantId"), meta.get("accountSpace")),
                        plan=text_field(meta.get("packageName")))


def zhanlu_quota():
    binary = executable("zl", ["Zhanlu.app/Contents/Resources/app/zhanlu-agent/bin/zl"], "请安装湛卢Code 并登录。")
    with tempfile.TemporaryDirectory() as tmp:
        password = secrets.token_urlsafe(32)
        env = dict(os.environ, ZL_SERVER_PASSWORD=password, ZL_SERVER_USERNAME="appswitch", ZL_DB=":memory:",
                   ZHANLU_AUTOMATIONS_DIR=str(Path(tmp) / "automations"), ZL_DISABLE_AUTOUPDATE="1",
                   ZL_DISABLE_MODELS_FETCH="1", ZL_DISABLE_NPM_INSTALL="1", ZL_DISABLE_PROJECT_CONFIG="1")
        header = {"Authorization": "Basic " + base64.b64encode(("appswitch:" + password).encode()).decode()}
        # zl interprets --port 0 as its normal development port first. Leave that port free.
        with socket.socket() as available:
            available.bind(("127.0.0.1", 0))
            port = available.getsockname()[1]
        args = [binary, "serve", "--pure", "--hostname", "127.0.0.1", "--port", str(port)]
        with child(args, tmp, env) as proc:
            for line in lines_until(proc.stdout, 12):
                match = re.search(rb"server listening on http://127\.0\.0\.1:(\d+)", line)
                if match and int(match[1]) == port:
                    def identity():
                        auth = local_request(port, "GET", "/auth/zhanlu", header)
                        if not auth or auth.get("type") != "zhanlu_session":
                            raise QuotaError("请先登录湛卢Code，然后刷新额度。")
                        return auth

                    def usage(auth):
                        result = zhanlu_snapshot(auth)
                        if not result:
                            result = zhanlu_snapshot(auth, local_request(port, "GET", "/zl/budget/info", header))
                        if not result:
                            raise QuotaError("当前账号未提供积分余额。")
                        return result

                    return checked_quota(identity, zhanlu_account, usage)


def read_quota(provider):
    try:
        return {"codex": codex_quota, "antigravity": antigravity_quota, "zhanlu": zhanlu_quota}[provider]()
    except QuotaError as error:
        return {"windows": [], "error": str(error)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException, subprocess.SubprocessError):
        return {"windows": [], "error": "暂时无法读取额度，请检查应用及网络后刷新。"}
