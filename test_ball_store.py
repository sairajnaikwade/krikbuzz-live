import json
import os
import unittest
from unittest.mock import patch

import ball_store as store
import cricket


class StoredBalls(unittest.TestCase):
    @patch.dict(os.environ, KRIK_COMPACT="1")
    def test_mixed_versions_and_restart(self):
        state = cricket.start()
        for seq, outcome in enumerate(["Wd", "Nb", "W", "1", "4", "6", "0"] * 25, 1):
            state, ball = cricket.deliver(state, seq, outcome)
            ball.update(ts=1234567890123, commentary="Cricket — चौका!", ai=True)
            for record, save, read in [(state, store.save_state, store.state),
                                       (ball, store.save_event, store.event)]:
                raw = save(record)
                self.assertLess(len(raw), len(json.dumps(record)))
                self.assertEqual(read(raw), record)
                self.assertEqual(read(json.dumps(record)), record)
                extra = dict(record, future="new")
                self.assertEqual(read(save(extra)), extra)
        with patch.dict(os.environ, KRIK_COMPACT="0"):
            self.assertEqual(store.state(store.save_state(state)), state)
            self.assertEqual(store.event(raw), ball)

    def test_bad_version_or_length_rejected(self):
        for raw in ("[2,0]", "[1,2]", "[]"):
            with self.assertRaises(ValueError):
                store.event(raw)

    def test_restart_and_replay_across_format_change(self):
        import tempfile
        import ai
        import server
        from fastapi.testclient import TestClient
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, DB_PATH=tmp + "/mixed.sqlite", KRIK_POSTGRES_URL="",
            REQUIRE_POSTGRES="0", ADMIN_EMAIL="", PUSH_PRIVATE_KEY=""
        ), patch.object(ai, "KEY", None):
            for mode in ("0", "1", "0"):
                with patch.dict(os.environ, KRIK_COMPACT=mode), TestClient(server.app) as client:
                    events = client.get("/api/matches/demo/balls?since=0").json()["balls"]
                    with client.websocket_connect("/ws?matchId=demo&since=0") as ws:
                        for expected in events:
                            self.assertEqual(ws.receive_json(), expected)
            self.assertEqual([b["seq"] for b in events], [1, 2, 3])
