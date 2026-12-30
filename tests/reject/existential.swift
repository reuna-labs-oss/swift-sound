// expect: ir
protocol P { func f() -> UInt8 }
struct A: P { @inline(never) func f() -> UInt8 { 1 } }
struct B: P { @inline(never) func f() -> UInt8 { 2 } }
@inline(never) func pick(_ x: UInt8) -> any P { x > 3 ? A() : B() }
@_silgen_name("probe") public func probe(_ x: UInt8) -> UInt8 { pick(x).f() }
