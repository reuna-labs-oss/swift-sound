import Sound
@export(interface) public func largest(_ a: InlineArray<5, UInt8>) -> UInt8 {
    ensuring { (r: UInt8) in forall(0..<5) { a[$0] <= r } && exists(0..<5) { a[$0] == r } }
    let s = a.span
    var m: UInt8 = 0
    for i in s.indices { m = max(m, s[i]) }
    return m
}
@export(interface) public func wrong(_ a: InlineArray<5, UInt8>) -> UInt8 {
    ensuring { (r: UInt8) in r >= a[4] }
    let s = a.span
    var m: UInt8 = 0
    for i in 0..<(s.count - 1) { m = max(m, s[i]) }
    return m
}
