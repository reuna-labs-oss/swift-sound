import Sound
public struct Gauge: Invariant {
    private var level: UInt8, limit: UInt8
    fileprivate enum Mode { case idle, busy(UInt8) }
    private var mode: Mode
    public private(set) var reads: UInt8
    public var invariant: Bool { level <= limit }
    @export(interface) public init(limit: UInt8) { self.level = 0; self.limit = limit; self.mode = .idle; self.reads = 0 }
    @export(interface) public mutating func add(_ n: UInt8) { ensuring { level >= old(level) }; level = n > limit - level ? limit : level + n; mode = .busy(n) }
    @export(interface) public mutating func wrong(_ n: UInt8) { ensuring { level == old(level) }; if case .busy = mode { level = 0 } }
}
