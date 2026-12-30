// expect: ir
public nonisolated(unsafe) var counter: UInt64 = 0
@_silgen_name("probe") public func probe(_ x: UInt64) -> UInt64 { counter &+= x; return counter }
