; Test-only functions, called from tools/check_rewrites.py with bounded inputs.
; No dereference of an out-of-bounds address. Return the final byte offset.
define i64 @offset(i64 %index, i64 %unused) {
  %base = alloca [16 x i32], align 4
  %before = getelementptr i8, ptr %base, i64 -4
  %at = getelementptr i32, ptr %before, i64 %index
  %addr = ptrtoint ptr %at to i64
  %start = ptrtoint ptr %base to i64
  %distance = sub i64 %addr, %start
  ret i64 %distance
}

define i64 @broadcast(i64 %byte, i64 %lane) {
  %value = trunc i64 %byte to i8
  %first = insertelement <4 x i8> poison, i8 %value, i32 0
  %all = shufflevector <4 x i8> %first, <4 x i8> poison, <4 x i32> zeroinitializer
  %element = extractelement <4 x i8> %all, i64 %lane
  %answer = zext i8 %element to i64
  ret i64 %answer
}

define i64 @bit(i64 %byte, i64 %unused) {
  %ptr = alloca i8
  %value = trunc i64 %byte to i8
  store i8 %value, ptr %ptr, align 1
  %b = load i1, ptr %ptr, align 1
  %answer = zext i1 %b to i64
  ret i64 %answer
}

define internal i64 @second(i64 %ignored, i64 %value) {
  ret i64 %value
}

define i64 @ignored(i64 %a, i64 %b) {
  %answer = call i64 @second(i64 poison, i64 %b)
  ret i64 %answer
}
