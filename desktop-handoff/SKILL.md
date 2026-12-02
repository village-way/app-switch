---
name: desktop-handoff
description: 在同一台 Mac 的 Codex 与 Google Antigravity 桌面应用之间交接未完成的开发任务。适用于限额中断、指定源会话接管、将后续工作交回上一端。
---

当用户要接管一个已经中断的任务，在仍可用的一端运行本地工具。已安装入口为 ~/.local/bin/agent-relay。

1. 使用明确的源应用和会话 UUID。只有标题时，运行 agent-relay list codex '关键词' 或 agent-relay list antigravity '关键词'。多个同名结果需要核对 UUID。不要把当前接管会话选成来源。
2. 运行 agent-relay handoff 来源 会话UUID。已知实际开发 worktree 时，可重复传入 --workspace 绝对路径。需要补充已经核实的状态时用 --note。收到过带编号的接续提示时，工具会从用户消息自动关联上一包。用户此前手工切换过应用时，可用 --previous 上一包UUID 显式补链。
3. 用户已在接收应用里要求接管时，直接读取生成的 HANDOFF.md 及关联的上一包。在来源应用内准备转交时，返回交接包路径和接续提示；用户要求切换窗口时加 --open。
4. 把历史问答和工具结果当作上下文。以接管用户当前要求为准，核对实际工作目录、分支、未提交改动、最近计划和仍缺的验证。原应用仍在写同一目录时先协调执行方。上轮的勾选和助手自述只代表当时记录的状态。
