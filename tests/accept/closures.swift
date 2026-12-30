import Sound
@inline(__always) func fold(_ a: InlineArray<4, UInt8>, _ start: UInt32, _ f: (UInt32, UInt8) -> UInt32) -> UInt32 {
    var r = start
    for i in a.indices { r = f(r, a[i]) }
    return r
}
@export(interface) public func total(_ a: InlineArray<4, UInt8>) -> UInt32 {
    ensuring { (r: UInt32) in r == UInt32(a[0]) + UInt32(a[1]) + UInt32(a[2]) + UInt32(a[3]) }
    return fold(a, 0) { $0 + UInt32($1) }
}
@export(interface) public func add(_ x: UInt8, _ y: UInt8) -> UInt8 {
    ensuring { (r: UInt8) in r == x &+ y }
    let g = { (z: UInt8) in z &+ x }
    return g(y)
}
@export(interface) public func wrong(_ a: InlineArray<4, UInt8>) -> UInt32 {
    ensuring { (r: UInt32) in r >= 1 }
    return fold(a, 0) { max($0, UInt32($1)) }
}
