import Sound

@_silgen_name("port_read") func portRead(_ bytes: UnsafeMutablePointer<UInt8>, _ capacity: Int,
                                         _ size: UnsafeMutablePointer<Int>) -> Int32

/// What arrived, or nothing. The device says how many bytes that is, and is not believed.
func receive(_ capacity: Int) -> [UInt8] {
    var bytes = [UInt8](repeating: 0, count: capacity)
    var size = 0
    let status = bytes.withUnsafeMutableBufferPointer { portRead($0.baseAddress!, $0.count, &size) }
    guard status == 0, size >= 0 && size <= bytes.count else { return [] }
    bytes.removeLast(bytes.count - size)
    return bytes
}

@_silgen_name("port_size") func portSize() -> Int
@_silgen_name("port_status") func portStatus() -> Int32

/// The size of what was received, for a buffer of 1 to 4 bytes.
@export(interface) public func receivedSize(_ capacity: Int) -> Int {
    require(capacity >= 1 && capacity <= 4)
    ensuring { (r: Int) in
        r == (portStatus() == 0 && portSize() >= 0 && portSize() <= capacity ? portSize() : 0)
    }
    return receive(capacity).count
}

/// The payload with its length in front and a checksum behind.
func frame(_ payload: [UInt8]) -> [UInt8] {
    var bytes: [UInt8] = [UInt8(payload.count)]
    bytes.append(contentsOf: payload)
    var sum: UInt8 = 0
    for byte in payload { sum ^= byte }
    bytes.append(sum)
    return bytes
}

@export(interface) public func framed(_ a: UInt8, _ b: UInt8, _ at: Int) -> UInt8 {
    require(at >= 0 && at < 4)
    ensuring { (r: UInt8) in r == (at == 0 ? 2 : at == 1 ? a : at == 2 ? b : a ^ b) }
    return frame([a, b])[at]
}
