import Sound
@_silgen_name("dev_recv") func devRecv(_ p: UnsafeMutablePointer<UInt8>, _ n: Int, _ got: UnsafeMutablePointer<Int>) -> Int32
@export(interface) public func lastByte() -> UInt8 {
    ensuring { (r: UInt8) in r <= 9 }
    var a = [UInt8](repeating: 0, count: 8)
    var got = 0
    let r = a.withUnsafeMutableBufferPointer { devRecv($0.baseAddress!, $0.count, &got) }
    guard r == 0, got > 0 else { return 0 }
    a.removeLast(a.count - got)
    return a[a.count - 1] % 10
}
@export(interface) public func sum(_ x: UInt8) -> UInt32 {
    ensuring { (r: UInt32) in r == 3 * UInt32(x) + 3 }
    var a = [UInt8](repeating: x, count: 4)
    a[1] = 3
    var s: UInt32 = 0
    for v in a { s += UInt32(v) }
    return s
}
@export(interface) public func copied(_ x: UInt8) -> UInt8 {
    ensuring { (r: UInt8) in r == x }
    let a = [x, 1, 2]
    var b = a
    b[0] = 9
    return a[0]
}
@export(interface) public func appended(_ x: UInt32, _ y: UInt32) -> UInt32 {
    ensuring { (r: UInt32) in r == y }
    var a = [x]
    a.append(y)
    return a[1]
}
@export(interface) public func removed(_ x: UInt8, _ y: UInt8, _ i: Int) -> UInt8 {
    require(i >= 0 && i < 3)
    ensuring { (r: UInt8) in r == (i == 2 ? x : y) }
    var a: [UInt8] = [7, x, y]
    a.remove(at: i)
    return a[1]
}
/// The bytes above 5. An array of a fixed size, filled by index and shortened once: this form scales.
@export(interface) public func filtered(_ x: InlineArray<16, UInt8>) -> Int {
    ensuring { (r: Int) in r >= 0 && r <= 16 }
    var a = [UInt8](repeating: 0, count: 16)
    var k = 0
    for i in 0..<16 where x[i] > 5 { a[k] = x[i]; k += 1 }
    a.removeLast(16 - k)
    return a.count
}
