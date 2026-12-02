import AppKit
import SwiftUI

// Use the property wrapper when building with standalone Command Line Tools.
typealias ViewState<Value> = SwiftUI.State<Value>

let brand = Color(red: 0.34, green: 0.29, blue: 0.79)
let ink = Color(nsColor: NSColor(name: nil) { appearance in
    appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        ? NSColor(srgbRed: 0.67, green: 0.62, blue: 1, alpha: 1) : NSColor(brand)
})
let mint = Color(nsColor: NSColor(name: nil) { appearance in
    appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        ? NSColor(srgbRed: 0.40, green: 0.85, blue: 0.73, alpha: 1)
        : NSColor(srgbRed: 0.09, green: 0.47, blue: 0.39, alpha: 1)
})

enum Page { case new, history }

@main
struct AppSwitch: App {
    var body: some Scene {
        Window("App Switch", id: "main") {
            Workspace()
                .frame(minWidth: 820, minHeight: 600)
                .tint(ink)
        }
        .defaultSize(width: 960, height: 700)
        .windowResizability(.contentMinSize)
    }
}

struct Workspace: View {
    @ViewState private var page: Page = .new
    @ViewState private var selectedPacket: Packet?
    @ViewState private var packets: [Packet] = []
    @ViewState private var alert: String?
    @ViewState private var isCreating = false
    @ViewState private var reload = 0

    var body: some View {
        HStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 5) {
                HStack(spacing: 9) {
                    Image(systemName: "arrow.left.arrow.right")
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(.white).frame(width: 31, height: 31)
                        .background(brand.gradient, in: RoundedRectangle(cornerRadius: 9))
                    Text("App Switch").font(.system(size: 18, weight: .semibold))
                }
                .padding(.bottom, 27).padding(.leading, 7)
                navigation("新建交接", icon: "arrow.right.arrow.left", destination: .new)
                navigation("交接记录", icon: "tray.full", destination: .history)
                Spacer()
            }
            .padding(.horizontal, 12).padding(.top, 28)
            .frame(width: 176).background(.regularMaterial)
            Divider()
            Group {
                if let packet = selectedPacket {
                    PacketDetail(packet: packet, back: { selectedPacket = nil }, onError: report)
                        .id(packet.id)
                } else if page == .new {
                    NewHandoff(packets: packets, busy: $isCreating, onCreate: { packet in
                        packets.insert(packet, at: 0)
                        page = .history
                        selectedPacket = packet
                        reload += 1
                    }, onError: report)
                } else {
                    PacketList(packets: packets, onSelect: { selectedPacket = $0 },
                               onRefresh: { reload += 1 })
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .padding(26)
        }
        .background(Color(nsColor: .windowBackgroundColor))
        .task(id: reload) {
            do {
                let result = try await Relay.read([Packet].self, ["packets"])
                if !Task.isCancelled { packets = result }
            } catch {
                if !Task.isCancelled { report(error) }
            }
        }
        .alert("无法完成操作", isPresented: Binding(get: { alert != nil }, set: { if !$0 { alert = nil } })) {
            Button("好") { alert = nil }
        } message: { Text(alert ?? "") }
    }

    private func report(_ error: Error) {
        alert = error.localizedDescription
    }

    private func navigation(_ title: String, icon: String, destination: Page) -> some View {
        Button {
            page = destination
            selectedPacket = nil
            if destination == .history { reload += 1 }
        } label: {
            HStack(spacing: 10) {
                Image(systemName: icon).frame(width: 18)
                Text(title)
                Spacer()
            }
            .font(.system(size: 13, weight: page == destination ? .semibold : .regular))
            .padding(.horizontal, 12).frame(height: 35)
            .foregroundStyle(page == destination ? Color.primary : Color.secondary)
            .background(page == destination ? Color.primary.opacity(0.075) : Color.clear,
                        in: RoundedRectangle(cornerRadius: 8))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain).disabled(isCreating)
    }
}

struct ToolBadge: View {
    let tool: Tool

    var body: some View {
        let tint = tool == .codex ? ink : mint
        Image(systemName: tool.symbol)
            .font(.system(size: 17, weight: .semibold))
            .foregroundStyle(tint)
            .frame(width: 35, height: 35)
            .background(tint.opacity(0.12), in: RoundedRectangle(cornerRadius: 10))
    }
}
