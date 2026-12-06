"""todo-app 的 Flask 测试客户端测试。

运行：/tmp/todo-venv/bin/python -m pytest tests/ -q
或：python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402


class TodoApiTest(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.app = create_app(db_path=self.db_path)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        os.close(self.db_fd)
        os.unlink(self.db_path)

    def _create(self, **kw):
        payload = {"title": "买牛奶", "category": "life", "priority": "high"}
        payload.update(kw)
        return self.client.post("/api/tasks", json=payload)

    def test_create_and_list(self):
        r = self._create()
        self.assertEqual(r.status_code, 201)
        task = r.get_json()
        self.assertEqual(task["title"], "买牛奶")
        self.assertEqual(task["tags"], [])
        self.assertEqual(task["subtasks"], [])
        lst = self.client.get("/api/tasks").get_json()
        self.assertEqual(len(lst), 1)

    def test_create_requires_title(self):
        self.assertEqual(self.client.post("/api/tasks", json={"title": "  "}).status_code, 400)

    def test_create_validates_enums(self):
        self.assertEqual(self._create(category="nope").status_code, 400)
        self.assertEqual(self._create(priority="urgent").status_code, 400)
        self.assertEqual(self._create(due="2026-13-01").status_code, 400)

    def test_update_toggle_delete(self):
        task = self._create().get_json()
        r = self.client.put(f"/api/tasks/{task['id']}", json={"priority": "low", "tags": ["购物", "紧急"]})
        self.assertEqual(r.get_json()["priority"], "low")
        self.assertEqual(sorted(r.get_json()["tags"]), ["紧急", "购物"])
        r = self.client.post(f"/api/tasks/{task['id']}/toggle")
        self.assertTrue(r.get_json()["done"])
        self.assertEqual(self.client.delete(f"/api/tasks/{task['id']}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/tasks/{task['id']}").status_code, 404)

    def test_subtasks(self):
        task = self._create().get_json()
        r = self.client.post(f"/api/tasks/{task['id']}/subtasks", json={"title": "去超市"})
        self.assertEqual(r.status_code, 201)
        sub = r.get_json()
        r = self.client.put(f"/api/subtasks/{sub['id']}", json={"done": True})
        self.assertTrue(r.get_json()["done"])
        self.assertEqual(self.client.delete(f"/api/subtasks/{sub['id']}").status_code, 200)

    def test_search_filter_sort(self):
        self._create(title="写报告", category="work", priority="low", due="2026-12-10")
        self._create(title="买牛奶", category="life", priority="high", due="2026-12-01", tags=["购物"])
        self.assertEqual(len(self.client.get("/api/tasks?q=牛奶").get_json()), 1)
        self.assertEqual(len(self.client.get("/api/tasks?category=work").get_json()), 1)
        self.assertEqual(len(self.client.get("/api/tasks?tag=购物").get_json()), 1)
        rows = self.client.get("/api/tasks?sort=due").get_json()
        self.assertEqual(rows[0]["due"], "2026-12-01")

    def test_stats_and_overdue(self):
        self._create(title="过期任务", due="2020-01-01")
        self._create(title="未过期", due="2999-01-01")
        stats = self.client.get("/api/stats").get_json()
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["overdue"], 1)
        self.assertEqual(stats["by_category"]["life"], 2)

    def test_recurring_creates_next(self):
        task = self._create(title="每天运动", due="2026-12-06", recurring="daily").get_json()
        self.client.post(f"/api/tasks/{task['id']}/toggle")
        rows = self.client.get("/api/tasks").get_json()
        self.assertEqual(len(rows), 2)
        self.assertTrue(any(r["due"] == "2026-12-07" and not r["done"] for r in rows))

    def test_export_import(self):
        self._create(title="A", tags=["x"], subtasks=["a1"])
        exported = self.client.get("/api/tasks/export").get_json()
        self.assertEqual(len(exported), 1)
        self.assertEqual(exported[0]["subtasks"][0]["title"], "a1")
        r = self.client.post("/api/tasks/import", json=[{"title": "B", "category": "work"}])
        self.assertEqual(r.get_json()["imported"], 1)
        self.assertEqual(len(self.client.get("/api/tasks").get_json()), 2)

    def test_clear_completed(self):
        t = self._create().get_json()
        self.client.post(f"/api/tasks/{t['id']}/toggle")
        self._create(title="留着")
        self.client.delete("/api/tasks/completed")
        rows = self.client.get("/api/tasks").get_json()
        self.assertEqual([r["title"] for r in rows], ["留着"])


if __name__ == "__main__":
    unittest.main()
