import Sound
public struct Node { var next: UInt8?, weight: UInt8 }
@export(interface) public func after(_ n: Node?) -> UInt8 {
    ensuring { (r: UInt8) in n != nil || r == 255 }
    return n?.next ?? 255
}
@export(interface) public func forced(_ n: Node) -> UInt8 {
    require(n.next != nil)
    ensuring { (r: UInt8) in r == n.next }
    return n.next!
}
@export(interface) public func mapped(_ x: UInt8?) -> UInt16? {
    ensuring { (r: UInt16?) in (r == nil) == (x == nil) }
    return x.map { UInt16($0) * 2 }
}
@export(interface) public func wrong(_ n: Node) -> UInt8 {
    ensuring { (r: UInt8) in r == n.weight }
    if let x = n.next { return x }
    return n.weight
}
