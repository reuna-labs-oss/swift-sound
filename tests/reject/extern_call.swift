// expect: ir
@_extern(c, "getpid") func getpid() -> Int32
@_silgen_name("probe") public func probe(_ x: Int32) -> Int32 { getpid() &+ x }
