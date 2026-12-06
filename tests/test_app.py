from conftest import login

from app import db
from app.models import MoodEntry, Task


def test_login_and_logout(client, data):
    assert client.get("/login").status_code == 200

    response = login(client)
    assert response.status_code == 200
    assert "Мария".encode("utf-8") in response.data

    response = client.post("/logout", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_create_task(client, app, data):
    login(client)

    response = client.post(
        "/tasks/new",
        data={
            "title": "Подготовить отчёт",
            "description": "Собрать цифры за неделю",
            "status": "todo",
            "priority": "high",
            "due_date": "2026-12-10",
            "reminder_time": "09:30",
            "project": str(data["project_id"]),
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Задача добавлена".encode("utf-8") in response.data

    with app.app_context():
        task = Task.query.filter_by(title="Подготовить отчёт").one()
        assert task.priority == "high"
        assert task.reminder_time == "09:30"
        assert task.user_id == data["user_id"]


def test_status_api_moves_task(client, app, data):
    login(client)

    response = client.post(
        f"/api/tasks/{data['task_id']}/status",
        json={"status": "doing"},
    )
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["status"] == "doing"
    assert payload["counts"]["doing"] >= 1

    response = client.post(
        f"/api/tasks/{data['task_id']}/status",
        json={"status": "done"},
    )
    assert response.get_json()["status"] == "done"

    with app.app_context():
        task = db.session.get(Task, data["task_id"])
        assert task.status == "done"
        assert task.completed_at is not None


def test_foreign_task_is_hidden(client, app, data):
    login(client, "other@example.com", "other123")

    assert client.get(f"/tasks/{data['task_id']}/edit").status_code == 404
    assert client.post(f"/api/tasks/{data['task_id']}/status", json={"status": "done"}).status_code == 404
    assert "Тестовая задача".encode("utf-8") not in client.get("/tasks").data


def test_mood_api_saves_today(client, app, data):
    login(client)

    response = client.post(
        "/api/mood",
        json={"mood": 5, "stress": 2, "note": "Спокойный день"},
    )
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["tone"] == "good"

    with app.app_context():
        entry = MoodEntry.query.filter_by(user_id=data["user_id"]).one()
        assert entry.mood == 5
        assert entry.stress == 2
        assert entry.note == "Спокойный день"


def test_bot_adds_task_and_export_json(client, app, data):
    login(client)

    response = client.post(
        "/api/bot",
        json={"text": "добавь задачу Позвонить маме завтра"},
    )
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["refresh"] is True
    assert "Позвонить маме" in payload["reply"]

    with app.app_context():
        task = Task.query.filter_by(title="Позвонить маме").one()
        assert task.status == "todo"

    exported = client.get("/export.json")
    assert exported.status_code == 200
    body = exported.get_json()
    assert body["user"]["email"] == "demo@example.com"
    assert any(item["title"] == "Позвонить маме" for item in body["tasks"])
