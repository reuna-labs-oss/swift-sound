import Sound
@_silgen_name("fence") func fence()
@export(interface) public func f(_ x: UInt8) -> UInt8 {
    var p: UnsafeMutablePointer<UInt8>?
    do {
        var a = [UInt8](repeating: x, count: 4)
        a.withUnsafeMutableBufferPointer { p = $0.baseAddress }
        fence()
    }
    return p![0]
}
