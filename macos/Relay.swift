import Foundation

struct Tool: Decodable, Identifiable, Hashable {
    let id: String
    let name: String
    let symbol: String
    let tint: String
    let bundleIdentifier: String?
}

struct Route {
    var source: Tool
    var target: Tool
}

struct Session: Decodable, Identifiable {
    let id: String
    let title: String
    let workspace: String
}

struct Packet: Decodable, Identifiable {
    let id: String
    let title: String
    let source: String
    let target: String
    let created: String
    let path: String
    let prompt: String
    let previous: String?

    var timestamp: String {
        guard let date = ISO8601DateFormatter().date(from: created) else { return created }
        return date.formatted(date: .abbreviated, time: .shortened)
    }
}

enum Relay {
    struct Failure: LocalizedError {
        let message: String
        var errorDescription: String? { message }
    }

    static func run(_ arguments: [String]) async throws -> Data {
        try await Task.detached(priority: .userInitiated) {
            guard let base = Bundle.main.sharedSupportURL else {
                throw Failure(message: "找不到 App 内置的交接引擎。")
            }
            let process = Process()
            process.executableURL = base.appendingPathComponent("relay/agent-relay")
            process.arguments = arguments
            let output = Pipe()
            process.standardOutput = output
            process.standardError = output
            try process.run()
            // Drain before waitUntilExit; a session list can exceed a pipe buffer.
            let data = output.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()
            guard process.terminationStatus == 0 else {
                let message = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
                throw Failure(message: message.isEmpty ? "交接引擎意外退出，请重试。" : message)
            }
            return data
        }.value
    }

    static func read<T: Decodable>(_ type: T.Type, _ args: [String]) async throws -> T {
        let data = try await run(args)
        return try JSONDecoder().decode(type, from: data)
    }
}
