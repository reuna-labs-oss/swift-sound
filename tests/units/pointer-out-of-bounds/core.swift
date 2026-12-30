import Sound
@_silgen_name("fill") func fill(_ p: UnsafeMutablePointer<UInt8>, _ n: Int) -> Int32
@export(interface) public func last() -> UInt8 {
    ensuring { (r: UInt8) in r < 10 }
    var a: InlineArray<4, UInt8> = [0, 0, 0, 0]
    var s = a.mutableSpan
    return s.withUnsafeMutableBufferPointer { b in
        guard let p = b.baseAddress, fill(p, 4) == 0 else { return 0 }
        return p[4] % 10
    }
}
