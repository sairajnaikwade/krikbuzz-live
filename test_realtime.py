import asyncio
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import ai


class RealtimeReliability(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "ws.sqlite")

    def tearDown(self):
        self.tmp.cleanup()

    def test_shutdown_closes_registered_sockets(self):
        import server

        async def exercise():
            ws = AsyncMock()
            async with server.lifespan(server.app):
                server.clients[ws] = asyncio.Queue(512)
            ws.close.assert_awaited_once_with(code=1001)
            self.assertFalse(server.clients)
            self.assertFalse(server.tasks)

        with patch.dict(os.environ, DB_PATH=self.db_path, ADMIN_EMAIL=""), patch.object(
            ai, "KEY", None
        ):
            asyncio.run(exercise())

    def test_stale_sequence_and_invalid_match_rejected(self):
        with patch.dict(os.environ, DB_PATH=self.db_path), patch.object(
            ai, "KEY", None
        ), patch("cricket.choices", return_value=["1"]):
            import server

            with TestClient(server.app) as client:
                with client.websocket_connect("/ws?matchId=demo&since=999") as ws:
                    with self.assertRaises(WebSocketDisconnect) as ctx:
                        ws.receive_json()
                    self.assertEqual(ctx.exception.code, 1008)

                with client.websocket_connect("/ws?matchId=other&since=0") as ws:
                    with self.assertRaises(WebSocketDisconnect) as ctx:
                        ws.receive_json()
                    self.assertEqual(ctx.exception.code, 1008)

    def test_ordered_replay_during_live_delivery_and_cleanup(self):
        with patch.dict(os.environ, DB_PATH=self.db_path), patch.object(
            ai, "KEY", None
        ), patch("cricket.choices", return_value=["1"]):
            import server

            with TestClient(server.app) as client:

                async def advance_to_5():
                    for _ in range(4):
                        server.tick()

                client.portal.call(advance_to_5)

                with client.websocket_connect("/ws?matchId=demo&since=1") as ws:
                    # Trigger a live ball while replay of 2..5 is in progress/finishing
                    async def deliver_live():
                        server.tick()

                    client.portal.call(deliver_live)
                    seqs = []
                    while len(seqs) < 5:
                        msg = ws.receive_json()
                        if msg["type"] == "ball":
                            seqs.append(msg["seq"])
                    self.assertEqual(seqs, [2, 3, 4, 5, 6])

                # After disconnect, client should be cleaned up
                async def check_empty():
                    await asyncio.sleep(0.02)
                    return len(server.clients)

                self.assertEqual(client.portal.call(check_empty), 0)

    def test_slow_client_evicted_with_1013(self):
        with patch.dict(os.environ, DB_PATH=self.db_path), patch.object(
            ai, "KEY", None
        ), patch("cricket.choices", return_value=["1"]):
            import server

            with TestClient(server.app) as client:
                with client.websocket_connect("/ws?matchId=demo&since=0") as ws:
                    self.assertEqual(ws.receive_json()["seq"], 1)

                    async def overflow():
                        # Fill the client's 512-item queue without reading
                        q = next(iter(server.clients.values()))
                        for i in range(512):
                            q.put_nowait({"type": "ping", "i": i})
                        # Next broadcast should evict the slow client
                        server.broadcast({"type": "ping", "i": 512})
                        await asyncio.sleep(0.02)
                        return len(server.clients)

                    self.assertEqual(client.portal.call(overflow), 0)


if __name__ == "__main__":
    unittest.main()
