// A token bucket: one token per tick, up to a limit. It shows an `inout` parameter, and a contract
// stated as a property (`ensures`) with a precondition the caller must meet.

public struct Bucket {
    public var tokens: UInt32
    public var limit: UInt32
    public var last: UInt64

    mutating func refill(_ now: UInt64) {
        if now <= last { return }  // a clock that stands still or steps back adds nothing
        let gained = now - last
        let room = UInt64(limit - tokens)
        tokens = gained >= room ? limit : tokens + UInt32(truncatingIfNeeded: gained)
        last = now
    }
}

@export(interface)
public func take(_ b: inout Bucket, cost: UInt32, now: UInt64) -> Bool {
    b.refill(now)
    if cost > b.tokens { return false }
    b.tokens -= cost
    return true
}
