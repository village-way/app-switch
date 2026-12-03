import SwiftUI

private enum QuotaLevel {
    case ample, medium, low

    init(_ percent: Double) {
        if percent >= 50 { self = .ample }
        else if percent >= 20 { self = .medium }
        else { self = .low }
    }

    var title: String {
        switch self {
        case .ample: "充足"
        case .medium: "中等"
        case .low: "偏低"
        }
    }

    var color: Color {
        Color(nsColor: NSColor(name: nil) { appearance in
            let dark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            switch self {
            case .ample: return dark ? NSColor(srgbRed: 0.42, green: 0.86, blue: 0.56, alpha: 1)
                                     : NSColor(srgbRed: 0.08, green: 0.42, blue: 0.20, alpha: 1)
            case .medium: return dark ? NSColor(srgbRed: 1, green: 0.84, blue: 0.31, alpha: 1)
                                      : NSColor(srgbRed: 0.52, green: 0.39, blue: 0.01, alpha: 1)
            case .low: return dark ? NSColor(srgbRed: 1, green: 0.49, blue: 0.48, alpha: 1)
                                   : NSColor(srgbRed: 0.76, green: 0.16, blue: 0.18, alpha: 1)
            }
        })
    }
}

private struct QuotaWindow: Decodable {
    let label: String
    let remaining: Double
    let resetsAt: TimeInterval?
    let group: String?
    let minutes: Int?

    var percent: String {
        if remaining > 0 && remaining < 1 { return "<1%" }
        if remaining > 99 && remaining < 100 { return ">99%" }
        return "\(Int(remaining.rounded()))%"
    }

    var level: QuotaLevel { QuotaLevel(remaining.rounded()) }

    var compactLabel: String {
        switch minutes {
        case 300: return "5h"
        case 10080: return "周"
        case 1440: return "日"
        default: return label
        }
    }

    var groupName: String? {
        switch group {
        case "Gemini Models": return "Gemini"
        case "Claude and GPT models": return "Claude / GPT"
        default: return group
        }
    }
}

private struct QuotaAccount: Decodable {
    let key: String?
    let label: String
    let contact: String?
    let organization: String?
    let plan: String?
}

private struct QuotaSnapshot: Decodable {
    let source: String?
    let windows: [QuotaWindow]
    let credits: String?
    let error: String?
    let account: QuotaAccount?

    // Show both windows from the same pool. Codex's base quota takes precedence over model extras.
    var featured: [QuotaWindow] {
        let base = windows.filter { $0.group == nil }
        if !base.isEmpty { return Array(base.prefix(2)) }
        guard let tightest = windows.min(by: { $0.remaining < $1.remaining }) else { return [] }
        return Array(windows.filter { $0.group == tightest.group }.prefix(2))
    }
}

private struct QuotaEntry {
    var snapshot: QuotaSnapshot?
    var account: QuotaAccount?
    var updated: Date?
    var error: String?
    var loading = false
    var checkingAccount = false

    var showingLastReading: Bool { error != nil || checkingAccount }
}

@MainActor
private final class QuotaStore: ObservableObject {
    @Published private(set) var entries: [String: QuotaEntry] = [:]
    private var recheck = Set<String>()

    func refresh(_ id: String, accountMayHaveChanged: Bool = false) {
        if accountMayHaveChanged { entries[id, default: QuotaEntry()].checkingAccount = true }
        if entries[id]?.loading == true {
            if accountMayHaveChanged { recheck.insert(id) }
            return
        }
        entries[id, default: QuotaEntry()].loading = true
        Task {
            while true {
                let result = try? await Relay.read(QuotaSnapshot.self, ["quota", id])
                if recheck.remove(id) != nil { continue }
                var entry = entries[id] ?? QuotaEntry()
                if let result, result.error == nil {
                    entry.snapshot = result
                    entry.updated = Date()
                    entry.error = nil
                } else {
                    // A cached balance belongs only to a positively identified account.
                    if result?.account?.key == nil || result?.account?.key != entry.account?.key {
                        entry.snapshot = nil
                        entry.updated = nil
                    }
                    entry.error = result?.error ?? "暂时无法读取额度，请稍后刷新。"
                }
                entry.account = result?.account
                entry.loading = false
                entry.checkingAccount = false
                entries[id] = entry
                return
            }
        }
    }
}

