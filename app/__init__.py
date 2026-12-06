import os
from datetime import date, timedelta

from dotenv import load_dotenv
from flask import Flask, render_template
from flask_login import LoginManager, current_user
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()


def create_app():
    load_dotenv()

    app = Flask(__name__, instance_relative_config=True)

    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    default_db = "sqlite:///" + os.path.join(base_dir, "instance", "planner.db")

    secret_key = os.environ.get("SECRET_KEY")
    if not secret_key:
        if os.environ.get("FLASK_ENV") == "production":
            raise RuntimeError("SECRET_KEY is not set")
        secret_key = "planner-dev-secret-change-me"

    app.config.update(
        SECRET_KEY=secret_key,
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL", default_db),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        WTF_CSRF_TIME_LIMIT=None,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )

    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("postgres://"):
        app.config["SQLALCHEMY_DATABASE_URI"] = app.config["SQLALCHEMY_DATABASE_URI"].replace(
            "postgres://", "postgresql://", 1
        )

    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    login_manager.login_view = "auth.login"
    login_manager.login_message = "Войдите, чтобы продолжить."
    login_manager.login_message_category = "warning"

    from .models import User

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    from .auth import auth_bp
    from .routes import main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)

    from .seed import seed_command

    app.cli.add_command(seed_command)

    @app.template_filter("dt")
    def dt(value, fmt="%d.%m.%Y"):
        return value.strftime(fmt) if value else ""

    @app.template_filter("initials")
    def initials(name):
        parts = [p for p in (name or "").split() if p]
        return "".join(p[0].upper() for p in parts[:2]) or "?"

    @app.template_filter("wd")
    def wd(value):
        days = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
        return days[value.weekday()] if value else ""

    @app.template_filter("status_ru")
    def status_ru(value):
        return {"todo": "Надо", "doing": "В работе", "done": "Готово"}.get(value, value)

    @app.template_filter("priority_ru")
    def priority_ru(value):
        return {"low": "Низкий", "normal": "Обычный", "high": "Высокий"}.get(value, value)

    @app.template_filter("mood_face")
    def mood_face(value):
        return {1: "😞", 2: "🙁", 3: "😐", 4: "🙂", 5: "😄"}.get(value, "—")

    @app.template_filter("plural")
    def plural(value, one, few, many):
        value = abs(int(value or 0))
        if value % 10 == 1 and value % 100 != 11:
            return one
        if 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
            return few
        return many

    @app.template_filter("ru_date")
    def ru_date(value, with_year=True):
        if not value:
            return ""
        months = [
            "января", "февраля", "марта", "апреля", "мая", "июня",
            "июля", "августа", "сентября", "октября", "ноября", "декабря",
        ]
        text = f"{value.day} {months[value.month - 1]}"
        return f"{text} {value.year}" if with_year else text

    @app.context_processor
    def inject_globals():
        from .models import Task

        if current_user.is_authenticated:
            open_count = Task.query.filter(
                Task.user_id == current_user.id, Task.status != "done"
            ).count()
        else:
            open_count = 0
        return {
            "open_tasks_count": open_count,
            "today_date": date.today(),
            "tomorrow_date": date.today() + timedelta(days=1),
        }

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("404.html"), 404

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("403.html"), 403

    with app.app_context():
        db.create_all()
        # На публичном демо-стенде база пустая: один раз заполняем её примерами,
        # чтобы посетитель сразу увидел заполненный планировщик.
        if os.environ.get("SEED_DEMO") == "1" and not User.query.first():
            from .seed import seed_demo

            seed_demo()

    return app
