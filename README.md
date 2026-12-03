# AppSwitch

AppSwitch 在同一台 Mac 上交接湛卢Code、Codex 和 Antigravity 的未完成会话。三个应用均可作为来源或接收端。AppSwitch 从来源应用已落盘的会话和 Git 工作目录生成交接包，即使来源应用已经关闭或触发限额，也可以生成交接。

![AppSwitch 在本机会话中选择交接任务](docs/app-switch.png)

## 使用

1. 打开 **AppSwitch**。在「新建交接」中分别选择来源和接收应用，点击中间的双向箭头可交换方向。
2. 按标题搜索并选择会话，也可以输入完整会话 ID。湛卢Code 使用 `ses_` 开头的 ID，Codex 和 Antigravity 使用 UUID。需要补充下一步、指定多个工作目录或手动关联上一轮时，打开「交接选项」。
3. 点击「生成交接包」，在窗口中预览用户决定、进度、工作目录和文件状态。
4. 接收端为 Codex 时，核对新聊天中的预填提示后发送。接收端为湛卢Code 或 Antigravity 时，AppSwitch 会打开目标应用并复制提示，在本地项目的新会话中按 ⌘V 后发送。如果交接包所列的首个工作目录仍存在，湛卢Code 会一并打开它。
5. 再次交接时，将刚才的接收端选为来源，再选任意其他接收端。保留接续提示开头的编号，AppSwitch 即可在新包中关联上一轮。「交接记录」也可重新打开以前的交接包。

上下文保存在本机的 Markdown 和 JSON 文件中，生成过程无需模型调用。接收应用使用自己的账户和额度。两端共享原工作目录，开始写入前应确认另一端已停止。当前由用户发起切换和发送。

### 查看剩余额度

窗口底部的状态栏在新建交接、交接记录和交接包预览中均可使用。状态栏和详情按各周期显示的剩余比例分色：50% 及以上为绿色，20% 至 49% 为黄色，低于 20% 为红色。点击应用名称查看该账号的姓名或邮箱、可用的组织或套餐信息，以及各周期的限额、重置时间和积分。

在来源应用切换账号后，AppSwitch 回到前台或打开额度详情时立即重新查询。窗口打开且未隐藏或最小化时每分钟自动刷新，正在查看的详情每 15 秒刷新。状态栏和详情也支持手动刷新。如果本次查询确认仍为同一账号且额度读取失败，会用灰色显示上次的记录；退出登录或无法核对账号时会清除旧余额。

- Codex 通过本机已登录的 Codex CLI 查询当前套餐的 5 小时、每周窗口及可用积分。显示的周期以账号实际返回为准。
- Antigravity 通过已打开的桌面应用读取各模型组额度。状态栏显示余量最少的模型组及其周期，详情列出各组。请先打开 Antigravity 并登录。
- 湛卢Code 使用本机已登录的官方 CLI 查询日额度和积分。活动套餐账号有本地套餐额度记录时优先显示该记录。查询使用临时本机服务、内存会话库和独立自动化目录，读取结束后关闭。

终端也可运行 `agent-relay quota codex`、`agent-relay quota antigravity` 或 `agent-relay quota zhanlu` 查看同一份结果。

## 构建 macOS App

构建需要 macOS、Apple Command Line Tools、Python 3.13 和可访问的 Python 包源。运行以下命令生成当前 Mac 架构的应用。

~~~sh
./scripts/build-app.sh
open dist/AppSwitch.app
~~~

将生成的 **AppSwitch.app** 拖到「应用程序」即可独立使用。包内含 SwiftUI 窗口、Python 运行时和交接引擎。日常使用无需运行构建脚本或安装 Python。涉及 Git 的工作目录需要本机可用的 Git。构建脚本进行本地 ad-hoc 签名。

## 本地数据与兼容性

- AppSwitch 读取湛卢Code 的本地 Agent SQLite 会话库、Codex 的本地会话目录，以及 Antigravity 的本地 brain 日志。来源会话需已保存在本机。
- 交接包继续使用原 agent-relay 的目录和编号。默认位置为 `~/.local/share/agent-relay/<UUID>/`，已有包可直接在「交接记录」查看。文件状态取自导出时刻，源码和未跟踪文件继续保留在原工作目录。
- 跨应用传递的是交接文件的本地路径。若接收端限制目录访问，可在接收端授权相应目录或手动附加 Markdown。
- 历史材料可能含内部业务信息。常见凭据格式会遮盖，可以在预览中检查内容，或从 Finder 打开 Markdown 编辑后再交接。
- 进程环境支持 `CODEX_HOME`、`ANTIGRAVITY_HOME`、`AGENT_RELAY_HOME`。湛卢Code 默认读取 `~/.local/share/zhanlu/zhanlu.db` 并识别已配置的 Agent 数据迁移位置，也可用 `ZL_DB` 指定其他本地库。Finder 启动使用该应用的 GUI 进程环境。

## 可选的命令行与 Skill

使用 App 本身无需安装这些入口。如果也希望在终端或智能体对话中发起交接，可执行：

~~~sh
python3 scripts/install-cli.py
agent-relay list zhanlu '关键词'
agent-relay handoff zhanlu '会话ID' --target codex --open
agent-relay handoff codex '会话UUID' --target zhanlu --workspace '/path/to/worktree' --open
agent-relay handoff antigravity '会话UUID' --target zhanlu --open
agent-relay open '交接包UUID'
~~~

原有安装可通过 `python3 scripts/install-cli.py --migrate-from /path/to/agent-relay` 将已有链接切换到当前仓库。CLI 使用本机 Python 3.9+。Skill 名称为 `desktop-handoff`。

省略 `--target` 时，Codex 默认交给 Antigravity，Antigravity 和湛卢Code 默认交给 Codex。

## 接入其他应用

在 [会话适配器](relay/sources.py) 中实现会话 ID 校验、搜索和读取，在 [应用注册表](relay/relay.py) 中注册这些函数、应用名称、macOS Bundle ID、备用图标和打开方式。桌面界面和 CLI 共用注册表。桌面界面优先显示已安装应用的图标。

## 验证

~~~sh
python3 -m unittest discover -s relay -v
codesign --verify --deep --strict dist/AppSwitch.app
~~~

交接设计参考了 [softaworks/session-handoff](https://github.com/softaworks/agent-toolkit/blob/main/skills/session-handoff/SKILL.md) 的检查点做法和 [grapeot/ai_session_export](https://github.com/grapeot/ai_session_export) 的本机会话导出方案。
