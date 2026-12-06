"""Сквозные проверки и скриншоты для кейса «Фокус».

Запуск (из папки проекта, при работающем run.py):
    python scripts/capture.py
"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5002"
CASE_DIR = Path(__file__).resolve().parents[1]
ROOT = CASE_DIR.parents[1]
SHOTS = ROOT / "docs" / "screenshots" / "02-planner"
REPORTS = ROOT / "docs" / "testing"
DB_PATH = CASE_DIR / "instance" / "planner.db"

checks = []


def check(name, condition, detail=""):
    checks.append((name, bool(condition), detail))
    print(("OK   " if condition else "FAIL ") + name + (f" — {detail}" if detail else ""))


def login(page, email="demo@example.com", password="demo123"):
    page.goto(f"{BASE}/login")
    page.fill("#email", email)
    page.fill("#password", password)
    page.click("button[type=submit]")
    page.wait_for_url(f"{BASE}/")
    page.wait_for_selector("text=Ваш день")


def shot(page, name, full_page=True):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / name), full_page=full_page)
    print(f"     screenshot: {name}")


def no_horizontal_scroll(page):
    return page.evaluate(
        "() => ({scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth})"
    )


def csrf(page):
    return page.locator('meta[name="csrf-token"]').get_attribute("content")


def db_query(sql, params=()):
    conn = sqlite3.connect(DB_PATH)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def drag_card(page, task_id, column_status):
    page.evaluate(
        """([id, status]) => {
            const card = document.querySelector(`.task-card[data-task-id="${id}"]`);
            const zone = document.querySelector(`.board-column[data-status="${status}"] [data-dropzone]`);
            const dt = new DataTransfer();
            card.dispatchEvent(new DragEvent('dragstart', {bubbles: true, dataTransfer: dt}));
            zone.dispatchEvent(new DragEvent('dragover', {bubbles: true, dataTransfer: dt}));
            zone.dispatchEvent(new DragEvent('drop', {bubbles: true, dataTransfer: dt}));
            card.dispatchEvent(new DragEvent('dragend', {bubbles: true, dataTransfer: dt}));
        }""",
        [task_id, column_status],
    )
    page.wait_for_timeout(900)


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%H%M%S")
    task_title = f"QA задача {stamp}"
    bot_task_title = f"Задача от бота {stamp}"
    qa_email = f"qa+{stamp}@example.com"

    demo_task_id = db_query("select id from tasks order by id limit 1")[0][0]
    demo_open_count = db_query("select count(*) from tasks where status != 'done'")[0][0]

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        # ---------- anonymous ----------
        anon_context = browser.new_context(viewport={"width": 1440, "height": 1000})
        anon = anon_context.new_page()
        anon.goto(f"{BASE}/")
        check("Гость перенаправляется на вход", "/login" in anon.url)
        anon.goto(f"{BASE}/login")
        check("Страница входа открывается", anon.locator("h2").inner_text() == "Вход")
        shot(anon, "01-login.png", full_page=False)
        response = anon.goto(f"{BASE}/tasks/{demo_task_id}/edit")
        check("Гость не имеет доступа к задаче", "/login" in response.url)
        anon_context.close()

        # ---------- desktop: demo user ----------
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        login(page)

        check("Вход демо-пользователя", "Мария Ковалёва" in page.locator(".user-meta").inner_text())
        check("Заголовок «Сегодня»", page.locator("h1").inner_text() == "Ваш день")
        check("Блок прогресса дня присутствует", page.locator(".progress-ring").count() == 1)
        check("Рекомендация по нагрузке присутствует", page.locator(".recommendation").count() == 1)
        check("Кнопка озвучивания плана есть", page.locator("[data-speak-list]").count() == 1)
        shot(page, "02-today.png")

        # настроение через быструю форму
        page.check('.mood-quick-form input[name="mood"][value="5"]', force=True)
        page.check('.mood-quick-form input[name="stress"][value="2"]', force=True)
        page.fill('.mood-quick-form input[name="note"]', "Хороший день, есть ресурс")
        page.click('.mood-quick-form button[type="submit"]')
        page.wait_for_selector(".flash-success")
        check(
            "Быстрая отметка настроения сохраняется",
            "обновлена" in page.locator(".flash-success").inner_text().lower()
            or "сохранено" in page.locator(".flash-success").inner_text().lower(),
        )
        check("Рекомендация учитывает хорошее настроение", "сложной задачи" in page.locator(".recommendation h2").inner_text())
        check("Заметка настроения отображается", "Хороший день" in page.content())

        # задачи: канбан
        page.goto(f"{BASE}/tasks?view=board")
        check("Канбан открывается", page.locator(".board-column").count() == 3)
        check("Карточки задач отрисованы", page.locator(".task-card").count() >= 10)
        check("Колонки имеют счётчики", page.locator("[data-count]").count() == 3)
        shot(page, "03-tasks-board.png")

        # создание задачи
        page.goto(f"{BASE}/tasks/new")
        check("Форма новой задачи открывается", page.locator("h1").inner_text() == "Что нужно сделать?")
        shot(page, "04-task-form.png")
        page.fill("#title", task_title)
        page.fill("#description", "Проверка полного цикла: создание, перетаскивание, удаление.")
        page.select_option("#priority", "high")
        page.click("[data-set-due]")
        page.click("main form button[type=submit]")
        page.wait_for_selector(".flash-success")
        check("Задача создаётся через форму", "Задача добавлена." in page.locator(".flash-success").inner_text())
        check("Новая задача видна на канбане", page.locator(".task-card", has_text=task_title).count() == 1)

        task_id = db_query("select id from tasks where title = ?", (task_title,))[0][0]
        page.goto(f"{BASE}/tasks/{task_id}/edit")
        page.fill("#title", task_title + " (изменено)")
        page.click("main form button[type=submit]")
        page.wait_for_selector(".flash-success")
        check("Задача редактируется", "Изменения сохранены." in page.locator(".flash-success").inner_text())

        # drag-and-drop: todo -> doing
        page.goto(f"{BASE}/tasks?view=board")
        drag_card(page, task_id, "doing")
        card = page.locator(f'.task-card[data-task-id="{task_id}"]')
        check("Карточка перемещается в «В работе»", card.get_attribute("data-status") == "doing")
        status = db_query("select status from tasks where id = ?", (task_id,))[0][0]
        check("Статус сохраняется в базе после drag-and-drop", status == "doing", status)
        shot(page, "05-board-after-drag.png")

        # API статусов: вернуть в todo и проверить счётчики
        response = context.request.post(
            f"{BASE}/api/tasks/{task_id}/status",
            data={"status": "todo"},
            headers={"X-CSRFToken": csrf(page), "Content-Type": "application/json"},
        )
        payload = response.json()
        check("API смены статуса отвечает 200", response.status == 200, str(response.status))
        check("API возвращает счётчики колонок", payload.get("ok") and "counts" in payload)

        # список и фильтры
        page.goto(f"{BASE}/tasks?view=list")
        check("Список задач открывается", page.locator(".task-row").count() >= 10)
        shot(page, "06-tasks-list.png")
        page.goto(f"{BASE}/tasks?view=list&q=QA")
        check("Поиск по задачам работает", page.locator(".task-row", has_text=task_title).count() == 1)
        page.goto(f"{BASE}/tasks?view=list&priority=high")
        priorities = page.locator(".priority-text").all_inner_texts()
        check("Фильтр по приоритету работает", all("Высокий" in text for text in priorities))

        # настроение: отдельная страница
        page.goto(f"{BASE}/mood")
        check("Дневник настроения открывается", page.locator("h1").inner_text() == "Настроение и стресс")
        check("График настроения построен", page.locator("svg .chart-line").count() == 1)
        check("Журнал содержит записи", page.locator(".mood-entry").count() >= 10)
        shot(page, "07-mood.png")

        # статистика
        page.goto(f"{BASE}/stats")
        check("Статистика открывается", page.locator("h1").inner_text() == "Статистика")
        check("Сводные карточки отрисованы", page.locator(".stat-card").count() == 4)
        check("Таблица последних 14 дней есть", page.locator("table.data tbody tr").count() == 14)
        shot(page, "08-stats.png")

        # бот: команда добавления
        page.goto(f"{BASE}/bot")
        check("Страница бота открывается", page.locator("h1").inner_text() == "Бот «Фокус»")
        page.fill("#command", f"добавь задачу {bot_task_title} завтра")
        page.click(".chat-form button[type=submit]")
        page.wait_for_selector(f'.chat-message.bot .bubble:has-text("{bot_task_title}")')
        check("Бот добавляет задачу", page.locator(f'.bubble:has-text("{bot_task_title}")').count() >= 1)
        bot_reply = page.locator(".chat-message.bot .bubble").last.inner_text()
        check(
            "Бот сообщает номер и срок",
            "Добавил задачу #" in bot_reply and "со сроком" in bot_reply,
            bot_reply,
        )
        shot(page, "09-bot.png")

        page.fill("#command", "привет")
        page.click(".chat-form button[type=submit]")
        page.wait_for_selector('.chat-message.bot .bubble:has-text("Я Вас не понял")')
        check("Бот отвечает «Я Вас не понял» на неизвестную команду", True)

        page.fill("#command", "помощь")
        page.click(".chat-form button[type=submit]")
        page.wait_for_selector('.chat-message.bot .bubble:has-text("Я понимаю такие команды")')
        check("Бот показывает справку", True)

        bot_task_id = db_query("select id from tasks where title = ?", (bot_task_title,))[0][0]
        page.fill("#command", f"выполнено {bot_task_id}")
        page.click(".chat-form button[type=submit]")
        page.wait_for_selector('.chat-message.bot .bubble:has-text("Отметил")')
        bot_status = db_query("select status from tasks where id = ?", (bot_task_id,))[0][0]
        check("Бот закрывает задачу по номеру", bot_status == "done", bot_status)

        # настройки
        page.goto(f"{BASE}/settings")
        check("Настройки открываются", page.locator("h1").inner_text() == "Настройки")
        check("Проекты перечислены", page.locator(".project-item").count() == 4)
        page.check('.theme-choices input[name="theme"][value="dark"]', force=True)
        page.click(".prefs-form button[type=submit]")
        page.wait_for_selector(".flash-success")
        check("Тёмная тема сохраняется", page.locator("html").get_attribute("data-theme") == "dark")
        shot(page, "10-settings-dark.png")

        # тёмная тема на главной
        page.goto(f"{BASE}/")
        check("Тёмная тема применяется на всех страницах", page.locator("html").get_attribute("data-theme") == "dark")
        check("В тёмной теме виден контент", page.locator("h1").inner_text() == "Ваш день")
        shot(page, "11-today-dark.png")

        # вернуть светлую тему
        page.click("[data-theme-toggle]")
        page.wait_for_timeout(400)
        check("Переключатель темы работает без перезагрузки", page.locator("html").get_attribute("data-theme") == "light")

        # экспорт
        response = context.request.get(f"{BASE}/export.json")
        payload = response.json()
        check("Экспорт JSON отдаётся со статусом 200", response.status == 200)
        check("Экспорт содержит задачи и настроение", bool(payload.get("tasks")) and bool(payload.get("moods")))
        check("Экспорт не отдаёт пароли", "password" not in json.dumps(payload).lower())

        # PWA
        response = context.request.get(f"{BASE}/manifest.webmanifest")
        manifest = response.json()
        check("Манифест отдаётся", response.status == 200 and manifest.get("short_name") == "Фокус")
        check("Манифест содержит иконки 192 и 512", {icon["sizes"] for icon in manifest["icons"]} >= {"192x192", "512x512"})
        response = context.request.get(f"{BASE}/sw.js")
        check("Service worker отдаётся", response.status == 200 and "CACHE" in response.text())
        check("Service-Worker-Allowed равен /", response.headers.get("service-worker-allowed") == "/")
        response = context.request.get(f"{BASE}/offline")
        check("Офлайн-страница открывается", response.status == 200 and "Нет соединения" in response.text())
        for icon in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "icon.svg"):
            status = context.request.get(f"{BASE}/static/img/{icon}").status
            check(f"Иконка {icon} доступна", status == 200, str(status))

        # ошибки
        response = page.goto(f"{BASE}/tasks/999999/edit")
        check("Несуществующая задача отдаёт 404", response.status == 404)
        shot(page, "12-404.png", full_page=False)

        # удалить созданную задачу и задачу бота через интерфейс
        page.goto(f"{BASE}/tasks/{task_id}/edit")
        page.on("dialog", lambda dialog: dialog.accept())
        page.click(".danger-panel button[type=submit]")
        page.wait_for_selector(".flash-info")
        check("Задача удаляется через интерфейс", "Задача удалена." in page.locator(".flash-info").inner_text())
        check("Удалённой задачи нет в базе", not db_query("select id from tasks where id = ?", (task_id,)))

        # ---------- изоляция данных второго аккаунта ----------
        second_context = browser.new_context(viewport={"width": 1440, "height": 1000})
        second = second_context.new_page()
        second.goto(f"{BASE}/register")
        second.fill("#name", "Тестовый Пользователь")
        second.fill("#email", qa_email)
        second.fill("#password", "qapass123")
        second.fill("#password2", "qapass123")
        second.click("button[type=submit]")
        second.wait_for_url(f"{BASE}/")
        check("Регистрация создаёт отдельный аккаунт", "Тестовый Пользователь" in second.locator(".user-meta").inner_text())
        second.goto(f"{BASE}/tasks/new")
        project_options = second.locator("#project option").all_inner_texts()
        check("Новый аккаунт получает проект «Личное»", "Личное" in project_options, str(project_options))
        second.goto(f"{BASE}/")
        check("Новый аккаунт не видит чужие задачи", second.locator(".task-card, .task-row").count() == 0)
        response = second.goto(f"{BASE}/tasks/{demo_task_id}/edit")
        check("Чужая задача недоступна (404)", response.status == 404)
        response = second_context.request.get(f"{BASE}/export.json")
        second_export = response.json()
        check("Экспорт нового аккаунта пуст", second_export["tasks"] == [] and second_export["moods"] == [])
        second_context.close()

        # ---------- mobile 375 ----------
        mobile_context = browser.new_context(
            viewport={"width": 375, "height": 812},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
        )
        mobile = mobile_context.new_page()
        login(mobile)
        metrics = no_horizontal_scroll(mobile)
        check("Сегодня 375 px без горизонтального скролла", metrics["scroll"] <= metrics["client"] + 1, str(metrics))
        check("Мобильная нижняя навигация видна", mobile.locator(".bottom-nav").is_visible())
        shot(mobile, "13-mobile-today.png")

        mobile.goto(f"{BASE}/tasks?view=board")
        metrics = no_horizontal_scroll(mobile)
        check("Канбан 375 px без горизонтального скролла", metrics["scroll"] <= metrics["client"] + 1, str(metrics))
        shot(mobile, "14-mobile-board.png")

        mobile.goto(f"{BASE}/mood")
        metrics = no_horizontal_scroll(mobile)
        check("Настроение 375 px без горизонтального скролла", metrics["scroll"] <= metrics["client"] + 1, str(metrics))
        shot(mobile, "15-mobile-mood.png")

        mobile.goto(f"{BASE}/stats")
        metrics = no_horizontal_scroll(mobile)
        check("Статистика 375 px без горизонтального скролла", metrics["scroll"] <= metrics["client"] + 1, str(metrics))
        shot(mobile, "16-mobile-stats.png")

        mobile.goto(f"{BASE}/")
        mobile.click("[data-menu-toggle]")
        mobile.wait_for_selector(".sidebar.is-open")
        check("Мобильное меню открывается", "is-open" in mobile.locator("[data-sidebar]").get_attribute("class"))
        shot(mobile, "17-mobile-menu.png", full_page=False)

        mobile.set_viewport_size({"width": 360, "height": 800})
        mobile.goto(f"{BASE}/settings")
        metrics = no_horizontal_scroll(mobile)
        check("Настройки 360 px без горизонтального скролла", metrics["scroll"] <= metrics["client"] + 1, str(metrics))
        shot(mobile, "18-mobile-settings.png")

        mobile.goto(f"{BASE}/offline")
        metrics = no_horizontal_scroll(mobile)
        check("Офлайн-страница 360 px без горизонтального скролла", metrics["scroll"] <= metrics["client"] + 1, str(metrics))
        shot(mobile, "19-mobile-offline.png")

        browser.close()

    # ---------- очистка тестовых данных ----------
    conn = sqlite3.connect(DB_PATH)
    try:
        qa_users = conn.execute("select id from users where email like 'qa+%@example.com'").fetchall()
        for (user_id,) in qa_users:
            conn.execute("delete from tasks where user_id = ?", (user_id,))
            conn.execute("delete from mood_entries where user_id = ?", (user_id,))
            conn.execute("delete from command_logs where user_id = ?", (user_id,))
            conn.execute("delete from projects where user_id = ?", (user_id,))
            conn.execute("delete from users where id = ?", (user_id,))
        conn.execute("delete from tasks where title like 'QA задача %' or title like 'Задача от бота %'")
        conn.commit()
    finally:
        conn.close()

    # ---------- отчёт ----------
    passed = sum(1 for _, ok, _ in checks if ok)
    lines = [
        "# Тестирование MVP №2 «Фокус»",
        "",
        f"Дата прогона: {datetime.now().strftime('%d.%m.%Y %H:%M')}",
        f"Проверок: {len(checks)}, успешно: {passed}, ошибок: {len(checks) - passed}.",
        "",
        "| № | Проверка | Результат | Комментарий |",
        "|---|----------|-----------|-------------|",
    ]
    for index, (name, ok, detail) in enumerate(checks, 1):
        lines.append(f"| {index} | {name} | {'✅' if ok else '❌'} | {detail} |")
    lines += ["", "Скриншоты: `docs/screenshots/02-planner/`.", ""]
    (REPORTS / "02-planner-test-report.md").write_text("\n".join(lines), encoding="utf-8")

    print(f"\nИтого: {passed}/{len(checks)} проверок прошли.")
    if passed != len(checks):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
