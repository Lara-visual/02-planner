import json
import re
from datetime import date, datetime, timedelta

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func

from . import db
from .models import CommandLog, MoodEntry, Project, Task

main_bp = Blueprint("main", __name__)

STATUSES = ("todo", "doing", "done")
PRIORITIES = ("low", "normal", "high")

STATUS_LABELS = {"todo": "Надо", "doing": "В работе", "done": "Готово"}
PRIORITY_LABELS = {"low": "Низкий", "normal": "Обычный", "high": "Высокий"}

BOT_HELP = (
    "Я понимаю такие команды:\n"
    "• добавь задачу Позвонить маме завтра\n"
    "• покажи задачи\n"
    "• выполнено 5\n"
    "• удали 5\n"
    "• настроение 4 2\n"
    "• помощь"
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _today():
    return date.today()


def _parse_date(raw):
    if not raw:
        return None
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m"):
        try:
            value = datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
        if fmt == "%d.%m":
            value = value.replace(year=_today().year)
            if value < _today() - timedelta(days=180):
                value = value.replace(year=value.year + 1)
        return value
    return None


def _parse_int(raw):
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _parse_clock(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", raw):
        return None
    return raw


def _user_tasks():
    return Task.query.filter(Task.user_id == current_user.id)


def _user_projects():
    return Project.query.filter(Project.user_id == current_user.id)


def _default_project():
    project = _user_projects().filter_by(is_default=True).first()
    if project:
        return project
    project = _user_projects().order_by(Project.id).first()
    if project:
        return project
    project = Project(user_id=current_user.id, name="Личное", color="#6366f1", is_default=True)
    db.session.add(project)
    db.session.commit()
    return project


def _form_data(task=None):
    default_project = _default_project()
    if task:
        return {
            "title": task.title,
            "description": task.description or "",
            "status": task.status,
            "priority": task.priority,
            "due_date": task.due_date.isoformat() if task.due_date else "",
            "reminder_time": task.reminder_time or "",
            "project": str(task.project_id or ""),
        }
    return {
        "title": "",
        "description": "",
        "status": request.args.get("status") if request.args.get("status") in STATUSES else "todo",
        "priority": "normal",
        "due_date": request.args.get("due") if _parse_date(request.args.get("due")) else "",
        "reminder_time": "",
        "project": str(default_project.id) if default_project else "",
    }


def _validate_task(form):
    errors = []
    title = (form.get("title") or "").strip()
    description = (form.get("description") or "").strip()
    status = form.get("status") or "todo"
    priority = form.get("priority") or "normal"
    due_date = _parse_date(form.get("due_date"))
    reminder_time = _parse_clock(form.get("reminder_time"))
    project_id = _parse_int(form.get("project"))

    if len(title) < 2:
        errors.append("Название задачи должно содержать минимум 2 символа.")
    if len(title) > 255:
        errors.append("Название задачи не должно превышать 255 символов.")
    if len(description) > 4000:
        errors.append("Описание не должно превышать 4000 символов.")
    if status not in STATUSES:
        errors.append("Некорректный статус задачи.")
    if priority not in PRIORITIES:
        errors.append("Некорректный приоритет.")
    if form.get("due_date") and not due_date:
        errors.append("Укажите корректную дату срока.")
    if form.get("reminder_time") and not reminder_time:
        errors.append("Время напоминания укажите в формате ЧЧ:ММ.")

    project = None
    if project_id:
        project = _user_projects().filter(Project.id == project_id).first()
        if not project:
            errors.append("Проект не найден.")

    if errors:
        return None, errors

    return {
        "title": title,
        "description": description,
        "status": status,
        "priority": priority,
        "due_date": due_date,
        "reminder_time": reminder_time,
        "project_id": project.id if project else None,
    }, []


def _task_form_from_request():
    return {key: request.form.get(key, "") for key in (
        "title", "description", "status", "priority", "due_date", "reminder_time", "project"
    )}


def _task_or_404(task_id):
    task = db.session.get(Task, task_id)
    if not task or task.user_id != current_user.id:
        abort(404)
    return task


def _mood_today():
    return MoodEntry.query.filter_by(user_id=current_user.id, date=_today()).first()


def _latest_mood():
    return (
        MoodEntry.query.filter(MoodEntry.user_id == current_user.id)
        .order_by(MoodEntry.date.desc())
        .first()
    )


def _recommendation():
    entry = _mood_today() or _latest_mood()
    if not entry:
        return {
            "tone": "neutral",
            "title": "Отметьте состояние",
            "text": "Поставьте настроение и стресс — подскажем комфортную нагрузку на день.",
            "entry": None,
        }
    if entry.mood <= 2 or entry.stress >= 4:
        return {
            "tone": "soft",
            "title": "Бережный режим",
            "text": "Сегодня лучше запланировать не больше 3 задач. Оставьте время на паузы.",
            "entry": entry,
        }
    if entry.mood >= 4 and entry.stress <= 2:
        return {
            "tone": "good",
            "title": "Хороший день для сложной задачи",
            "text": "Есть ресурс на важное: выберите одну сложную задачу и начните с неё.",
            "entry": entry,
        }
    return {
        "tone": "neutral",
        "title": "Ровный темп",
        "text": "Планируйте 4–5 задач и короткие перерывы между ними.",
        "entry": entry,
    }


def _series(days=14):
    today = _today()
    start = today - timedelta(days=days - 1)

    mood_rows = (
        MoodEntry.query.filter(
            MoodEntry.user_id == current_user.id,
            MoodEntry.date >= start,
            MoodEntry.date <= today,
        )
        .all()
    )
    mood_map = {row.date: row for row in mood_rows}

    raw = (
        db.session.query(func.date(Task.completed_at), func.count(Task.id))
        .filter(
            Task.user_id == current_user.id,
            Task.status == "done",
            Task.completed_at.isnot(None),
        )
        .group_by(func.date(Task.completed_at))
        .all()
    )
    done_map = {}
    for raw_date, count in raw:
        if not raw_date:
            continue
        if isinstance(raw_date, str):
            try:
                parsed = datetime.strptime(raw_date, "%Y-%m-%d").date()
            except ValueError:
                continue
        else:
            parsed = raw_date
        done_map[parsed] = count

    result = []
    for index in range(days):
        day = start + timedelta(days=index)
        mood = mood_map.get(day)
        result.append(
            {
                "date": day,
                "label": day.strftime("%d.%m"),
                "weekday": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"][day.weekday()],
                "mood": mood.mood if mood else None,
                "stress": mood.stress if mood else None,
                "note": mood.note if mood else "",
                "done": done_map.get(day, 0),
                "is_today": day == today,
            }
        )
    return result


def _chart(series):
    width, height = 700, 230
    left, right, top, bottom = 30, 14, 16, 42
    plot_w = width - left - right
    plot_h = height - top - bottom
    step = plot_w / len(series)
    max_done = max([item["done"] for item in series] or [1]) or 1

    bars = []
    for index, item in enumerate(series):
        bar_h = plot_h * item["done"] / max_done
        bars.append(
            {
                "x": round(left + step * index + step * 0.22, 1),
                "y": round(top + plot_h - bar_h, 1),
                "w": round(step * 0.56, 1),
                "h": round(bar_h, 1),
                "done": item["done"],
                "label": item["label"],
                "weekday": item["weekday"],
                "is_today": item["is_today"],
            }
        )

    points = []
    dots = []
    for index, item in enumerate(series):
        if item["mood"] is None:
            continue
        x = left + step * (index + 0.5)
        y = top + plot_h * (1 - (item["mood"] - 1) / 4)
        points.append(f"{x:.1f},{y:.1f}")
        dots.append(
            {
                "x": round(x, 1),
                "y": round(y, 1),
                "mood": item["mood"],
                "label": item["label"],
            }
        )

    return {
        "width": width,
        "height": height,
        "left": left,
        "right": right,
        "top": top,
        "bottom": bottom,
        "plot_bottom": top + plot_h,
        "bars": bars,
        "line": " ".join(points),
        "dots": dots,
        "max_done": max_done,
    }


def _progress(tasks):
    total = len(tasks)
    done = sum(1 for task in tasks if task.status == "done")
    return {
        "total": total,
        "done": done,
        "left": total - done,
        "pct": round(done / total * 100) if total else 0,
    }


def _safe_next(target):
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return None


# ---------------------------------------------------------------------------
# today
# ---------------------------------------------------------------------------

@main_bp.route("/")
@login_required
def today():
    day = _today()
    today_tasks = (
        _user_tasks()
        .filter(Task.due_date == day)
        .order_by(Task.status.desc(), Task.priority.desc(), Task.id)
        .all()
    )
    overdue = (
        _user_tasks()
        .filter(Task.due_date.isnot(None), Task.due_date < day, Task.status != "done")
        .order_by(Task.due_date, Task.priority.desc())
        .all()
    )
    in_progress = (
        _user_tasks()
        .filter(Task.status == "doing", Task.due_date.isnot(None), Task.due_date > day)
        .order_by(Task.due_date)
        .all()
    )
    undated = (
        _user_tasks()
        .filter(Task.due_date.is_(None), Task.status != "done")
        .order_by(Task.priority.desc(), Task.id)
        .limit(5)
        .all()
    )
    completed_today = (
        _user_tasks()
        .filter(Task.status == "done", func.date(Task.completed_at) == day.isoformat())
        .all()
    )

    return render_template(
        "today.html",
        day=day,
        today_tasks=today_tasks,
        overdue=overdue,
        in_progress=in_progress,
        undated=undated,
        progress=_progress(today_tasks),
        completed_today=completed_today,
        mood=_mood_today(),
        recommendation=_recommendation(),
        projects=_user_projects().order_by(Project.id).all(),
    )


# ---------------------------------------------------------------------------
# tasks
# ---------------------------------------------------------------------------

@main_bp.route("/tasks")
@login_required
def tasks():
    view = "board" if request.args.get("view") == "board" else "list"
    status = request.args.get("status") if request.args.get("status") in STATUSES else ""
    priority = request.args.get("priority") if request.args.get("priority") in PRIORITIES else ""
    project_id = _parse_int(request.args.get("project"))
    term = (request.args.get("q") or "").strip()

    query = _user_tasks()
    if status:
        query = query.filter(Task.status == status)
    if priority:
        query = query.filter(Task.priority == priority)
    if project_id:
        query = query.filter(Task.project_id == project_id)
    if term:
        like = f"%{term}%"
        query = query.filter(Task.title.ilike(like) | Task.description.ilike(like))

    items = query.order_by(
        Task.status.asc() if view == "board" else Task.status.desc(),
        Task.due_date.is_(None),
        Task.due_date.asc(),
        Task.priority.desc(),
        Task.id.desc(),
    ).all()

    columns = {
        "todo": [task for task in items if task.status == "todo"],
        "doing": [task for task in items if task.status == "doing"],
        "done": [task for task in items if task.status == "done"],
    }

    filters = {
        "status": status,
        "priority": priority,
        "project": str(project_id) if project_id else "",
        "q": term,
    }

    return render_template(
        "tasks.html",
        tasks=items,
        columns=columns,
        filters=filters,
        view=view,
        projects=_user_projects().order_by(Project.id).all(),
        today=_today(),
        status_labels=STATUS_LABELS,
        priority_labels=PRIORITY_LABELS,
    )


@main_bp.route("/tasks/new", methods=["GET", "POST"])
@login_required
def task_new():
    form_data = _form_data()

    if request.method == "POST":
        form_data.update(_task_form_from_request())
        data, errors = _validate_task(form_data)
        if errors:
            for error in errors:
                flash(error, "error")
        else:
            task = Task(user_id=current_user.id, **data)
            if task.status == "done":
                task.completed_at = datetime.utcnow()
            db.session.add(task)
            db.session.commit()
            flash("Задача добавлена.", "success")
            return redirect(url_for("main.tasks", view="board"))

    return render_template(
        "task_form.html",
        form=form_data,
        mode="new",
        task=None,
        projects=_user_projects().order_by(Project.id).all(),
        today=_today(),
        status_labels=STATUS_LABELS,
        priority_labels=PRIORITY_LABELS,
    )


@main_bp.route("/tasks/<int:task_id>/edit", methods=["GET", "POST"])
@login_required
def task_edit(task_id):
    task = _task_or_404(task_id)
    form_data = _form_data(task)

    if request.method == "POST":
        form_data.update(_task_form_from_request())
        data, errors = _validate_task(form_data)
        if errors:
            for error in errors:
                flash(error, "error")
        else:
            was_done = task.status == "done"
            for key, value in data.items():
                setattr(task, key, value)
            if task.status == "done" and not was_done:
                task.completed_at = datetime.utcnow()
            elif task.status != "done":
                task.completed_at = None
            db.session.commit()
            flash("Изменения сохранены.", "success")
            return redirect(url_for("main.tasks", view="board"))

    return render_template(
        "task_form.html",
        form=form_data,
        mode="edit",
        task=task,
        projects=_user_projects().order_by(Project.id).all(),
        today=_today(),
        status_labels=STATUS_LABELS,
        priority_labels=PRIORITY_LABELS,
    )


@main_bp.route("/tasks/<int:task_id>/delete", methods=["POST"])
@login_required
def task_delete(task_id):
    task = _task_or_404(task_id)
    db.session.delete(task)
    db.session.commit()
    flash("Задача удалена.", "info")
    return redirect(url_for("main.tasks", view="board"))


@main_bp.route("/tasks/<int:task_id>/done", methods=["POST"])
@login_required
def task_done(task_id):
    task = _task_or_404(task_id)
    task.status = "done"
    task.completed_at = datetime.utcnow()
    db.session.commit()
    flash(f"«{task.title}» выполнена.", "success")
    return redirect(request.form.get("next") or url_for("main.today"))


@main_bp.route("/api/tasks/<int:task_id>/status", methods=["POST"])
@login_required
def api_task_status(task_id):
    task = _task_or_404(task_id)
    payload = request.get_json(silent=True) or {}
    status = payload.get("status")
    if status not in STATUSES:
        return jsonify({"ok": False, "error": "Некорректный статус."}), 400

    task.status = status
    if status == "done":
        if not task.completed_at:
            task.completed_at = datetime.utcnow()
    else:
        task.completed_at = None
    db.session.commit()

    counts = {
        key: _user_tasks().filter(Task.status == key).count() for key in STATUSES
    }
    return jsonify(
        {
            "ok": True,
            "id": task.id,
            "status": task.status,
            "counts": counts,
            "progress": _progress(_user_tasks().filter(Task.due_date == _today()).all()),
        }
    )


# ---------------------------------------------------------------------------
# mood
# ---------------------------------------------------------------------------

def _mood_entries(limit=31):
    return (
        MoodEntry.query.filter(MoodEntry.user_id == current_user.id)
        .order_by(MoodEntry.date.desc())
        .limit(limit)
        .all()
    )


@main_bp.route("/mood", methods=["GET", "POST"])
@login_required
def mood():
    entry_today = _mood_today()

    if request.method == "POST":
        entry_date = _parse_date(request.form.get("date")) or _today()
        mood_value = _parse_int(request.form.get("mood"))
        stress_value = _parse_int(request.form.get("stress"))
        note = (request.form.get("note") or "").strip()

        errors = []
        if mood_value not in (1, 2, 3, 4, 5):
            errors.append("Настроение должно быть от 1 до 5.")
        if stress_value not in (1, 2, 3, 4, 5):
            errors.append("Стресс должен быть от 1 до 5.")
        if len(note) > 500:
            errors.append("Заметка не должна превышать 500 символов.")
        if entry_date > _today():
            errors.append("Нельзя отметить состояние на будущую дату.")

        if errors:
            for error in errors:
                flash(error, "error")
        else:
            entry = MoodEntry.query.filter_by(
                user_id=current_user.id, date=entry_date
            ).first()
            if entry:
                entry.mood = mood_value
                entry.stress = stress_value
                entry.note = note
                message = "Отметка за этот день обновлена."
            else:
                entry = MoodEntry(
                    user_id=current_user.id,
                    date=entry_date,
                    mood=mood_value,
                    stress=stress_value,
                    note=note,
                )
                db.session.add(entry)
                message = "Настроение сохранено."
            db.session.commit()
            flash(message, "success")
            return redirect(_safe_next(request.form.get("next")) or url_for("main.mood"))

    series = _series(14)
    recorded = [item for item in series if item["mood"] is not None]
    averages = {
        "mood": round(sum(item["mood"] for item in recorded) / len(recorded), 1) if recorded else None,
        "stress": round(sum(item["stress"] for item in recorded) / len(recorded), 1) if recorded else None,
        "count": len(recorded),
    }

    return render_template(
        "mood.html",
        day=_today(),
        entry_today=entry_today,
        entries=_mood_entries(),
        series=series,
        chart=_chart(series),
        averages=averages,
        recommendation=_recommendation(),
    )


@main_bp.route("/api/mood", methods=["POST"])
@login_required
def api_mood():
    payload = request.get_json(silent=True) or {}
    mood_value = _parse_int(payload.get("mood"))
    stress_value = _parse_int(payload.get("stress"))
    if mood_value not in (1, 2, 3, 4, 5) or stress_value not in (1, 2, 3, 4, 5):
        return jsonify({"ok": False, "error": "Настроение и стресс — от 1 до 5."}), 400

    entry = _mood_today()
    if not entry:
        entry = MoodEntry(user_id=current_user.id, date=_today())
        db.session.add(entry)
    entry.mood = mood_value
    entry.stress = stress_value
    entry.note = (payload.get("note") or "").strip()[:500]
    db.session.commit()

    recommendation = _recommendation()
    return jsonify(
        {
            "ok": True,
            "mood": entry.mood,
            "stress": entry.stress,
            "recommendation": recommendation["text"],
            "tone": recommendation["tone"],
        }
    )


# ---------------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------------

@main_bp.route("/stats")
@login_required
def stats():
    series = _series(14)
    chart = _chart(series)

    completed = _user_tasks().filter(Task.status == "done", Task.completed_at.isnot(None)).all()
    done_total = len(completed)
    done_week = sum(
        1 for task in completed
        if task.completed_at and task.completed_at.date() >= _today() - timedelta(days=6)
    )

    recorded = [item for item in series if item["mood"] is not None]
    avg_mood = round(sum(item["mood"] for item in recorded) / len(recorded), 1) if recorded else 0
    avg_stress = round(sum(item["stress"] for item in recorded) / len(recorded), 1) if recorded else 0

    by_priority = {
        key: _user_tasks().filter(Task.status != "done", Task.priority == key).count()
        for key in PRIORITIES
    }
    by_project = []
    for project in _user_projects().order_by(Project.id).all():
        total = _user_tasks().filter(Task.project_id == project.id).count()
        done = _user_tasks().filter(
            Task.project_id == project.id, Task.status == "done"
        ).count()
        by_project.append(
            {
                "name": project.name,
                "color": project.color,
                "total": total,
                "done": done,
                "pct": round(done / total * 100) if total else 0,
            }
        )

    return render_template(
        "stats.html",
        series=series,
        chart=chart,
        done_total=done_total,
        done_week=done_week,
        avg_mood=avg_mood,
        avg_stress=avg_stress,
        recorded_count=len(recorded),
        by_priority=by_priority,
        by_project=by_project,
        priority_labels=PRIORITY_LABELS,
    )


# ---------------------------------------------------------------------------
# bot
# ---------------------------------------------------------------------------

def _reply_for_command(text):
    """Разобрать команду бота и вернуть (ответ, нужно ли обновить страницу)."""
    normalized = " ".join((text or "").split())
    low = normalized.lower()
    if not normalized:
        return "Напишите команду. Например: «помощь».", False

    if low in ("помощь", "help", "?", "что ты умеешь"):
        return BOT_HELP, False

    if low.startswith(("добавь задачу", "добавить задачу", "новая задача")):
        rest = re.sub(r"^(добавь|добавить|новая)\s+задачу\s*", "", normalized, flags=re.I).strip()
        due = None
        match = re.search(r"\s+(сегодня|завтра)$", rest, flags=re.I)
        if match:
            due = _today() if match.group(1).lower() == "сегодня" else _today() + timedelta(days=1)
            rest = rest[: match.start()].strip()
        else:
            match = re.search(r"\s+(\d{1,2}\.\d{1,2}(?:\.\d{2,4})?)$", rest)
            if match:
                due = _parse_date(match.group(1))
                if due:
                    rest = rest[: match.start()].strip()
        if len(rest) < 2:
            return "Не понял название задачи. Пример: «добавь задачу Позвонить маме завтра».", False

        project = _default_project()
        task = Task(
            user_id=current_user.id,
            project_id=project.id if project else None,
            title=rest[:255],
            due_date=due,
            status="todo",
            priority="normal",
        )
        db.session.add(task)
        db.session.commit()
        suffix = f" со сроком {due.strftime('%d.%m.%Y')}" if due else ""
        return f"Добавил задачу #{task.id} «{task.title}»{suffix}.", True

    if low.startswith(("покажи задачи", "показать задачи", "задачи", "список задач")):
        items = (
            _user_tasks()
            .filter(Task.status != "done")
            .order_by(Task.due_date.is_(None), Task.due_date, Task.priority.desc())
            .limit(10)
            .all()
        )
        if not items:
            return "Открытых задач нет. Можно добавить: «добавь задачу ...».", False
        lines = ["Открытые задачи:"]
        for task in items:
            due = task.due_date.strftime("%d.%m") if task.due_date else "без срока"
            lines.append(f"#{task.id} {task.title} — {STATUS_LABELS[task.status]}, {due}")
        return "\n".join(lines), False

    if low.startswith(("выполнено", "готово", "выполни", "заверши")):
        match = re.search(r"(\d+)", normalized)
        if not match:
            return "Укажите номер задачи. Например: «выполнено 5».", False
        task = _user_tasks().filter(Task.id == int(match.group(1))).first()
        if not task:
            return f"Задача #{match.group(1)} не найдена.", False
        task.status = "done"
        task.completed_at = datetime.utcnow()
        db.session.commit()
        return f"Отметил «{task.title}» выполненной. Так держать!", True

    if low.startswith(("удали", "удалить")):
        match = re.search(r"(\d+)", normalized)
        if not match:
            return "Укажите номер задачи. Например: «удали 5».", False
        task = _user_tasks().filter(Task.id == int(match.group(1))).first()
        if not task:
            return f"Задача #{match.group(1)} не найдена.", False
        title = task.title
        db.session.delete(task)
        db.session.commit()
        return f"Удалил задачу «{title}».", True

    if low.startswith("настроение"):
        numbers = [int(value) for value in re.findall(r"\d+", normalized)[:2]]
        if len(numbers) != 2 or any(value not in (1, 2, 3, 4, 5) for value in numbers):
            return "Формат: «настроение 4 2», где первое число — настроение, второе — стресс (1–5).", False
        entry = _mood_today()
        if not entry:
            entry = MoodEntry(user_id=current_user.id, date=_today())
            db.session.add(entry)
        entry.mood, entry.stress = numbers
        db.session.commit()
        recommendation = _recommendation()
        return (
            f"Записал: настроение {numbers[0]}/5, стресс {numbers[1]}/5.\n"
            f"{recommendation['text']}",
            True,
        )

    return "Я Вас не понял. Напишите «помощь».", False


@main_bp.route("/bot", methods=["GET", "POST"])
@login_required
def bot():
    if request.method == "POST":
        text = (request.form.get("text") or "").strip()[:500]
        reply, _ = _reply_for_command(text)
        db.session.add(CommandLog(user_id=current_user.id, text=text, reply=reply))
        db.session.commit()
        return redirect(url_for("main.bot"))

    history = (
        CommandLog.query.filter(CommandLog.user_id == current_user.id)
        .order_by(CommandLog.id.desc())
        .limit(30)
        .all()
    )
    return render_template("bot.html", history=list(reversed(history)), help_text=BOT_HELP)


@main_bp.route("/api/bot", methods=["POST"])
@login_required
def api_bot():
    payload = request.get_json(silent=True) or {}
    text = (payload.get("text") or "").strip()[:500]
    if not text:
        return jsonify({"ok": False, "error": "Введите команду."}), 400

    reply, refresh = _reply_for_command(text)
    db.session.add(CommandLog(user_id=current_user.id, text=text, reply=reply))
    db.session.commit()

    return jsonify(
        {
            "ok": True,
            "reply": reply,
            "refresh": refresh,
            "counts": {key: _user_tasks().filter(Task.status == key).count() for key in STATUSES},
        }
    )


# ---------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------

@main_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        action = request.form.get("action")

        try:
            if action == "profile":
                name = (request.form.get("name") or "").strip()
                if len(name) < 2:
                    raise ValueError("Имя должно содержать минимум 2 символа.")
                current_user.name = name
                db.session.commit()
                flash("Имя обновлено.", "success")

            elif action == "preferences":
                theme = request.form.get("theme")
                if theme not in ("light", "dark"):
                    raise ValueError("Неизвестная тема.")
                current_user.theme = theme
                current_user.reminders_enabled = bool(request.form.get("reminders_enabled"))
                db.session.commit()
                flash("Настройки сохранены.", "success")

            elif action == "project_create":
                name = (request.form.get("name") or "").strip()
                if len(name) < 2:
                    raise ValueError("Название проекта должно содержать минимум 2 символа.")
                db.session.add(
                    Project(
                        user_id=current_user.id,
                        name=name,
                        color=request.form.get("color") or "#6366f1",
                        is_default=False,
                    )
                )
                db.session.commit()
                flash("Проект добавлен.", "success")

            elif action == "project_update":
                project = _user_projects().filter(
                    Project.id == _parse_int(request.form.get("project_id"))
                ).first()
                if not project:
                    raise ValueError("Проект не найден.")
                name = (request.form.get("name") or "").strip()
                if len(name) < 2:
                    raise ValueError("Название проекта должно содержать минимум 2 символа.")
                project.name = name
                project.color = request.form.get("color") or project.color
                db.session.commit()
                flash("Проект обновлён.", "success")

            elif action == "project_delete":
                project = _user_projects().filter(
                    Project.id == _parse_int(request.form.get("project_id"))
                ).first()
                if not project:
                    raise ValueError("Проект не найден.")
                if project.is_default:
                    raise ValueError("Проект «Личное» удалить нельзя.")
                fallback = _default_project()
                Task.query.filter_by(
                    user_id=current_user.id, project_id=project.id
                ).update({Task.project_id: fallback.id})
                db.session.delete(project)
                db.session.commit()
                flash("Проект удалён, его задачи перенесены в «Личное».", "info")

            elif action == "clear_data":
                if request.form.get("confirm") != "yes":
                    raise ValueError("Подтвердите удаление данных.")
                Task.query.filter_by(user_id=current_user.id).delete()
                MoodEntry.query.filter_by(user_id=current_user.id).delete()
                CommandLog.query.filter_by(user_id=current_user.id).delete()
                db.session.commit()
                flash("Все задачи, отметки и история бота удалены.", "info")

            elif action == "password":
                current = request.form.get("current_password", "")
                new = request.form.get("new_password", "")
                confirm = request.form.get("confirm_password", "")
                if not current_user.check_password(current):
                    raise ValueError("Текущий пароль указан неверно.")
                if len(new) < 6:
                    raise ValueError("Новый пароль должен быть не короче 6 символов.")
                if new != confirm:
                    raise ValueError("Новые пароли не совпадают.")
                current_user.set_password(new)
                db.session.commit()
                flash("Пароль изменён.", "success")

            else:
                raise ValueError("Неизвестное действие.")

        except ValueError as error:
            db.session.rollback()
            flash(str(error), "error")

        return redirect(url_for("main.settings"))

    projects = []
    for project in _user_projects().order_by(Project.id).all():
        projects.append(
            {
                "id": project.id,
                "name": project.name,
                "color": project.color,
                "is_default": project.is_default,
                "tasks": _user_tasks().filter(Task.project_id == project.id).count(),
            }
        )

    return render_template(
        "settings.html",
        projects=projects,
        counts={
            "tasks": _user_tasks().count(),
            "moods": MoodEntry.query.filter_by(user_id=current_user.id).count(),
            "commands": CommandLog.query.filter_by(user_id=current_user.id).count(),
        },
    )


@main_bp.route("/api/theme", methods=["POST"])
@login_required
def api_theme():
    payload = request.get_json(silent=True) or {}
    theme = payload.get("theme")
    if theme not in ("light", "dark"):
        return jsonify({"ok": False, "error": "Неизвестная тема."}), 400
    current_user.theme = theme
    db.session.commit()
    return jsonify({"ok": True, "theme": theme})


@main_bp.route("/export.json")
@login_required
def export_json():
    projects = _user_projects().order_by(Project.id).all()
    tasks = _user_tasks().order_by(Task.id).all()
    moods = (
        MoodEntry.query.filter(MoodEntry.user_id == current_user.id)
        .order_by(MoodEntry.date)
        .all()
    )
    payload = {
        "exported_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "user": {"name": current_user.name, "email": current_user.email},
        "projects": [
            {"id": p.id, "name": p.name, "color": p.color, "is_default": p.is_default}
            for p in projects
        ],
        "tasks": [
            {
                "id": t.id,
                "title": t.title,
                "description": t.description,
                "status": t.status,
                "priority": t.priority,
                "project_id": t.project_id,
                "due_date": t.due_date.isoformat() if t.due_date else None,
                "reminder_time": t.reminder_time,
                "created_at": t.created_at.isoformat(timespec="seconds") if t.created_at else None,
                "completed_at": t.completed_at.isoformat(timespec="seconds") if t.completed_at else None,
            }
            for t in tasks
        ],
        "moods": [
            {
                "date": m.date.isoformat(),
                "mood": m.mood,
                "stress": m.stress,
                "note": m.note,
            }
            for m in moods
        ],
    }
    body = json.dumps(payload, ensure_ascii=False, indent=2)
    return Response(
        body,
        content_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="focus-export-{_today().isoformat()}.json"'
        },
    )


# ---------------------------------------------------------------------------
# PWA
# ---------------------------------------------------------------------------

@main_bp.route("/manifest.webmanifest")
def manifest():
    return send_from_directory(
        current_app.static_folder,
        "manifest.webmanifest",
        mimetype="application/manifest+json",
    )


@main_bp.route("/sw.js")
def service_worker():
    response = send_from_directory(
        current_app.static_folder,
        "sw.js",
        mimetype="application/javascript",
    )
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


@main_bp.route("/offline")
def offline():
    return render_template("offline.html")
