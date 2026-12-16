from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from app import create_app


class DeskTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "desk.db"
        self.client = TestClient(create_app(self.path))

    def create_ticket(self, title="Demo printer offline", priority="normal"):
        res = self.client.post("/api/tickets", json={
            "title": title, "description": "Training data only", "priority": priority
        })
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()["status"], "open")
        return res.json()["id"]

    def patch(self, ticket_id, status, note=None):
        data = {"status": status}
        if note is not None:
            data["note"] = note
        return self.client.patch(f"/api/tickets/{ticket_id}/status", json=data)

    def test_dashboard_and_docs(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Ticket queue", page.text)
        self.assertIn("/api/tickets", self.client.get("/openapi.json").json()["paths"])
        self.assertEqual(self.client.get("/docs").status_code, 200)

    def test_lifecycle_persists_with_ordered_history(self):
        i = self.create_ticket()
        self.assertEqual(self.patch(i, "in_progress").status_code, 200)
        self.assertEqual(self.patch(i, "resolved", "Printer reconnected").status_code, 200)
        self.assertEqual(self.patch(i, "closed").status_code, 200)
        self.assertEqual(self.patch(i, "in_progress").status_code, 409)
        new_client = TestClient(create_app(self.path))
        result = new_client.get(f"/api/tickets/{i}").json()
        self.assertEqual(result["status"], "closed")
        self.assertEqual([e["new_status"] for e in result["events"]],
                         ["open", "in_progress", "resolved", "closed"])
        self.assertEqual(result["events"][2]["note"], "Printer reconnected")

    def test_rejected_transition_does_not_write_event(self):
        i = self.create_ticket()
        self.assertEqual(self.patch(i, "resolved", "Skipped the queue").status_code, 409)
        self.assertEqual(self.patch(i, "in_progress").status_code, 200)
        self.assertEqual(self.patch(i, "resolved", "  ").status_code, 422)
        self.assertEqual(self.patch(i, "resolved").status_code, 422)
        self.assertEqual(len(self.client.get(f"/api/tickets/{i}").json()["events"]), 2)

    def test_filter_pagination_and_validation(self):
        first = self.create_ticket()
        second = self.create_ticket("New keyboard request", "low")
        self.patch(second, "in_progress")
        hits = self.client.get("/api/tickets?status=open").json()
        self.assertEqual([t["id"] for t in hits], [first])
        self.assertEqual(self.client.get("/api/tickets?limit=1&offset=1").json()[0]["id"], first)
        self.assertEqual(self.client.get("/api/tickets?limit=101").status_code, 422)
        self.assertEqual(self.client.get("/api/tickets/999").status_code, 404)
        self.assertEqual(self.client.post("/api/tickets", json={"title":"   ","description":"demo"}).status_code, 422)
