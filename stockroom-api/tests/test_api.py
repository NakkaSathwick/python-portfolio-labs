from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase

from fastapi.testclient import TestClient

from app import create_app


class StockroomTest(TestCase):
    def setUp(self):
        work = self.enterContext(TemporaryDirectory())
        self.app = create_app(Path(work) / "test.sqlite3")
        self.client = self.enterContext(TestClient(self.app))

    def add(self, on_hand=5):
        return self.client.post("/items", json={"sku": "MUG-01", "name": "Demo mug", "on_hand": on_hand})

    def reserve(self, amount):
        return self.client.post("/items/MUG-01/reservations", json={"quantity": amount})

    def stock(self):
        return self.client.get("/items/MUG-01").json()

    def test_create_and_validate(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/docs").status_code, 200)
        self.assertEqual(self.add().status_code, 201)
        self.assertEqual(self.add().status_code, 409)
        self.assertEqual(self.reserve(True).status_code, 422)
        self.assertEqual(self.reserve(0).status_code, 422)
        self.assertEqual(self.client.get("/items/MISSING").status_code, 404)

    def test_hold_and_cancel(self):
        self.add()
        hold = self.reserve(4)
        self.assertEqual(hold.status_code, 201)
        self.assertEqual(self.stock()["available"], 1)
        self.assertEqual(self.reserve(2).status_code, 409)
        rid = hold.json()["id"]
        self.assertEqual(self.client.get(f"/reservations/{rid}").json()["status"], "active")
        for _ in range(2):
            self.assertEqual(self.client.post(f"/reservations/{rid}/cancel").json()["status"], "cancelled")
        self.assertEqual((self.stock()["on_hand"], self.stock()["reserved"]), (5, 0))
        self.assertEqual(self.client.post(f"/reservations/{rid}/commit").status_code, 409)

    def test_hold_and_commit(self):
        self.add()
        rid = self.reserve(3).json()["id"]
        for _ in range(2):
            self.assertEqual(self.client.post(f"/reservations/{rid}/commit").json()["status"], "committed")
        self.assertEqual((self.stock()["on_hand"], self.stock()["reserved"], self.stock()["available"]), (2, 0, 2))
        self.assertEqual(self.client.post(f"/reservations/{rid}/cancel").status_code, 409)

    def test_two_racing_reservations_cannot_oversell(self):
        self.add(on_hand=5)
        ready = Barrier(2)

        def attempt(_):
            ready.wait(timeout=3)
            return self.reserve(4).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(attempt, range(2))), [201, 409])
        self.assertEqual(self.stock()["available"], 1)
