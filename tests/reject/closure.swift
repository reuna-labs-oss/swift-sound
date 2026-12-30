// expect: ir
@inline(never) func apply(_ n: UInt8, _ f: (UInt8) -> UInt8) -> UInt8 { f(n) }
@inline(never) func choose(_ x: UInt8) -> (UInt8) -> UInt8 { x > 3 ? { $0 &+ x } : { $0 &- x } }
@_silgen_name("probe") public func probe(_ x: UInt8) -> UInt8 { apply(3, choose(x)) }
