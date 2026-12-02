import AppKit
import SwiftUI

struct PacketList: View {
    let packets: [Packet]
    let apps: [String: Tool]
    let onSelect: (Packet) -> Void
    let onRefresh: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack {
                Text("交接记录").font(.system(size: 27, weight: .bold))
                Spacer()
                Button(action: onRefresh) { Image(systemName: "arrow.clockwise") }
                    .buttonStyle(.borderless).accessibilityLabel("刷新记录")
            }
            if packets.isEmpty {
                VStack(spacing: 12) {
                    Image(systemName: "tray").font(.largeTitle)
                    Text("还没有保存的交接包")
                }
                .foregroundStyle(.secondary).frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ScrollView {
                    LazyVStack(spacing: 7) {
                        ForEach(packets) { packet in
                            Button { onSelect(packet) } label: {
                                HStack(spacing: 13) {
                                    ToolBadge(tool: apps[packet.target])
                                    VStack(alignment: .leading, spacing: 5) {
                                        Text(packet.title).fontWeight(.medium).lineLimit(1)
                                        Text("\(apps[packet.source]?.name ?? packet.source) → \(apps[packet.target]?.name ?? packet.target)  ·  \(packet.timestamp)")
                                            .font(.caption).foregroundStyle(.secondary)
                                    }
                                    Spacer()
                                    Image(systemName: "chevron.right").foregroundStyle(.tertiary)
                                }
                                .padding(13).background(Color(nsColor: .controlBackgroundColor),
                                                        in: RoundedRectangle(cornerRadius: 9))
                                .contentShape(Rectangle())
                            }.buttonStyle(.plain)
                        }
                    }
                }
            }
        }.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }
}

struct PacketDetail: View {
    let packet: Packet
    let apps: [String: Tool]
    let back: () -> Void
    let onError: (Error) -> Void
    @ViewState private var text = ""
    @ViewState private var status = ""
    @ViewState private var opening = false

    private var sourceName: String { apps[packet.source]?.name ?? packet.source }
    private var targetName: String { apps[packet.target]?.name ?? packet.target }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Button(action: back) { Label("交接记录", systemImage: "chevron.left") }
                .buttonStyle(.borderless)
            Text(packet.title).font(.system(size: 23, weight: .bold)).lineLimit(2)
            HStack {
                Text("\(sourceName) → \(targetName)")
                Text("·")
                Text(packet.timestamp)
                Spacer()
                Button("在 Finder 显示") {
                    NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: packet.path)])
                }.buttonStyle(.borderless)
            }.font(.callout).foregroundStyle(.secondary)
            DocumentPreview(text: text)
                .clipShape(RoundedRectangle(cornerRadius: 9))
                .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(.secondary.opacity(0.15)))
            if !status.isEmpty {
                Text(status).font(.callout).foregroundStyle(.secondary)
            }
            HStack {
                Button {
                    let board = NSPasteboard.general
                    board.clearContents()
                    if board.setString(packet.prompt, forType: .string) { status = "接续提示已复制。" }
                } label: { Label("复制接续提示", systemImage: "doc.on.doc") }
                Spacer()
                Button("打开 " + targetName) { launch() }
                    .buttonStyle(.borderedProminent).controlSize(.large).disabled(opening || text.isEmpty)
            }
        }
        .task(id: packet.path) {
            do { text = try String(contentsOfFile: packet.path, encoding: .utf8) }
            catch { text = ""; onError(error) }
        }
    }

    private func launch() {
        opening = true
        Task { @MainActor in
            defer { opening = false }
            do {
                status = try await Relay.read(String.self, ["open", packet.id, "--json"])
            } catch { onError(error) }
        }
    }
}

struct DocumentPreview: NSViewRepresentable {
    let text: String

    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSTextView.scrollableTextView()
        if let view = scroll.documentView as? NSTextView {
            view.isEditable = false
            view.isSelectable = true
            view.textContainerInset = NSSize(width: 15, height: 14)
            view.setAccessibilityLabel("交接包预览")
        }
        return scroll
    }

    func makeCoordinator() -> Coordinator { Coordinator() }
    class Coordinator { var lastText: String? }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard context.coordinator.lastText != text, let view = scroll.documentView as? NSTextView else { return }
        context.coordinator.lastText = text
        let result = NSMutableAttributedString()
        for line in text.components(separatedBy: .newlines) {
            var value = line
            var font = NSFont.systemFont(ofSize: 13)
            var color = NSColor.labelColor
            if line.hasPrefix("### ") || line.hasPrefix("## ") || line.hasPrefix("# ") {
                value = String(line.drop(while: { $0 == "#" }).dropFirst())
                font = .systemFont(ofSize: line.hasPrefix("# ") ? 18 : 14, weight: .semibold)
            } else if line.hasPrefix("> ") {
                value = String(line.dropFirst(2))
            } else if line.hasPrefix("    ") {
                font = .monospacedSystemFont(ofSize: 11, weight: .regular)
                color = .secondaryLabelColor
            }
            result.append(NSAttributedString(string: value + "\n", attributes: [.font: font, .foregroundColor: color]))
        }
        view.textStorage?.setAttributedString(result)
        view.scrollToBeginningOfDocument(nil)
    }
}
