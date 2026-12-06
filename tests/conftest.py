import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app, db
from app.models import Project, Task, User


@pytest.fixture()
def app(tmp_path, monkeypatch):
    # URI задаём до create_app(), иначе SQLite привяжется к рабочей базе
    # и тесты могут испортить демо-данные.
    db_file = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.delenv("FLASK_ENV", raising=False)
    monkeypatch.delenv("SEED_DEMO", raising=False)

    app = create_app()
    app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SECRET_KEY="test-secret",
    )
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def data(app):
    with app.app_context():
        user = User(name="Мария Ковалёва", email="demo@example.com")
        user.set_password("demo123")
        other = User(name="Другой пользователь", email="other@example.com")
        other.set_password("other123")
        db.session.add_all([user, other])
        db.session.flush()

        project = Project(user_id=user.id, name="Личное", color="#6366f1", is_default=True)
        db.session.add(project)
        db.session.flush()

        task = Task(
            user_id=user.id,
            project_id=project.id,
            title="Тестовая задача",
            status="todo",
            priority="normal",
        )
        db.session.add(task)
        db.session.commit()

        return {
            "user_id": user.id,
            "other_id": other.id,
            "project_id": project.id,
            "task_id": task.id,
        }


def login(client, email="demo@example.com", password="demo123"):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )
