# App Switch

在同一台 Mac 上，将未完成的开发会话从 Codex 交给 Google Antigravity，或将进度交回 Codex。App 从来源应用已落盘的会话和 Git 工作目录生成交接包。即使来源应用已经关闭或触发限额，也可以生成交接。

![App Switch 在本机会话中选择交接任务](docs/app-switch.png)

## 使用

1. 打开 **App Switch**。在「新建交接」中核对来源和接收应用，点击中间的双向箭头可交换方向。
2. 按标题搜索并选择会话。已知完整会话 UUID 时也可直接输入。需要补充下一步、指定多个工作目录或手动关联上一轮时，打开「交接选项」。
3. 点击「生成交接包」，在窗口中预览用户决定、进度、工作目录和文件状态。
4. 点击「打开 Codex」，核对新聊天中的预填提示后发送。点击「打开 Antigravity」会打开该 App 并复制提示，在对应本地项目的新对话里按 ⌘V 发送。
5. 再次遇到限额时，交换方向并选择刚中断的会话。保留接续提示开头的编号，App 即可在新包中关联上一轮。「交接记录」也可重新打开以前的交接包。

上下文保存在本机的 Markdown 和 JSON 文件中，生成过程无需模型调用。接收应用使用自己的账户和额度。两端共享原工作目录，开始写入前应确认另一端已停止。当前由用户发起切换和发送。

## 构建 macOS App

构建需要 macOS、Apple Command Line Tools、Python 3.13 和可访问的 Python 包源。运行以下命令生成当前 Mac 架构的应用。

~~~sh
./scripts/build-app.sh
open "dist/App Switch.app"
~~~

将生成的 **App Switch.app** 拖到「应用程序」即可独立使用。包内含 SwiftUI 窗口、Python 运行时和交接引擎。日常使用无需运行构建脚本或安装 Python；涉及 Git 的工作目录需要本机可用的 Git。构建脚本进行本地 ad-hoc 签名。

## 本地数据与兼容性

- 默认读取 Codex 的本地会话目录和 Antigravity Desktop 的 brain 日志。来源应用应至少在本机保存过一次会话。
- 交接包继续使用原 agent-relay 的目录和编号。默认位置为 `~/.local/share/agent-relay/<UUID>/`，已有包可直接在「交接记录」查看。文件状态取自导出时刻，源码和未跟踪文件继续保留在原工作目录。
- 跨应用传递的是交接文件的本地路径。若接收端限制目录访问，可在接收端授权相应目录或手动附加 Markdown。
- 历史材料可能含内部业务信息。常见凭据格式会遮盖，可以在预览中检查内容，或从 Finder 打开 Markdown 编辑后再交接。
- 进程环境支持 `CODEX_HOME`、`ANTIGRAVITY_HOME`、`AGENT_RELAY_HOME`。Finder 启动使用该应用的 GUI 进程环境。

## 可选的命令行与 Skill

使用 App 本身无需安装这些入口。如果也希望在终端或智能体对话中发起交接，可执行：

~~~sh
python3 scripts/install-cli.py
agent-relay list codex '关键词'
agent-relay handoff codex '会话UUID' --open
agent-relay handoff antigravity '会话UUID' --workspace '/path/to/worktree' --open
agent-relay open '交接包UUID'
~~~

原有安装可通过 `python3 scripts/install-cli.py --migrate-from /path/to/agent-relay` 将已有链接切换到当前仓库。CLI 使用本机 Python 3.9+。Skill 名称为 `desktop-handoff`。

## 验证

~~~sh
python3 -m unittest discover -s relay -v
codesign --verify --deep --strict "dist/App Switch.app"
~~~

交接设计参考了 [softaworks/session-handoff](https://github.com/softaworks/agent-toolkit/blob/main/skills/session-handoff/SKILL.md) 的检查点做法和 [grapeot/ai_session_export](https://github.com/grapeot/ai_session_export) 的本机会话导出方案。
