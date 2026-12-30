// Ported from ACSL by Example (MIT, Fraunhofer FOKUS; licenses/acsl-by-example.txt):
// StandardAlgorithms/{Mutating,Sorting,Heap}. The C functions take a pointer and a length
// of any size. Here the array has a fixed capacity and `n` is at most that.

public typealias Items = InlineArray<4, Int32>

@inline(__always)
func swap(_ a: inout Items, _ i: UInt32, _ j: UInt32) {
    let t = a[Int(i)]
    a[Int(i)] = a[Int(j)]
    a[Int(j)] = t
}

/// Reverses the `n` elements from `from`.
@inline(__always)
func reverseRange(_ a: inout Items, _ from: UInt32, _ n: UInt32) {
    let half = n / 2
    var i: UInt32 = 0
    while i < half {
        swap(&a, from + i, from + n - 1 - i)
        i += 1
    }
}

@export(interface)
public func reverse(_ a: inout Items, _ n: UInt32) { reverseRange(&a, 0, n) }

@inline(__always)
func rotateRange(_ a: inout Items, _ from: UInt32, _ p: UInt32, _ n: UInt32) {
    if 0 < p && p < n {
        reverseRange(&a, from, p)
        reverseRange(&a, from + p, n - p)
        reverseRange(&a, from, n)
    }
}

/// Brings the elements from `p` on to the front. Returns where the old first element went.
@export(interface)
public func rotate(_ a: inout Items, _ p: UInt32, _ n: UInt32) -> UInt32 {
    rotateRange(&a, 0, p, n)
    return n - p
}

/// Copies what is not `v` to the front of `b`.
@export(interface)
public func removeCopy(_ a: Items, _ n: UInt32, _ b: inout Items, _ v: Int32) -> UInt32 {
    var k: UInt32 = 0
    var i: UInt32 = 0
    while i < n {
        if a[Int(i)] != v {
            b[Int(k)] = a[Int(i)]
            k += 1
        }
        i += 1
    }
    return k
}

@export(interface)
public func isSortedUntil(_ a: Items, _ n: UInt32) -> UInt32 {
    var i: UInt32 = 1
    while i < n {
        if a[Int(i - 1)] > a[Int(i)] { return i }
        i += 1
    }
    return n
}

@inline(__always)
func upperBound(_ a: Items, _ n: UInt32, _ v: Int32) -> UInt32 {
    var left: UInt32 = 0
    var right = n
    while left < right {
        let middle = left + ((right - left) / 2)
        if a[Int(middle)] <= v { left = middle + 1 } else { right = middle }
    }
    return right
}

/// Finds each element's place by bisection and rotates it there.
@export(interface)
public func insertionSort(_ a: inout Items, _ n: UInt32) {
    var i: UInt32 = 0
    while i < n {
        let k = upperBound(a, i, a[Int(i)])
        rotateRange(&a, k, i - k, i + 1 - k)
        i += 1
    }
}

@export(interface)
public func selectionSort(_ a: inout Items, _ n: UInt32) {
    var i: UInt32 = 0
    while i < n {
        var sel = i
        var j = i + 1
        while j < n {
            if a[Int(j)] < a[Int(sel)] { sel = j }
            j += 1
        }
        if i < sel { swap(&a, sel, i) }
        i += 1
    }
}

@export(interface)
public func isHeapUntil(_ a: Items, _ n: UInt32) -> UInt32 {
    var parent: UInt32 = 0
    var child: UInt32 = 1
    while child < n {
        if a[Int(parent)] < a[Int(child)] { return child }
        if child % 2 == 0 { parent += 1 }
        child += 1
    }
    return n
}

/// The first n - 1 elements are a heap; makes all n one.
@export(interface)
public func pushHeap(_ a: inout Items, _ n: UInt32) {
    if 1 < n {
        var c = n - 1
        var p = (c - 1) / 2
        if a[Int(p)] < a[Int(c)] {
            let v = a[Int(c)]
            a[Int(c)] = a[Int(p)]
            c = p
            while 0 < c {
                p = (c - 1) / 2
                if a[Int(p)] >= v { break }
                a[Int(c)] = a[Int(p)]
                c = p
            }
            a[Int(c)] = v
        }
    }
}
