import AppKit
import SwiftUI

struct NewHandoff: View {
    let packets: [Packet]
    @Binding var busy: Bool
    let onCreate: (Packet) -> Void
    let onError: (Error) -> Void

    @ViewState private var source: Tool = .codex
    @ViewState private var query = ""
    @ViewState private var rows: [Session] = []
    @ViewState private var selected = ""
    @ViewState private var loaded = ""
    @ViewState private var listError = ""
    @ViewState private var revision = 0
    @ViewState private var options = false
    @ViewState private var directories: [URL] = []
    @ViewState private var note = ""
    @ViewState private var previous = ""

    private var key: String { "\(source.rawValue):\(revision):\(query)" }
    private var current: Session? { loaded == key ? rows.first { $0.id == selected } : nil }

    var body: some View {
        VStack(alignment: .leading, spacing: 17) {
            Text("新建交接").font(.system(size: 27, weight: .bold))
            HStack(spacing: 12) {
                provider(source, label: "来源应用")
                Button {
                    source = source.other
                    selected = ""
                    query = ""
                    clearOptions()
                } label: {
                    Image(systemName: "arrow.left.arrow.right").frame(width: 24, height: 24)
                }
                .buttonStyle(.borderless).accessibilityLabel("交换来源和接收应用").help("交换交接方向")
                provider(source.other, label: "接收应用")
            }
            HStack {
                Text("选择会话").font(.headline)
                Spacer()
                Button { revision += 1 } label: { Image(systemName: "arrow.clockwise") }
                    .buttonStyle(.borderless).accessibilityLabel("刷新会话").help("刷新会话")
            }
            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
                TextField("搜索会话标题或输入会话 UUID", text: $query)
                    .textFieldStyle(.plain)
                if !query.isEmpty {
                    Button { query = "" } label: { Image(systemName: "xmark.circle.fill") }
                        .buttonStyle(.plain).foregroundStyle(.secondary).accessibilityLabel("清除搜索")
                }
            }
            .padding(.horizontal, 11).frame(height: 34)
            .background(Color(nsColor: .textBackgroundColor), in: RoundedRectangle(cornerRadius: 7))
            .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(.secondary.opacity(0.22)))
            Group {
                if loaded != key {
                    ProgressView().controlSize(.small)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if rows.isEmpty {
                    VStack(spacing: 10) {
                        Image(systemName: "bubble.left.and.text.bubble.right").font(.title2)
                        Text(listError.isEmpty ? (query.isEmpty ? "暂无可读取的本地会话" : "没有匹配的会话") : listError)
                        Text("也可以在搜索框输入来源会话的完整 UUID。").font(.caption)
                    }.foregroundStyle(.secondary).frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    ScrollView {
                        LazyVStack(spacing: 3) {
                            ForEach(rows) { row in
                                Button {
                                    if selected != row.id { clearOptions() }
                                    selected = row.id
                                } label: {
                                    HStack(spacing: 12) {
                                        Image(systemName: selected == row.id ? "checkmark.circle.fill" : "bubble.left")
                                            .foregroundStyle(selected == row.id ? ink : .secondary)
                                        VStack(alignment: .leading, spacing: 4) {
                                            Text(row.title).fontWeight(.medium).lineLimit(1)
                                            Text(row.workspace.isEmpty ? row.id : row.workspace)
                                                .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                                                .truncationMode(.middle)
                                        }
                                        Spacer(minLength: 4)
                                        Text(String(row.id.prefix(8)))
                                            .font(.system(.caption2, design: .monospaced)).foregroundStyle(.secondary)
                                    }
                                    .padding(.horizontal, 12).frame(height: 49)
                                    .background(selected == row.id ? ink.opacity(0.10) : Color.clear,
                                                in: RoundedRectangle(cornerRadius: 6))
                                    .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain).help(row.title + "\n" + row.id)
                            }
                        }.padding(5)
                    }
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 9))
            Divider()
            HStack {
                Button { options = true } label: { Label("交接选项", systemImage: "slider.horizontal.3") }
                    .disabled(current == nil)
                if !directories.isEmpty || !note.isEmpty || !previous.isEmpty {
                    Text("已配置").font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                if busy { ProgressView().controlSize(.small) }
                Button("生成交接包") { create() }
                    .buttonStyle(.borderedProminent).controlSize(.large)
                    .disabled(current == nil || busy)
            }
        }
        .disabled(busy)
        .task(id: key) { await search() }
        .sheet(isPresented: $options) {
            VStack(alignment: .leading, spacing: 14) {
                Text("交接选项").font(.title2.bold())
                Text("工作目录").font(.headline)
                if directories.isEmpty {
                    Text("默认从会话识别工作目录，可手动指定多个 worktree。")
                        .font(.callout).foregroundStyle(.secondary)
                } else {
                    ScrollView {
                        VStack(alignment: .leading) {
                            ForEach(directories, id: \.self) { url in
                                HStack {
                                    Text(url.path).font(.callout).lineLimit(1).truncationMode(.middle)
                                    Spacer()
                                    Button { directories.removeAll { $0 == url } } label: { Image(systemName: "minus.circle") }
                                        .accessibilityLabel("移除 " + url.path)
                                }
                            }
                        }
                    }.frame(maxHeight: 100)
                }
                Button("选择目录…") {
                    let panel = NSOpenPanel()
                    panel.canChooseDirectories = true
                    panel.canChooseFiles = false
                    panel.allowsMultipleSelection = true
                    if panel.runModal() == .OK {
                        for url in panel.urls where !directories.contains(url) { directories.append(url) }
                    }
                }
                Picker("上一轮交接", selection: $previous) {
                    Text("从会话自动识别").tag("")
                    ForEach(packets.filter { $0.target == source }) { p in
                        Text(p.title + " · " + p.timestamp).tag(p.id)
                    }
                }
                TextField("交接备注（可选）", text: $note, axis: .vertical)
                    .textFieldStyle(.roundedBorder).lineLimit(2...5)
                HStack { Spacer(); Button("完成") { options = false }.keyboardShortcut(.defaultAction) }
            }.padding(24).frame(width: 460)
        }
    }

