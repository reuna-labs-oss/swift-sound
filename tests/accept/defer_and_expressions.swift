import Sound
@export(interface) public func sign(_ x: Int8) -> Int8 {
    ensuring { (r: Int8) in (r == 1) == (x > 0) && (r == -1) == (x < 0) }
    let r: Int8 = if x > 0 { 1 } else if x < 0 { -1 } else { 0 }
    return r
}
@export(interface) public func release(_ held: inout Bool, _ x: UInt8) -> UInt8 {
    ensuring { (r: UInt8) in !held && r <= 9 }
    held = true
    defer { held = false }
    if x > 9 { return 9 }
    return x
}
@export(interface) public func wrong(_ x: UInt8) -> UInt8 {
    ensuring { (r: UInt8) in r != 2 }
    return switch x { case 0..<10: 1; case 10...20: 2; default: 3 }
}
