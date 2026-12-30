import Sound
@_silgen_name("fill") public func fill(_ p: UnsafeMutablePointer<UInt8>, _ n: Int) -> Int32 {
    require(n <= 4)
    for i in 0..<n { p[i] = arbitrary() }
    return arbitrary()
}
