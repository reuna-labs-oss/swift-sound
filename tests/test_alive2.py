"""The Alive2 CLI status alone cannot distinguish a proof from a counterexample."""

import unittest

from tools.check_alive2 import verdict

PAIR = "define i8 @src() {\n}\n=>\ndefine i8 @tgt() {\n}\n"
FORWARD = "Transformation seems to be correct!\n\n"
BOTH = PAIR + FORWARD + "These functions seem to be equivalent!\n\n"


class VerdictTests(unittest.TestCase):
    def test_requires_both_directions_for_the_intended_pair(self):
        self.assertEqual(verdict(0, BOTH), "equivalent")
        for log in ("", PAIR + FORWARD, BOTH + BOTH, BOTH.replace("@src", "@other"), "ERROR: Timeout\n" + BOTH):
            with self.subTest(log=log):
                self.assertEqual(verdict(0, log), "failed")
        self.assertEqual(verdict(1, BOTH), "failed")

    def test_inconclusive_results_cannot_kill_a_control(self):
        for msg in (
            "Failed to verify the reverse transformation\n\nERROR: Timeout",
            "Transformation doesn't verify!\n\nERROR: Value mismatch\n\nExample:\n",
            "ERROR: Could not translate 'src' to Alive IR",
        ):
            with self.subTest(msg=msg):
                self.assertEqual(verdict(0, PAIR + msg), "failed")
