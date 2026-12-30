// Ported from ACSL by Example (MIT, Fraunhofer FOKUS; licenses/acsl-by-example.txt):
// StandardAlgorithms/{Stack,Queue}. The C functions take a pointer and a length
// of any size. Here the array has a fixed capacity and `n` is at most that.
// As in C, the structures carry their capacity, so the queue wraps at any of 1 to 6.

public struct Stack {
    public var data: InlineArray<6, Int32>
    public var cap: UInt32
    public var sz: UInt32
}

@export(interface)
public func stackEqual(_ s: Stack, _ t: Stack) -> Bool {
    if s.sz != t.sz { return false }
    var i: UInt32 = 0
    while i < s.sz {
        if s.data[Int(i)] != t.data[Int(i)] { return false }
        i += 1
    }
    return true
}

@export(interface)
public func stackPush(_ s: inout Stack, _ v: Int32) {
    if s.sz != s.cap {
        s.data[Int(s.sz)] = v
        s.sz += 1
    }
}

@export(interface)
public func stackPop(_ s: inout Stack) {
    if s.sz != 0 { s.sz -= 1 }
}

@export(interface)
public func stackTop(_ s: Stack) -> Int32 {
    s.sz != 0 ? s.data[Int(s.sz - 1)] : 0
}

public struct Queue {
    public var data: InlineArray<6, Int32>
    public var cap: UInt32
    public var head: UInt32
    public var sz: UInt32
}

@export(interface)
public func queuePush(_ q: inout Queue, _ v: Int32) {
    if q.sz != q.cap {
        let back = q.sz < q.cap - q.head ? q.head + q.sz : q.sz - (q.cap - q.head)
        q.data[Int(back)] = v
        q.sz += 1
    }
}

@export(interface)
public func queuePop(_ q: inout Queue) {
    if q.sz != 0 {
        q.head += 1
        if q.head == q.cap { q.head = 0 }
        q.sz -= 1
    }
}

@export(interface)
public func queueFront(_ q: Queue) -> Int32 {
    q.sz != 0 ? q.data[Int(q.head)] : 0
}
