import random
from datetime import date, datetime, time, timedelta

import click
from flask.cli import with_appcontext

from . import db
from .models import CommandLog, MoodEntry, Project, Task, User


def seed_demo(reset=False):
    """Заполнить базу демонстрационными задачами и настроением."""
    if reset:
        db.drop_all()
        db.create_all()
        click.echo("База очищена.")
    elif User.query.first():
        click.echo("Данные уже существуют. Запустите: flask seed --reset")
        return

    user = User(
        name="Мария Ковалёва",
        email="demo@example.com",
        theme="light",
        reminders_enabled=True,
    )
    user.set_password("demo123")
    db.session.add(user)
    db.session.flush()

    projects = {
        "Личное": Project(user_id=user.id, name="Личное", color="#6366f1", is_default=True),
        "Работа": Project(user_id=user.id, name="Работа", color="#0ea5e9"),
        "Здоровье": Project(user_id=user.id, name="Здоровье", color="#22c55e"),
        "Учёба": Project(user_id=user.id, name="Учёба", color="#f59e0b"),
    }
    db.session.add_all(projects.values())
    db.session.flush()

    today = date.today()

    def due(offset):
        return today + timedelta(days=offset)

    tasks_seed = [
        # title, project, status, priority, due offset, time, description
        ("Разобрать входящие письма", "Работа", "done", "normal", 0, "09:30", "Ответить на письма клиентов и очистить inbox."),
        ("Созвон с командой по спринту", "Работа", "doing", "high", 0, "11:00", "Обсудить прогресс и блокеры."),
        ("Написать план на неделю", "Личное", "todo", "high", 0, "12:30", "Три главные цели и место для отдыха."),
        ("Прогулка 30 минут", "Здоровье", "todo", "normal", 0, "18:00", "Без телефона, просто проветриться."),
        ("Подготовить макет лендинга", "Работа", "doing", "high", 1, "10:00", "Первый экран и блок с преимуществами."),
        ("Прочитать главу по SQL", "Учёба", "todo", "normal", 1, "20:00", "Глава 4: оконные функции."),
        ("Записаться к стоматологу", "Здоровье", "todo", "high", 2, "09:00", ""),
        ("Сдать отчёт за квартал", "Работа", "todo", "high", 3, "17:00", "Сверить цифры с бухгалтерией."),
        ("Купить продукты на неделю", "Личное", "todo", "low", 3, "19:00", ""),
        ("Тренировка в зале", "Здоровье", "done", "normal", -1, "18:30", ""),
        ("Позвонить родителям", "Личное", "done", "normal", -2, "20:00", ""),
        ("Доделать презентацию", "Работа", "done", "high", -3, "15:00", ""),
        ("Проверить домашку по курсу", "Учёба", "todo", "normal", -1, "", "Просроченная задача для демонстрации."),
        ("Оплатить интернет", "Личное", "todo", "normal", -2, "", "Просроченная задача для демонстрации."),
        ("Составить список книг на месяц", "Личное", "todo", "low", None, "", ""),
        ("Идеи для пет-проекта", "Работа", "todo", "low", None, "", ""),
        ("Разобрать фотоархив", "Личное", "done", "low", -5, "", ""),
        ("Сходить на массаж", "Здоровье", "done", "normal", -6, "", ""),
        ("Обновить резюме", "Работа", "done", "normal", -8, "", ""),
        ("Повторить английские слова", "Учёба", "done", "low", -9, "", ""),
        ("Сделать зарядку", "Здоровье", "done", "low", -10, "", ""),
        ("Спланировать отпуск", "Личное", "todo", "normal", 7, "", "Выбрать даты и посмотреть билеты."),
    ]

    for title, project, status, priority, offset, reminder, description in tasks_seed:
        task_due = due(offset) if offset is not None else None
        completed_at = None
        if status == "done":
            completed_at = datetime.combine(
                task_due or (today - timedelta(days=1)),
                time(hour=12 + (len(title) % 6)),
            )
        db.session.add(
            Task(
                user_id=user.id,
                project_id=projects[project].id,
                title=title,
                description=description,
                status=status,
                priority=priority,
                due_date=task_due,
                reminder_time=reminder or None,
                completed_at=completed_at,
            )
        )

    # Настроение за последние 14 дней: волна с несколькими спокойными и тревожными днями.
    rng = random.Random(7)
    patterns = [
        (3, 3), (4, 2), (2, 5), (3, 4), (4, 3), (5, 2), (4, 2),
        (3, 3), (2, 4), (3, 3), (4, 2), (4, 3), (3, 3), (3, 3),
    ]
    notes = {
        0: "Спокойный день, много встреч.",
        2: "Много задач, чувствую усталость.",
        5: "Отличный день: успела всё важное.",
        8: "Дедлайн близко, немного тревожно.",
    }
    for index in range(14):
        day = today - timedelta(days=13 - index)
        mood_value, stress_value = patterns[index]
        db.session.add(
            MoodEntry(
                user_id=user.id,
                date=day,
                mood=mood_value,
                stress=stress_value,
                note=notes.get(index, ""),
            )
        )

    history = [
        ("добавь задачу Позвонить в банк завтра", "Добавил задачу «Позвонить в банк» со сроком завтра."),
        ("покажи задачи", "Открытые задачи: #3 Написать план на неделю, #5 Подготовить макет лендинга."),
        ("настроение 4 2", "Записал: настроение 4/5, стресс 2/5. Есть ресурс на важное."),
        ("выполнено 10", "Отметил «Тренировка в зале» выполненной. Так держать!"),
        ("настроение 3 3", "Записал: настроение 3/5, стресс 3/5. Планируйте короткие перерывы."),
        ("удали 99", "Задача #99 не найдена."),
        ("привет", "Я Вас не понял. Напишите «помощь»."),
    ]
    for offset, (text, reply) in enumerate(reversed(history)):
        db.session.add(
            CommandLog(
                user_id=user.id,
                text=text,
                reply=reply,
                created_at=datetime.utcnow() - timedelta(minutes=15 * offset),
            )
        )

    db.session.commit()
    click.echo(f"Готово: {len(tasks_seed)} задач, 14 отметок настроения, 4 проекта.")
    click.echo("Демо-доступ: demo@example.com / demo123")


@click.command("seed")
@click.option("--reset", is_flag=True, help="Удалить все данные и создать демо-набор заново.")
@with_appcontext
def seed_command(reset):
    """Заполнить базу демонстрационными задачами и настроением."""
    seed_demo(reset=reset)
