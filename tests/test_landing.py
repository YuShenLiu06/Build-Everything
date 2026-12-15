"""Server-invoked admission against the exact Java world-coordinate writes."""

import unittest

from build_everything.landing import admit
from build_everything.survival import SurvivalError


def request(*cells):
    low = [min(row[i] for row in cells) for i in range(3)]
    high = [max(row[i] for row in cells) for i in range(3)]
    return {
        "minecraft": "1.20.1",
        "low": low,
        "high": high,
        "cells": list(cells),
    }


class Landing(unittest.TestCase):
    def test_real_vanilla_gate_passes_complete_stone_and_log(self):
        result = admit(
            request(
                [4, 85, 1, "minecraft:stone"], [4, 86, 1, "minecraft:oak_log[axis=x]"]
            )
        )
        self.assertEqual(
            result, {"approved": True, "blocks": 2, "version": "Java 1.20.1"}
        )

    def test_unobtainable_and_unsupported_blocks_report_actual_world_coords(self):
        for name, rule in (
            ("bedrock", "unavailable"),
            ("sand", "gravity"),
            ("dandelion", "support"),
        ):
            with self.subTest(name=name), self.assertRaises(SurvivalError) as raised:
                admit(request([4, 91, -7, f"minecraft:{name}"]))
            self.assertTrue(
                any(
                    finding["rule"] == rule and finding["position"] == (4, 91, -7)
                    for finding in raised.exception.report["issues"]
                ),
                raised.exception.report,
            )

    def test_malformed_and_forged_evidence_is_ignored_and_rejected(self):
        row = [4, 85, 1, "minecraft:stone"]
        for body in (
            request(row) | {"approved": True},
            request(row) | {"minecraft": "1.20.2"},
            request(row) | {"low": [True, 85, 1]},
            request(row, row),
            request(row) | {"low": [3, 85, 1], "high": [3, 85, 1]},
            request([4, 85, 1, "minecraft:oak_log"]),
            request([4, 85, 1, "minecraft:oak_log[axis=t]"]),
            request([4, 85, 1, "minecraft:fake_block"]),
        ):
            with self.subTest(body=body), self.assertRaises((TypeError, ValueError)):
                admit(body)
