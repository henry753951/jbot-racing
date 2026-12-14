import Foundation
import RacingWire

/// Address of a racer's WebSocket, `ws://<host>:<port>/ws`.
public struct RacerAddress: Hashable, Sendable, CustomStringConvertible {
    public let host: String
    public let port: Int
    public let url: URL

    /// Returns nil when the host is empty or the port is outside 1...65535.
    public init?(host: String, port: Int = Wire.defaultPort) {
        let host = host.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !host.isEmpty, !host.contains(where: \.isWhitespace), (1 ... 65535).contains(port) else { return nil }
        let authorityHost = host.contains(":") ? "[\(host)]" : host
        guard let url = URL(string: "ws://\(authorityHost):\(port)\(Wire.webSocketPath)"), url.host() != nil
        else { return nil }
        self.host = host
        self.port = port
        self.url = url
    }

    /// Parses what a user types: `host`, `host:port`, an IPv6 address, or `[v6]:port`.
    /// The port defaults to the racer's. Returns nil for anything else.
    public init?(_ text: String) {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if text.hasPrefix("[") {
            guard let close = text.firstIndex(of: "]") else { return nil }
            let host = String(text[text.index(after: text.startIndex) ..< close])
            let rest = text[text.index(after: close)...]
            if rest.isEmpty {
                self.init(host: host)
            } else if rest.hasPrefix(":"), let port = Int(rest.dropFirst()) {
                self.init(host: host, port: port)
            } else {
                return nil
            }
            return
        }
        let parts = text.split(separator: ":", omittingEmptySubsequences: false)
        switch parts.count {
        case 1:
            self.init(host: text)
        case 2:
            guard let port = Int(parts[1]) else { return nil }
            self.init(host: String(parts[0]), port: port)
        default:
            self.init(host: text)
        }
    }

    /// `host:port` as `init(_:)` reads it back.
    public var description: String {
        host.contains(":") ? "[\(host)]:\(port)" : "\(host):\(port)"
    }
}

public extension RacerAddress {
    private static let hostKey = "racer.host"
    private static let portKey = "racer.port"

    /// The address last stored with `save(to:)`, which the app reconnects to on launch.
    static func saved(in defaults: UserDefaults = .standard) -> RacerAddress? {
        guard let host = defaults.string(forKey: hostKey) else { return nil }
        return RacerAddress(host: host, port: defaults.integer(forKey: portKey))
    }

    func save(to defaults: UserDefaults = .standard) {
        defaults.set(host, forKey: Self.hostKey)
        defaults.set(port, forKey: Self.portKey)
    }
}
