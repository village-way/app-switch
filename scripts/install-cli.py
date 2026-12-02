#!/usr/bin/env python3
"""Install optional command and skill links. Relocate the previous install explicitly."""
import argparse
import os
from pathlib import Path
from uuid import uuid4

parser = argparse.ArgumentParser()
parser.add_argument("--migrate-from", type=Path, help="replace links into the former agent-relay checkout")
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
old = args.migrate_from.resolve() if args.migrate_from else None
codex = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
entries = {
    Path.home() / ".local/bin/agent-relay": (root / "relay/relay.py", "relay.py"),
    codex / "skills/desktop-handoff": (root / "desktop-handoff", "desktop-handoff"),
    Path.home() / ".gemini/config/skills/desktop-handoff": (root / "desktop-handoff", "desktop-handoff"),
}
for dest, (src, legacy) in entries.items():
    expected = [src] + ([old / legacy] if old else [])
    if (dest.exists() or dest.is_symlink()) and not (dest.is_symlink() and dest.resolve() in expected):
        raise SystemExit(f"安装位置已有其他内容：{dest}")
for dest, (src, _) in entries.items():
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.is_symlink() or dest.resolve() != src:
        temp = dest.with_name(".app-switch-" + uuid4().hex)
        temp.symlink_to(src, target_is_directory=src.is_dir())
        temp.replace(dest)
    print(dest)
