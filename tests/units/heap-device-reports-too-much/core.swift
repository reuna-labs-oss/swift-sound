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
