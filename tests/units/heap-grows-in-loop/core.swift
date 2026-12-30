import Sound
@export(interface) public func gathered(_ n: UInt8) -> Int {
    require(n <= 4)
    ensuring { (r: Int) in r == Int(n) }
    var a: [UInt8] = []
    for i in 0..<n { a.append(i) }
    return a.count
}
