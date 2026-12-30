// expect: ir
@_silgen_name("getpid") func getpid() -> Int32
@_silgen_name("probe") public func probe(_ x: Int32) -> Int32 { getpid() &+ x }