struct QuotaStatusBar: View {
    let apps: [Tool]
    @StateObject private var store = QuotaStore()
    @ViewState private var selected: String?

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "gauge.with.dots.needle.50percent")
                .foregroundStyle(.secondary).accessibilityHidden(true)
            Text("剩余额度").foregroundStyle(.secondary)
            ForEach(apps) { app in
                Divider().frame(height: 13)
                let entry = store.entries[app.id] ?? QuotaEntry()
                Button {
                    selected = app.id
                    store.refresh(app.id, accountMayHaveChanged: true)
                } label: {
                    HStack(spacing: 5) {
                        Text(app.name).fontWeight(.medium)
                        summary(entry)
                    }
                    .padding(.vertical, 6).contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("\(app.name)额度详情")
                .accessibilityValue(accessibleSummary(entry))
                .help("查看\(app.name)的额度和重置时间")
                .popover(isPresented: Binding(get: { selected == app.id }, set: { show in
                    if !show && selected == app.id { selected = nil }
                }), arrowEdge: .bottom) {
                    QuotaDetail(app: app, entry: store.entries[app.id] ?? QuotaEntry()) {
                        store.refresh(app.id)
                    }
                }
            }
            Spacer(minLength: 0)
            Button {
                for app in apps { store.refresh(app.id) }
            } label: {
                Image(systemName: "arrow.clockwise")
            }
            .buttonStyle(.borderless).accessibilityLabel("刷新全部额度").help("刷新全部额度")
            .disabled(apps.isEmpty || apps.allSatisfy { store.entries[$0.id]?.loading == true })
        }
        .font(.system(size: 12)).monospacedDigit()
        .padding(.horizontal, 14).frame(maxWidth: .infinity).frame(height: 34)
        .background(.bar)
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            for app in apps { store.refresh(app.id, accountMayHaveChanged: true) }
        }
        .task(id: apps.map(\.id)) {
            guard !apps.isEmpty else { return }
            for app in apps { store.refresh(app.id) }
            while !Task.isCancelled {
                do { try await Task.sleep(nanoseconds: 60_000_000_000) } catch { return }
                if !NSApp.isHidden && NSApp.windows.contains(where: { $0.isVisible && !$0.isMiniaturized }) {
                    for app in apps { store.refresh(app.id) }
                }
            }
        }
        .task(id: selected) {
            guard let selected else { return }
            while !Task.isCancelled {
                do { try await Task.sleep(nanoseconds: 15_000_000_000) } catch { return }
                store.refresh(selected)
            }
        }
    }

    private func accessibleSummary(_ entry: QuotaEntry) -> String {
        guard let snap = entry.snapshot else { return entry.error ?? "正在读取" }
        let values = snap.featured.map { [$0.groupName, $0.label, "剩余 \($0.percent)", $0.level.title].compactMap { $0 }.joined(separator: " ") }
        return (entry.showingLastReading ? "上次记录，" : "") + (values.isEmpty ? snap.credits ?? "" : values.joined(separator: "，"))
    }

    @ViewBuilder private func summary(_ entry: QuotaEntry) -> some View {
        if let snap = entry.snapshot {
            let windows = snap.featured
            if entry.showingLastReading {
                Image(systemName: "clock.arrow.circlepath").foregroundStyle(.secondary).accessibilityLabel("上次记录")
            }
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 5) {
                    if let group = windows.first?.groupName {
                        Text(group).foregroundStyle(.secondary)
                    }
                    ForEach(windows.indices, id: \.self) { i in
                        if i > 0 { Text("·").foregroundStyle(.tertiary) }
                        Text("\(windows[i].compactLabel) \(windows[i].percent)")
                            .foregroundStyle(entry.showingLastReading ? .secondary : windows[i].level.color)
                    }
                    if windows.isEmpty { Text(snap.credits ?? "—").foregroundStyle(.secondary) }
                }.fixedSize()
                if let tightest = windows.min(by: { $0.remaining < $1.remaining }) {
                    Text("\(tightest.compactLabel) \(tightest.percent)")
                        .foregroundStyle(entry.showingLastReading ? .secondary : tightest.level.color)
                } else {
                    Text(snap.credits ?? "—").foregroundStyle(.secondary)
                }
            }
        } else {
            Text(entry.error == nil ? "读取中…" : "暂不可用").foregroundStyle(.secondary)
        }
    }
}

