import Foundation

/// One camera picture, mirrored from `wire/src/jbot_racing_wire/frame.py`.
public struct Frame: Equatable, Sendable {
    /// Little-endian uint32 `seq`, then float64 `t`; the JPEG follows.
    public static let headerSize = 12

    /// Counts frames since the camera started, so gaps show drops.
    public var seq: UInt32
    /// The robot's Unix time in seconds when the racer received the frame.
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
}
