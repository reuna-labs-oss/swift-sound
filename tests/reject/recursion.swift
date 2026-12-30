// expect: ir
@inline(never) func g(_ x: UInt64, _ d: UInt64) -> UInt64 { x == 0 ? d : g(x / 3, d &* x) &+ g(x / 5, d) }
@_silgen_name("probe") public func probe(_ x: UInt64) -> UInt64 { g(x, 1) }
