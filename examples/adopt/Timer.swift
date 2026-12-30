// Code that was written without `sound` in mind, and is not changed for it: private state, calls into
// C, and an Array that puts part of it outside the subset.

public struct Instant {
    private let ticks: UInt64
    fileprivate init(ticks: UInt64) { self.ticks = ticks }
    public var seconds: UInt32 { UInt32(truncatingIfNeeded: ticks >> 10) }
}

public struct Timer {
    private var due: Instant?
    private let period: UInt32

    public init(period: UInt32) { self.period = period }

    public static func now() -> Instant? {
        var t = clock_time()
        guard clock_read(&t) == 0, t.fraction < 1024 else { return nil }
        return Instant(ticks: UInt64(t.seconds) << 10 | UInt64(t.fraction))
    }

    public mutating func start() -> Bool {
        guard let now = Timer.now(), now.seconds <= UInt32.max - period else { return false }
        let at = now.seconds + period
        due = Instant(ticks: UInt64(at) << 10)
        clock_alarm(at)
        return true
    }

    public func log() -> [UInt32] { due.map { [$0.seconds] } ?? [] }
}
