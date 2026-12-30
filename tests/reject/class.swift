// expect: ir
public final class K { var x: UInt8 = 0; init() {} }
@_silgen_name("probe") public func probe(_ x: UInt8) -> K { K() }
