import Sound
@export(interface) public func count(_ n: UInt8) -> UInt8 {
    require(n <= 8)
    ensuring { (r: UInt8) in r == (n + 1) / 2 }
    var c: UInt8 = 0
    for i in 0..<n where i % 2 == 0 { c += 1 }
    return c
}
@export(interface) public func triangle(_ n: Int) -> Int {
    require(n >= 1 && n <= 6)
    ensuring { (r: Int) in r == n * (n + 1) / 2 }
    var s = 0
    outer: for i in 1...6 {
        if i > n { break outer }
        s += i
    }
    return s
}
@export(interface) public func wrong(_ n: UInt8) -> Int {
    require(n <= 8)
    ensuring { (r: Int) in r == Int(n) }
    var s = 0
    for i in stride(from: 0, to: Int(n), by: 3) { s += i }
    return s
}
