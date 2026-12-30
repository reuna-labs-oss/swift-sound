// expect: ast
public enum E: Error { case bad }
@_silgen_name("probe") public func probe(_ x: UInt8) throws -> UInt8 { if x > 3 { throw E.bad }; return x }
