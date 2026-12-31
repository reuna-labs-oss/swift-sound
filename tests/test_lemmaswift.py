"""The shared contract language must never become arbitrary Swift source."""

import tempfile
import unittest
from pathlib import Path
from typing import ClassVar

from soundlib.common import Fail
from soundlib.lemmaswift import blocks, match_extract, predicate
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


class ExtractionTests(unittest.TestCase):
    path = Path("Core.swift")
    expected: ClassVar = {
        "name": "f",
        "id": "f",
        "kind": "function",
        "line": 3,
        "syntax": "func f() -> Bool { true }",
        "params": [],
        "returnType": "Bool",
        "requires": [],
        "ensures": ["true"],
        "contracts": [{"kind": "verify", "expression": ""}, {"kind": "ensures", "expression": "true"}],
    }
    row: ClassVar = dict(
        expected,
        verified=True,
        modifiers=[],
        signature="func f() -> Bool",
        extern=False,
        opaque=False,
        assumeFinal=False,
        pure=False,
        contract=[],
        decreases=[],
        typeRefinements=[],
        typeParams=[],
        ownerGenerics=[],
    )
    data: ClassVar = {
        "schema": 1,
        "lemmaswift": "0.1.0",
        "file": str(path),
        "functions": [row],
        "computedProperties": [],
        "initializers": [],
        "unselectedContracts": [],
    }

    def test_selection(self):
        match_extract(self.path, [self.expected], self.data)
        for changes in (
            {"schema": True},
            {"schema": 2},
            {"file": "Other.swift"},
            {"lemmaswift": ""},
            {"functions": []},
            {"functions": [self.row, self.row]},
            {"unselectedContracts": ["f"]},
            {"newField": []},
        ):
            with self.subTest(changes=changes), self.assertRaises(Fail):
                match_extract(self.path, [self.expected], self.data | changes)

    def test_mismatch(self):
        for changes in (
            {"extern": True},
            {"opaque": True},
            {"assumeFinal": True},
            {"verified": False},
            {"assume": True},
            {"ensures": ["false"]},
            {"contracts": self.row["contracts"][::-1]},
            {"requires": ["false"]},
            {"params": [{"name": "x"}]},
            {"syntax": "func f() -> Bool { false }"},
            {"line": 2},
            {"returnType": "UInt8"},
        ):
            with self.subTest(changes=changes), self.assertRaises(Fail):
                match_extract(self.path, [self.expected], self.data | {"functions": [self.row | changes]})
