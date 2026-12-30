// expect: ast
@_silgen_name("probe") public func probe(_ x: UInt8) -> UInt32 { var s: UInt32 = 0; for i in [x, 2, 3] { s &+= UInt32(i) }; return s }
