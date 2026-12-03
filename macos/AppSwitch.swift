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
        Window("AppSwitch", id: "main") {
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
    @ViewState private var apps: [Tool] = []
    @ViewState private var route: Route?
    @ViewState private var selectedPacket: Packet?
    @ViewState private var packets: [Packet] = []
    @ViewState private var alert: String?
    @ViewState private var isCreating = false
    @ViewState private var reload = 0

    private var appsByID: [String: Tool] { Dictionary(uniqueKeysWithValues: apps.map { ($0.id, $0) }) }

    var body: some View {
        VStack(spacing: 0) {
            workspaceContent
            Divider()
            QuotaStatusBar(apps: apps)
        }
    }

    private var workspaceContent: some View {
        HStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 5) {
                HStack(spacing: 9) {
                    AppSwitchMark()
                        .frame(width: 31, height: 31)
                    Text("AppSwitch").font(.system(size: 18, weight: .semibold))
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
                    PacketDetail(packet: packet, apps: appsByID, back: { selectedPacket = nil }, onError: report)
                        .id(packet.id)
                } else if page == .new {
                    if let route = Binding($route) {
                        NewHandoff(apps: apps, route: route, packets: packets, busy: $isCreating, onCreate: { packet in
                            packets.insert(packet, at: 0)
                            page = .history
                            selectedPacket = packet
                            reload += 1
                        }, onError: report)
                    } else {
                        ProgressView().controlSize(.small)
                    }
                } else {
                    PacketList(packets: packets, apps: appsByID, onSelect: { selectedPacket = $0 },
                               onRefresh: { reload += 1 })
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .padding(26)
        }
        .background(Color(nsColor: .windowBackgroundColor))
        .task {
            do {
                let result = try await Relay.read([Tool].self, ["apps"])
                guard let source = result.first, let target = result.dropFirst().first else {
                    throw Relay.Failure(message: "交接引擎至少需要提供两个应用。")
                }
                apps = result
                route = Route(source: source, target: target)
            } catch {
                if !Task.isCancelled { report(error) }
            }
        }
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
    let tool: Tool?

    private var appIcon: NSImage? {
        guard let identifier = tool?.bundleIdentifier,
              let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: identifier) else { return nil }
        return NSWorkspace.shared.icon(forFile: url.path)
    }

    private var tint: Color {
        switch tool?.tint {
        case "mint": mint
        case "blue": .blue
        default: ink
        }
    }

    var body: some View {
        Group {
            if let appIcon {
                Image(nsImage: appIcon)
                    .renderingMode(.original)
                    .resizable()
                    .scaledToFit()
                    .frame(width: 35, height: 35)
            } else {
                Image(systemName: tool?.symbol ?? "app")
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundStyle(tint)
                    .frame(width: 35, height: 35)
                    .background(tint.opacity(0.12), in: RoundedRectangle(cornerRadius: 10))
            }
        }
        .accessibilityHidden(true)
    }
}

struct AppSwitchMark: View {
    var body: some View {
        Canvas { context, size in
            let s = min(size.width, size.height) / 100.0
            let leftCorners: [(CGPoint, CGFloat)] = [
                (CGPoint(x: 18 * s, y: 21 * s), 11 * s),
                (CGPoint(x: 58 * s, y: 21 * s), 3.2 * s),
                (CGPoint(x: 40 * s, y: 67 * s), 6 * s),
                (CGPoint(x: 18 * s, y: 67 * s), 10 * s),
            ]
            let rightCorners = leftCorners.map { (CGPoint(x: 100 * s - $0.0.x, y: 100 * s - $0.0.y), $0.1) }
            let leftPath = roundedPolygonPath(leftCorners)
            let rightPath = roundedPolygonPath(rightCorners)

            context.fill(
                leftPath,
                with: .linearGradient(
                    Gradient(colors: [
                        Color(red: 0.48, green: 0.44, blue: 1.00),
                        Color(red: 0.34, green: 0.29, blue: 0.85),
                    ]),
                    startPoint: CGPoint(x: 18 * s, y: 21 * s),
                    endPoint: CGPoint(x: 58 * s, y: 67 * s)
                )
            )
            context.fill(
                rightPath,
                with: .linearGradient(
                    Gradient(colors: [
                        Color(red: 0.42, green: 0.96, blue: 0.79),
                        Color(red: 0.20, green: 0.78, blue: 0.61),
                    ]),
                    startPoint: CGPoint(x: 42 * s, y: 33 * s),
                    endPoint: CGPoint(x: 82 * s, y: 79 * s)
                )
            )
        }
        .background(
            LinearGradient(
                colors: [
                    Color(red: 0.17, green: 0.19, blue: 0.30),
                    Color(red: 0.07, green: 0.08, blue: 0.14),
                ],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            ),
            in: RoundedRectangle(cornerRadius: 9)
        )
        .overlay(
            RoundedRectangle(cornerRadius: 9)
                .strokeBorder(Color(red: 0.65, green: 0.70, blue: 0.92).opacity(0.22), lineWidth: 0.8)
        )
    }

    private func roundedPolygonPath(_ corners: [(CGPoint, CGFloat)]) -> Path {
        Path { path in
            let count = corners.count
            let last = corners[count - 1].0
            let first = corners[0].0
            path.move(to: CGPoint(x: (last.x + first.x) / 2, y: (last.y + first.y) / 2))
            for i in 0..<count {
                let current = corners[i]
                let next = corners[(i + 1) % count].0
                path.addArc(tangent1End: current.0, tangent2End: next, radius: current.1)
            }
            path.closeSubpath()
        }
    }
}
