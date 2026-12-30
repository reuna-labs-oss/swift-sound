import Sound

/// Register access, written in C or assembly on the board
@_silgen_name("bus_read") func busRead(_ register: UInt8) -> UInt32
@_silgen_name("bus_write") func busWrite(_ register: UInt8, _ value: UInt32)

public enum SensorError: Error { case timeout, fault(UInt8) }

public struct Channels: OptionSet {
    public let rawValue: UInt8
    @export(interface) public init(rawValue: UInt8) { self.rawValue = rawValue }
    public static let temperature = Channels(rawValue: 1)
    public static let pressure = Channels(rawValue: 2)
}

public struct Calibration {
    private var offset: Int32
    private var shift: UInt8

    @export(interface)
    public init?(offset: Int32, shift: UInt8) {
        ensuring { (r: Calibration?) in (r != nil) == (offset > -4096 && offset < 4096 && shift <= 8) }
        guard offset > -4096, offset < 4096, shift <= 8 else { return nil }
        self.offset = offset
        self.shift = shift
    }
}

extension Calibration: Invariant {
    public var invariant: Bool { offset > -4096 && offset < 4096 && shift <= 8 }

    /// A 16-bit sample in physical units
    @export(interface)
    public func apply(_ raw: UInt16) -> Int32 {
        ensuring { (r: Int32) in r > -4096 && r < 69_632 }
        return Int32(raw >> shift) + offset
    }
}

private let statusRegister: UInt8 = 0x00, dataRegister: UInt8 = 0x04, controlRegister: UInt8 = 0x08
private let ready: UInt32 = 1 << 31

/// Waits for a sample, at most `attempts` times. The device can answer anything.
@export(interface)
public func readSample(attempts: UInt8) throws(SensorError) -> UInt16 {
    require(attempts <= 4)
    ensuring { (r: UInt16) in r <= 0x0fff }
    throwing { (e: SensorError) in
        if case .fault(let code) = e { code != 0 } else { true }
    }
    for _ in 0..<attempts {
        let status = busRead(statusRegister)
        let code = UInt8(truncatingIfNeeded: status)
        if code != 0 { throw .fault(code) }
        if status & ready != 0 { return UInt16(truncatingIfNeeded: busRead(dataRegister) & 0x0fff) }
    }
    throw .timeout
}

/// The calibrated value, or a default when there is none
@export(interface)
public func measure(_ calibration: Calibration, default fallback: Int32 = 0) -> Int32 {
    ensuring { (r: Int32) in r == fallback || (r > -4096 && r < 8192) }
    do {
        return calibration.apply(try readSample(attempts: 3))
    } catch {
        return fallback
    }
}

@export(interface)
public func enable(_ channels: Channels) {
    var bits: UInt32 = 0
    if channels.contains(.temperature) { bits |= 1 }
    if channels.contains(.pressure) { bits |= 2 }
    busWrite(controlRegister, bits)
}
