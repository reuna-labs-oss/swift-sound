import Sound

public struct Stack: Invariant {
    public internal(set) var size: UInt32
    var data: InlineArray<8, Int32>

    public var invariant: Bool { size <= 8 }

    @export(interface)
    public init() {
        size = 0
        data = .init(repeating: 0)
    }

    @export(interface)
    public static func of(_ v: Int32) -> Stack {
        ensuring { (s: Stack) in s.size == 1 && s.top() == v }
        var s = Stack()
        s.push(v)
        return s
    }

    @export(interface)
    public mutating func push(_ v: Int32) {
        require(size < 8)
        ensuring { size == old(size) + 1 && data[Int(old(size))] == v }
        ensuring { forall(0..<8) { i in i < Int(old(size)) ==> data[i] == old(data[i]) } }
        data[Int(size)] = v
        size += 1
    }

    @export(interface)
    public func top() -> Int32 {
        require(size > 0)
        ensuring { (r: Int32) in r == data[Int(size) - 1] }
        return data[Int(size) - 1]
    }

    @export(interface)
    public mutating func pop() -> Int32? {
        ensuring { (r: Int32?) in (r == nil) == (old(size) == 0) && size <= old(size) }
        if size == 0 { return nil }
        check(size <= 8)
        size -= 1
        return data[Int(size)]
    }
}

@export(interface)
public func swap(_ a: inout Int32, _ b: inout Int32) {
    ensuring { a == old(b) && b == old(a) }
    let t = a
    a = b
    b = t
}

func pushThenTop(_ s: Stack, _ v: Int32) -> Bool {
    require(s.size < 8)
    holds()
    var t = s
    t.push(v)
    return t.top() == v
}
