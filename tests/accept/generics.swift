import Sound
protocol Shape { var area: UInt32 { get } }
extension Shape { func larger(than n: UInt32) -> Bool { area > n } }
struct Square: Shape { let side: UInt8; var area: UInt32 { UInt32(side) * UInt32(side) } }
struct Strip: Shape { let length: UInt8; var area: UInt32 { UInt32(length) } }
func clamp<T: Comparable>(_ x: T, _ lo: T, _ hi: T) -> T { require(lo <= hi); return x < lo ? lo : x > hi ? hi : x }
func biggest<A: Shape, B: Shape>(_ a: A, _ b: B) -> UInt32 { max(a.area, b.area) }
struct Box<T> { var value: T; func get() -> T { value } }
@export(interface) public func limit(_ x: Int32) -> Int32 { ensuring { (r: Int32) in r >= -5 && r <= 5 }; return clamp(x, -5, 5) }
@export(interface) public func area(_ n: UInt8) -> UInt32 { ensuring { (r: UInt32) in r >= UInt32(n) }; return biggest(Square(side: n), Strip(length: n)) }
@export(interface) public func large(_ n: UInt8) -> Bool { ensuring { (r: Bool) in r == (n > 10) }; return Box(value: Square(side: n)).get().larger(than: 100) }
@export(interface) public func wrong(_ n: UInt8) -> UInt32 { ensuring { (r: UInt32) in r == UInt32(n) }; return biggest(Square(side: n), Strip(length: n)) }
