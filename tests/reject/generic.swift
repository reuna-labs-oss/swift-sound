// expect: ast
public func pick<T>(_ b: Bool, _ x: T, _ y: T) -> T { b ? x : y }
@_silgen_name("probe") public func probe(_ b: Bool, _ x: UInt8) -> UInt8 { pick(b, x, 7) }
