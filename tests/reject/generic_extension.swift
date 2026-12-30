// expect: ast
public protocol P { var v: UInt8 { get } }
extension P { public func twice() -> UInt8 { v &* 2 } }
struct A: P { let v: UInt8 }
@_silgen_name("probe") public func probe(_ x: UInt8) -> UInt8 { A(v: x).twice() }
