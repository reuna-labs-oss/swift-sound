"""Eligibility tests for the arithmetic fallback, independent of solver diagnostics."""

import unittest

from soundlib.ir import arbitrary_poison


class PoisonFlowTests(unittest.TestCase):
    def test_one_unsafe_use_blocks_the_entire_chain(self):
        for sink in (
            "%p = getelementptr i8, ptr %out, i8 %v",
            "store i8 %v, ptr %out",
            "call void @consume(i8 %v)",
            "%d = udiv i8 7, %v",
            "%c = icmp ne i8 %v, 0\n  %z = select i1 %c, i8 0, i8 1",
            "%c = icmp ne i8 %v, 0\n  br i1 %c, label %end, label %end\nend:",
            "%z = select i1 undef, i8 %v, i8 0",
            '%z = add i8 %"v", 0',
        ):
            with self.subTest(sink=sink):
                ir = (
                    "declare void @consume(i8)\ndefine i8 @f(i8 %x, ptr %out) {\n"
                    "  %a = add nuw i8 %x, 1\n  %v = and i8 %a, 1\n"
                    "  %r = select i1 true, i8 0, i8 %v\n"
                    f"  {sink}\n  ret i8 %r\n}}\n"
                )
                self.assertEqual(arbitrary_poison(ir), (ir, []))

    def test_separate_functions_can_reuse_register_names(self):
        strict = "define void @s(i8 %x, ptr %out) {\n  %a = add nuw i8 %x, 1\n  store i8 %a, ptr %out\n  ret void\n}\n"
        output = strict.replace("@s(", "@f(").replace("ptr %out)", "ptr noalias %out)")
        ir, widths = arbitrary_poison(strict + output)
        self.assertEqual(widths, ["8"])
        self.assertTrue(ir.startswith(strict))
        guarded = ir.removeprefix(strict)
        self.assertLess(guarded.index("udiv i8 1"), guarded.index("store i8 %a"))

    def test_write_only_exemption_ends_on_a_second_pointer_use(self):
        ir = (
            "define i8 @f(i8 %x, ptr noalias %out) {\n  %a = add nuw i8 %x, 1\n"
            "  store i8 %a, ptr %out\n  %v = load i8, ptr %out\n  ret i8 %v\n}\n"
        )
        self.assertEqual(arbitrary_poison(ir), (ir, []))

    def test_literal_undef_is_not_duplicated(self):
        ir = "define i8 @f(i8 %x) {\n  %a = add nuw i8 %x, undef\n  ret i8 %a\n}\n"
        self.assertEqual(arbitrary_poison(ir), (ir, []))
