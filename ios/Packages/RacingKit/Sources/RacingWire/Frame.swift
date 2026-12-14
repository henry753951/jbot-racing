import Foundation

/// One camera picture, mirrored from `wire/src/jbot_racing_wire/frame.py`. The same layout
/// carries an overhead picture, from a phone looking down on the track, after
/// `overheadTag`.
public struct Frame: Equatable, Sendable {
    /// Little-endian uint32 `seq`, then float64 `t`; the JPEG follows.
    public static let headerSize = 12

    /// First bytes of an overhead picture's binary message. A camera frame starts with its
    /// `seq`, which would have to reach about 1.15e9 (a year at 30 fps) to begin with the
    /// same bytes.
    public static let overheadTag = Data("OVHD".utf8)

    /// Counts frames since the camera started, so gaps show drops.
    public var seq: UInt32
    /// The robot's Unix time in seconds when the racer received the frame. For an overhead
    /// picture a phone sends, the phone's Unix time when it was taken.
    public var t: Double
    /// The JPEG exactly as the camera encoded it.
    public var jpeg: Data

    public init(seq: UInt32, t: Double, jpeg: Data) {
        self.seq = seq
        self.t = t
        self.jpeg = jpeg
    }

    /// The frame a binary WebSocket message carries. Throws `WireError` when there is no
    /// picture after the header.
    public init(decoding data: Data) throws(WireError) {
        guard data.count > Self.headerSize else { throw WireError("frame shorter than its header") }
        (seq, t) = data.withUnsafeBytes { bytes in
            (
                UInt32(littleEndian: bytes.loadUnaligned(fromByteOffset: 0, as: UInt32.self)),
                Double(bitPattern: UInt64(littleEndian: bytes.loadUnaligned(fromByteOffset: 4, as: UInt64.self))),
            )
        }
        jpeg = Data(data.dropFirst(Self.headerSize))
    }

    /// The overhead picture a binary WebSocket message carries. Throws `WireError` when the
    /// message does not start with `overheadTag` or has no picture after the header.
    public init(decodingOverhead data: Data) throws(WireError) {
        guard Self.isOverhead(data) else { throw WireError("not an overhead picture") }
        try self.init(decoding: data.dropFirst(Self.overheadTag.count))
    }

    /// Whether a binary WebSocket message is an overhead picture rather than a camera frame.
    public static func isOverhead(_ data: Data) -> Bool {
        data.starts(with: overheadTag)
    }

    /// The frame as a binary WebSocket message.
    public func encoded() -> Data {
        var data = Data(capacity: Self.headerSize + jpeg.count)
        withUnsafeBytes(of: seq.littleEndian) { data.append(contentsOf: $0) }
        withUnsafeBytes(of: t.bitPattern.littleEndian) { data.append(contentsOf: $0) }
        data.append(jpeg)
        return data
    }

    /// The frame as an overhead picture's binary WebSocket message: `overheadTag`, then
    /// `encoded()`.
    public func encodedOverhead() -> Data {
        Self.overheadTag + encoded()
    }
}
