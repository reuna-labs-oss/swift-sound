// Ported from ACSL by Example (MIT, Fraunhofer FOKUS; licenses/acsl-by-example.txt):
// StandardAlgorithms/{Nonmutating,MinMax,BinarySearch}. The C functions take a pointer and a length
// of any size. Here the array has a fixed capacity and `n` is at most that.

@export(interface)
public func find(_ a: InlineArray<8, Int32>, _ n: UInt32, _ v: Int32) -> UInt32 {
    var i: UInt32 = 0
    while i < n {
        if a[Int(i)] == v { return i }
        i += 1
    }
    return n
}

@export(interface)
public func count(_ a: InlineArray<8, Int32>, _ n: UInt32, _ v: Int32) -> UInt32 {
    var counted: UInt32 = 0
    var i: UInt32 = 0
    while i < n {
        if a[Int(i)] == v { counted += 1 }
        i += 1
    }
    return counted
}

@export(interface)
public func mismatch(_ a: InlineArray<8, Int32>, _ n: UInt32, _ b: InlineArray<8, Int32>) -> UInt32 {
    var i: UInt32 = 0
    while i < n {
        if a[Int(i)] != b[Int(i)] { return i }
        i += 1
    }
    return n
}

@export(interface)
public func equal(_ a: InlineArray<8, Int32>, _ n: UInt32, _ b: InlineArray<8, Int32>) -> Bool {
    mismatch(a, n, b) == n
}

@export(interface)
public func adjacentFind(_ a: InlineArray<8, Int32>, _ n: UInt32) -> UInt32 {
    if 1 < n {
        var i: UInt32 = 0
        while i + 1 < n {
            if a[Int(i)] == a[Int(i + 1)] { return i }
            i += 1
        }
    }
    return n
}

/// The first place where the `p` values of `b` occur in `a`.
@export(interface)
public func search(_ a: InlineArray<6, Int32>, _ n: UInt32, _ b: InlineArray<3, Int32>, _ p: UInt32) -> UInt32 {
    if p <= n {
        var i: UInt32 = 0
        while i <= n - p {
            var j: UInt32 = 0
            while j < p {
                if a[Int(i + j)] != b[Int(j)] { break }
                j += 1
            }
            if j == p { return i }
            i += 1
        }
    }
    return n
}

@export(interface)
public func maxElement(_ a: InlineArray<8, Int32>, _ n: UInt32) -> UInt32 {
    if 0 < n {
        var max: UInt32 = 0
        var i: UInt32 = 1
        while i < n {
            if a[Int(max)] < a[Int(i)] { max = i }
            i += 1
        }
        return max
    }
    return n
}

@export(interface)
public func lowerBound(_ a: InlineArray<8, Int32>, _ n: UInt32, _ v: Int32) -> UInt32 {
    var left: UInt32 = 0
    var right = n
    while left < right {
        let middle = left + ((right - left) / 2)
        if a[Int(middle)] < v { left = middle + 1 } else { right = middle }
    }
    return left
}

@export(interface)
public func upperBound(_ a: InlineArray<8, Int32>, _ n: UInt32, _ v: Int32) -> UInt32 {
    var left: UInt32 = 0
    var right = n
    while left < right {
        let middle = left + ((right - left) / 2)
        if a[Int(middle)] <= v { left = middle + 1 } else { right = middle }
    }
    return right
}

@export(interface)
public func equalRange(_ a: InlineArray<8, Int32>, _ n: UInt32, _ v: Int32) -> (first: UInt32, second: UInt32) {
    (lowerBound(a, n, v), upperBound(a, n, v))
}
