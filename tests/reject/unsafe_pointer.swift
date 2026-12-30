// expect: compiler
@_silgen_name("probe") public func probe(_ x: UnsafePointer<UInt8>) -> UInt8 { x[0] }
