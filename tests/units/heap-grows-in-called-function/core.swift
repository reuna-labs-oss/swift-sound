import Sound
// The call is in the loop, the allocation in the function it calls.
@inline(never) func add(_ a: inout [UInt8], _ v: UInt8) { if v > 5 { a.append(v) } }
@export(interface) public func f(_ x: InlineArray<9, UInt8>) -> Int {
    ensuring { (r: Int) in r <= 9 }
    var a: [UInt8] = []
    for i in 0..<9 { add(&a, x[i]) }
    return a.count
}
