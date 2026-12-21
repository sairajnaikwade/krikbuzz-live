import random
import unittest
from unittest.mock import patch
import cricket as c


class CricketRegression(unittest.TestCase):
    def test_legal_delivery_counting_and_consecutive_extras(self):
        s = c.start()
        seq = 0
        for code in ["Wd", "Wd", "Nb", "Nb", "Wd"]:
            seq += 1
            s, b = c.deliver(s, seq, code)
            self.assertFalse(b["legal"])
            self.assertEqual(b["legalBalls"], 0)
            self.assertEqual(b["overs"], "0.0")
            self.assertEqual(b["over"], 1)
            self.assertEqual(b["ball"], 1)
            self.assertEqual(b["runRate"], 0)
            self.assertFalse(b["overEnded"])

        self.assertEqual((b["total"], b["extras"], b["overRuns"]), (5, 5, 5))

        for idx, code in enumerate(["0", "1", "0", "2", "0", "0"], start=1):
            seq += 1
            s, b = c.deliver(s, seq, code)
            self.assertTrue(b["legal"])
            self.assertEqual(b["legalBalls"], idx)
            self.assertEqual(b["ball"], idx)
            self.assertEqual(b["over"], 1)

        self.assertTrue(b["overEnded"])
        self.assertEqual((b["overs"], b["total"], b["extras"]), ("1.0", 8, 5))

    def test_strike_rotation_and_wicket_on_last_ball_of_over(self):
        s = c.start()
        # Ball 1: batter 0 scores 1 -> swaps to [1, 0]
        s, b1 = c.deliver(s, 1, "1")
        self.assertEqual(b1["batter"], c.PLAYERS[0][0])
        self.assertEqual(s["pair"], [1, 0])

        # Ball 2: batter 1 scores 3 -> swaps to [0, 1]
        s, b2 = c.deliver(s, 2, "3")
        self.assertEqual(b2["batter"], c.PLAYERS[0][1])
        self.assertEqual(s["pair"], [0, 1])

        # Ball 3: batter 0 scores 2 (even) -> stays [0, 1]
        s, b3 = c.deliver(s, 3, "2")
        self.assertEqual(s["pair"], [0, 1])

        # Ball 4: batter 0 scores 4 (even) -> stays [0, 1]
        s, b4 = c.deliver(s, 4, "4")
        self.assertEqual(s["pair"], [0, 1])

        # Ball 5: batter 0 scores 6 (even) -> stays [0, 1]
        s, b5 = c.deliver(s, 5, "6")
        self.assertEqual(s["pair"], [0, 1])

        # Ball 6: batter 0 out (W). New batter index 2 comes in for 0,
        # then over completes and strike rotates -> [1, 2].
        s, b6 = c.deliver(s, 6, "W")
        self.assertTrue(b6["wicket"])
        self.assertTrue(b6["overEnded"])
        self.assertEqual(b6["batter"], c.PLAYERS[0][0])
        self.assertEqual(s["pair"], [1, 2])

        # Next over ball 1 is faced by batter 1.
        s, b7 = c.deliver(s, 7, "0")
        self.assertEqual(b7["batter"], c.PLAYERS[0][1])

    def test_ten_wicket_all_out_early_completion_and_target(self):
        s = c.start()
        seq = 0
        for code in ["4", "6", "Wd"]:
            seq += 1
            s, b = c.deliver(s, seq, code)
        for _ in range(10):
            seq += 1
            s, b = c.deliver(s, seq, "W")

        self.assertTrue(b["ended"])
        self.assertTrue(b["overEnded"])
        self.assertEqual(b["wickets"], 10)
        self.assertEqual(b["legalBalls"], 12)
        self.assertEqual(b["overs"], "2.0")
        self.assertEqual(b["total"], 11)
        self.assertEqual(b["extras"], 1)

        # Next delivery starts innings 2 with target = 12
        seq += 1
        s, b_next = c.deliver(s, seq, "0")
        self.assertEqual(b_next["innings"], 2)
        self.assertEqual(b_next["team"], c.TEAMS[1])
        self.assertEqual(b_next["target"], 12)
        self.assertEqual(b_next["legalBalls"], 1)
        self.assertFalse(b_next["ended"])

    def test_successful_chase_mid_over(self):
        s = c.start(innings=2, target=10)
        s, b1 = c.deliver(s, 1, "6")
        self.assertFalse(b1["ended"])
        s, b2 = c.deliver(s, 2, "4")
        self.assertTrue(b2["ended"])
        self.assertTrue(b2["overEnded"])
        self.assertEqual(b2["total"], 10)
        self.assertEqual(b2["legalBalls"], 2)
        self.assertEqual(b2["runRate"], 30.0)

        # Next delivery starts innings 3 (new match, no target)
        s, b3 = c.deliver(s, 3, "1")
        self.assertEqual(b3["innings"], 3)
        self.assertEqual(b3["team"], c.TEAMS[0])
        self.assertIsNone(b3["target"])

    def test_unsuccessful_chase_and_tied_match(self):
        # Unsuccessful chase: target 20, score 15 in 10 overs
        s = c.start(innings=2, target=20)
        for i in range(60):
            code = "6" if i < 2 else ("3" if i == 2 else "0")
            s, b = c.deliver(s, i + 1, code)
        self.assertTrue(b["ended"])
        self.assertEqual(b["total"], 15)
        self.assertLess(b["total"], b["target"])

        # Tied match: innings 1 scores 12, target 13, innings 2 scores 12
        s = c.start(innings=1)
        seq = 0
        for i in range(60):
            seq += 1
            s, b = c.deliver(s, seq, "6" if i < 2 else "0")
        self.assertTrue(b["ended"])
        self.assertEqual(b["total"], 12)

        for i in range(60):
            seq += 1
            s, b = c.deliver(s, seq, "6" if i < 2 else "0")
        self.assertTrue(b["ended"])
        self.assertEqual(b["innings"], 2)
        self.assertEqual(b["target"], 13)
        self.assertEqual(b["total"], 12)

        # Sequence continuity across match boundary
        seq += 1
        s, b_new = c.deliver(s, seq, "0")
        self.assertEqual(b_new["seq"], 121)
        self.assertEqual(b_new["innings"], 3)
        self.assertIsNone(b_new["target"])

    def test_run_rate_and_individual_batting_totals(self):
        s = c.start()
        # 1st ball: wide (1 extra, 0 bat, 0 legal) -> runRate 0
        s, b = c.deliver(s, 1, "Wd")
        self.assertEqual(b["runRate"], 0)
        # 2nd ball: 4 runs (4 bat, 1 legal) -> total 5, 1 legal -> RR = 5*6/1 = 30.0
        s, b2 = c.deliver(s, 2, "4")
        self.assertEqual(b2["runRate"], 30.0)
        # 3rd ball: 1 run (1 bat, 2 legal) -> total 6, 2 legal -> RR = 6*6/2 = 18.0
        s, b3 = c.deliver(s, 3, "1")
        self.assertEqual(b3["runRate"], 18.0)

        balls = [b, b2, b3]
        bat_totals = {}
        for x in balls:
            bat_totals[x["batter"]] = bat_totals.get(x["batter"], 0) + x["bat"]
        self.assertEqual(sum(bat_totals.values()) + b3["extras"], b3["total"])
        self.assertEqual(bat_totals[c.PLAYERS[0][0]], 5)

    def test_full_simulated_match_invariants(self):
        rng = random.Random(42)
        s = c.start()
        seq = 0
        innings_balls = {}
        with patch("cricket.choices", side_effect=lambda pop, w: [rng.choices(pop, w)[0]]):
            # Simulate 300 deliveries (multiple innings & matches)
            for _ in range(300):
                seq += 1
                s, b = c.deliver(s, seq)
                self.assertEqual(b["seq"], seq)
                innings_balls.setdefault(b["innings"], []).append(b)

                self.assertGreaterEqual(b["over"], 1)
                self.assertLessEqual(b["over"], c.OVERS)
                self.assertGreaterEqual(b["ball"], 1)
                self.assertLessEqual(b["ball"], 6)
                self.assertLessEqual(b["wickets"], 10)
                self.assertLessEqual(b["legalBalls"], c.OVERS * 6)
                if b["legalBalls"]:
                    self.assertEqual(
                        b["runRate"], round(b["total"] * 6 / b["legalBalls"], 2)
                    )
                else:
                    self.assertEqual(b["runRate"], 0)

                if b["innings"] % 2 == 1:
                    self.assertIsNone(b["target"])
                else:
                    prev_inn = innings_balls[b["innings"] - 1]
                    self.assertEqual(b["target"], prev_inn[-1]["total"] + 1)

                inn_list = innings_balls[b["innings"]]
                self.assertEqual(
                    sum(x["bat"] for x in inn_list) + b["extras"], b["total"]
                )
                self.assertEqual(sum(1 for x in inn_list if x["wicket"]), b["wickets"])
                self.assertEqual(
                    sum(1 for x in inn_list if x["legal"]), b["legalBalls"]
                )


if __name__ == "__main__":
    unittest.main()