    private func provider(_ tool: Tool, label: String) -> some View {
        HStack(spacing: 10) {
            ToolBadge(tool: tool)
            VStack(alignment: .leading, spacing: 3) {
                Text(label).font(.caption).foregroundStyle(.secondary)
                Text(tool.name).font(.system(size: 16, weight: .semibold))
            }
            Spacer()
        }
        .padding(13)
        .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 10))
    }

    private func clearOptions() {
        directories = []
        note = ""
        previous = ""
    }

    @MainActor private func search() async {
        let request = key
        let tool = source
        let text = query.trimmingCharacters(in: .whitespacesAndNewlines)
        let uuid = UUID(uuidString: text)?.uuidString.lowercased()
        var results: [Session] = []
        var errorMessage = ""
        do {
            try await Task.sleep(nanoseconds: 150_000_000)
            if let uuid {
                results = [Session(id: uuid, title: "按会话 UUID 交接", workspace: uuid)]
            } else {
                results = try await Relay.read([Session].self, ["list", tool.rawValue, "--json", "--", text])
            }
        } catch {
            errorMessage = error.localizedDescription
        }
        guard !Task.isCancelled, key == request else { return }
        rows = results
        listError = errorMessage
        loaded = request
        if !rows.contains(where: { $0.id == selected }) {
            selected = ""
            clearOptions()
        }
    }

    private func create() {
        guard let current, !busy else { return }
        var arguments = ["handoff", source.rawValue, current.id, "--json", "--note=" + note]
        for dir in directories { arguments += ["--workspace", dir.path] }
        if !previous.isEmpty { arguments += ["--previous", previous] }
        busy = true
        Task { @MainActor in
            defer { busy = false }
            do { onCreate(try await Relay.read(Packet.self, arguments)) } catch { onError(error) }
        }
    }
}
