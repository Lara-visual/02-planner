from datetime import date, datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from . import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    theme = db.Column(db.String(10), nullable=False, default="light")
    reminders_enabled = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    projects = db.relationship(
        "Project", backref="user", lazy="dynamic", cascade="all, delete-orphan"
    )
    tasks = db.relationship("Task", backref="user", lazy="dynamic", cascade="all, delete-orphan")
    moods = db.relationship("MoodEntry", backref="user", lazy="dynamic", cascade="all, delete-orphan")
    commands = db.relationship(
        "CommandLog", backref="user", lazy="dynamic", cascade="all, delete-orphan"
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Project(db.Model):
    __tablename__ = "projects"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    color = db.Column(db.String(20), nullable=False, default="#6366f1")
    is_default = db.Column(db.Boolean, nullable=False, default=False)

    tasks = db.relationship("Task", backref="project", lazy="dynamic")


class Task(db.Model):
    __tablename__ = "tasks"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=True)
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(10), nullable=False, default="todo")  # todo/doing/done
    priority = db.Column(db.String(10), nullable=False, default="normal")  # low/normal/high
    due_date = db.Column(db.Date, nullable=True, index=True)
    reminder_time = db.Column(db.String(5), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    completed_at = db.Column(db.DateTime, nullable=True)

    @property
    def is_overdue(self):
        return bool(
            self.due_date
            and self.due_date < date.today()
            and self.status != "done"
        )


class MoodEntry(db.Model):
    __tablename__ = "mood_entries"
    __table_args__ = (db.UniqueConstraint("user_id", "date", name="uq_mood_user_date"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    mood = db.Column(db.Integer, nullable=False, default=3)
    stress = db.Column(db.Integer, nullable=False, default=3)
    note = db.Column(db.String(500), nullable=False, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class CommandLog(db.Model):
    __tablename__ = "command_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    text = db.Column(db.String(500), nullable=False)
    reply = db.Column(db.String(1000), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
