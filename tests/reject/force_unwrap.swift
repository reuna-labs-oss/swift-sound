// expect: ast
final class C { var x: UInt8 = 0 }
@_silgen_name("probe") public func probe(_ x: UInt8) -> UInt8 { let c: C? = x > 3 ? C() : nil; return c!.x }
