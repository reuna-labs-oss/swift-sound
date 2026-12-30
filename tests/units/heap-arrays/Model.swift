import Sound
@_silgen_name("dev_recv") public func devRecv(_ p: UnsafeMutablePointer<UInt8>, _ n: Int, _ got: UnsafeMutablePointer<Int>) -> Int32 {
    for i in 0..<8 { p[i] = arbitrary() }
    let g: Int = arbitrary() & 15
    got.pointee = g > n ? n : g
    return arbitrary()
}
