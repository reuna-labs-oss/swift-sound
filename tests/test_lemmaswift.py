"""The shared contract language must never become arbitrary Swift source."""

import tempfile
import unittest
from pathlib import Path

from soundlib.common import Fail
from soundlib.lemmaswift import blocks, predicate
from soundlib.tasks import mutate


class ContractTests(unittest.TestCase):
    def test_precedence(self):
        names = {"a", "b", "c"}
        self.assertEqual(predicate(r"\result ==> a && !b || c", names, True), "((!sound_result) || ((a && (!b)) || c))")
        self.assertEqual(predicate("a ==> b ==> c", names, True), "((!a) || ((!b) || c))")
        self.assertEqual(predicate("a <==> b ==> c", names, True), "(a == ((!b) || c))")
        self.assertEqual(predicate("!(a == 0) && b <= c", names, False), "((!(a == 0)) && (b <= c))")

    def test_reject_incomplete_or_unsupported_terms(self):
        for expr in (
            "",
            "a b",
            "a &&",
            "a || !",
            "()",
            "a)",
            "(a",
            "a == b == c",
            "a + 1",
            "a.foo",
            "a()",
            "x",
            "a; return true",
            "a /*",
            "a // x",
            r"\result",
            r"\old(a)",
            "sound_result",
            "!" * 129 + "a",
        ):
            with self.subTest(expr=expr), self.assertRaises(Fail):
                predicate(expr, {"a", "b", "c"}, False)

    def test_mutant_cannot_change_the_oracle(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "Policy.swift"
            source.write_text("//@ verify\n//@ ensures true\nfunc f() -> Bool { false }\n")
            with self.assertRaisesRegex(Fail, "changes LemmaSwift directives"):
                mutate([source], {"name": "spec", "find": "true", "replace": "false"}, Path(directory))

    def test_directives(self):
        path = Path("Core.swift")
        self.assertEqual(blocks(path, b"  //@ verify\r\n//@ ensures true\r\nfunc f() {}\r\n")[3][1], (2, "ensures", "true"))
        for text in (
            "x //@ verify",
            "//@ verify more",
            "//@ requires x",
            "//@ verify\n//@ verify",
            "//@ verify\n//@ requires",
            "//@ verify\n//@ assume true",
            "//@ verify\n//@ invariant x",
            "//@ verify\n//@ ghost x",
            "//@ verify\n//@ extern",
        ):
            with self.subTest(text=text), self.assertRaises(Fail):
                blocks(path, (text + "\nfunc f() {}").encode())