private struct QuotaDetail: View {
    let app: Tool
    let entry: QuotaEntry
    let refresh: () -> Void

    private var groups: [String?] {
        (entry.snapshot?.windows ?? []).map(\.group).reduce(into: []) { groups, group in
            if !groups.contains(group) { groups.append(group) }
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                VStack(alignment: .leading, spacing: 3) {
                    Text("\(app.name) 额度").font(.headline)
                }
                Spacer()
                Button(action: refresh) { Image(systemName: "arrow.clockwise") }
                    .buttonStyle(.borderless).disabled(entry.loading)
                    .accessibilityLabel("刷新\(app.name)额度").help("重新读取额度")
            }
            if let account = entry.account {
                VStack(alignment: .leading, spacing: 3) {
                    Label(account.label, systemImage: "person.crop.circle")
                        .font(.subheadline.weight(.medium)).textSelection(.enabled)
                        .accessibilityLabel("\(entry.checkingAccount ? "上次账号" : "当前账号") \(account.label)")
                    if let contact = account.contact {
                        Text(contact).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                    }
                    let context = [account.organization, account.plan].compactMap { $0 }.joined(separator: " · ")
                    if !context.isEmpty { Text(context).font(.caption).foregroundStyle(.secondary) }
                }
            } else if !entry.loading && entry.snapshot != nil {
                Text("应用未提供账号信息").font(.caption).foregroundStyle(.secondary)
            }
            if let source = entry.snapshot?.source, app.id == "zhanlu" || entry.account == nil {
                Text(source).font(.caption).foregroundStyle(.secondary)
            }
            Divider()
            if let snapshot = entry.snapshot {
                ViewThatFits(in: .vertical) {
                    limits(snapshot).fixedSize(horizontal: false, vertical: true)
                    ScrollView { limits(snapshot) }.frame(height: 280)
                }.frame(maxHeight: 280)
            }
            if let error = entry.error {
                Text(error).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            if entry.loading {
                HStack(spacing: 6) {
                    ProgressView().controlSize(.small)
                    Text(entry.checkingAccount ? "正在核对当前账号…" : "正在刷新…")
                }
                    .font(.caption).foregroundStyle(.secondary)
            } else if let updated = entry.updated {
                let prefix = entry.error == nil ? "更新于" : "上次成功更新于"
                Text("\(prefix) \(updated.formatted(date: .abbreviated, time: .shortened))")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(16).frame(width: 316)
        .fixedSize(horizontal: false, vertical: true)
    }

    private func limits(_ snapshot: QuotaSnapshot) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(groups.indices, id: \.self) { index in
                let rows = snapshot.windows.filter { $0.group == groups[index] }
                if let group = rows.first?.groupName {
                    Text(group).font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                }
                ForEach(rows.indices, id: \.self) { i in
                    let row = rows[i]
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(row.label)
                            Spacer()
                            Text("剩余 \(row.percent)").monospacedDigit().fontWeight(.medium)
                                .foregroundStyle(entry.showingLastReading ? .secondary : row.level.color)
                                .accessibilityLabel("剩余 \(row.percent)，\(row.level.title)")
                        }
                        if let seconds = row.resetsAt {
                            let date = Date(timeIntervalSince1970: seconds)
                            Text("\(date.formatted(date: .abbreviated, time: .shortened)) 重置")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
            }
            if let credits = snapshot.credits {
                if !snapshot.windows.isEmpty { Divider() }
                HStack { Text("剩余积分"); Spacer(); Text(credits).monospacedDigit() }
            }
        }
    }
}
