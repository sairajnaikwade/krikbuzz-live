"""Model output cannot supply numbers or prose for the scorecard."""

from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import ai
import cricket


class Grounding(IsolatedAsyncioTestCase):
    def setUp(self):
        state = cricket.start()
        self.rows = []
        for seq, code in enumerate(["Wd", "1", "Nb", "1"], 1):
            state, ball = cricket.deliver(state, seq, code)
            self.rows.append(ball)

    async def test_model_top_tie_excludes_extras(self):
        with patch.object(ai, "generate", return_value="top"):
            answer, source = await ai.answer_details("Top scorer?", self.rows)
        self.assertEqual(source, "model")
        names = self.rows[0]["batter"] + ", " + self.rows[-1]["batter"]
        self.assertEqual(answer, f"Top of this innings — {names} (1 run).")

    async def test_invalid_model_response_uses_recorded_score(self):
        with patch.object(ai, "generate", return_value="score: 999/0"):
            result, source = await ai.answer_details(
                "What is the current score?", self.rows
            )
        self.assertEqual(source, "local")
        self.assertEqual(result, "Mumbai are 4/0 after 0.2 overs.")

    async def test_no_legal_ball_rate(self):
        with patch.object(ai, "generate", return_value=None):
            self.assertEqual(
                await ai.answer("Run rate?", self.rows[:1]), "No legal ball yet."
            )

    async def test_unsupported_fallback_refuses(self):
        for output in (None, "unknown", "999 runs"):
            with (
                self.subTest(output=output),
                patch.object(ai, "generate", return_value=output),
            ):
                answer = await ai.answer("Predict the winner", self.rows)
                self.assertEqual(answer, ai.facts(self.rows)["unknown"])
