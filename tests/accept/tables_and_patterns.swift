import Sound
private let weights: InlineArray<4, UInt8> = [1, 3, 5, 7]
public typealias Index = UInt8
public enum Message { case ping, data(kind: UInt8, size: UInt16), stop }
@export(interface) public func weight(_ i: UInt8) -> UInt8 { require(i < 4); ensuring { (r: UInt8) in r == 2 * i + 1 }; return weights[Int(i)] }
@export(interface) public func size(_ m: Message) -> UInt16 {
    ensuring { (r: UInt16) in r <= 512 }
    switch m {
    case .data(kind: 0, size: _): return 0
    case .data(_, let n) where n <= 512: return n
    case .data: return 512
    case .ping, .stop: return 1
    }
}
@export(interface) public func quadrant(_ x: Int8, _ y: Int8) -> UInt8 {
    ensuring { (r: UInt8) in r <= 4 && (r == 0) == (x == 0 || y == 0) }
    switch (x, y) { case (1..., 1...): return 1; case (..<0, 1...): return 2; case (..<0, ..<0): return 3; case (1..., ..<0): return 4; default: return 0 }
}
@export(interface) public func wrong(_ i: Index) -> UInt8 { require(i < 4); ensuring { (r: UInt8) in r < 7 }; return weights[Int(i)] }
