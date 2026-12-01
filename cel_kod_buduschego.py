# -*- coding: utf-8 -*-
"""
«Цель. Код будущего» — приложение для планирования целей.
Олимпиада «Физтех.Код будущего», второй тур, задача 1.

Запуск:            python cel_kod_buduschego.py
Сборка в .exe:     pyinstaller --onefile --windowed cel_kod_buduschego.py
Готовый exe появится в папке dist (приложение полностью офлайн,
данные хранятся в goals_data.json рядом с программой).
"""

import json
import math
import os
import sys
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from datetime import datetime, timedelta

APP_TITLE = "Цель. Код будущего"
FILE_NAME = "goals_data.json"
STATUSES = ["Создана", "Активна", "Завершена", "Отменена"]
REMINDER_DAYS = 3           # за сколько дней напоминать о сроке
CHECK_INTERVAL_MS = 60_000  # период проверки напоминаний
DT_FMT = "%d.%m.%Y %H:%M"
DT_HINT = "ДД.ММ.ГГГГ ЧЧ:ММ"

DONE_MSG = "Цель достигнута. Отличная работа!"


# ---------------------------------------------------------------- утилиты ---
def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


DATA_PATH = os.path.join(app_dir(), FILE_NAME)


def parse_dt(text):
    text = (text or "").strip()
    for fmt in (DT_FMT, "%d.%m.%Y %H:%M:%S", "%d.%m.%Y"):
        try:
            d = datetime.strptime(text, fmt)
            return d.replace(second=0, microsecond=0)
        except ValueError:
            continue
    return None


def fmt_dt(iso):
    if not iso:
        return "—"
    return datetime.fromisoformat(iso).strftime(DT_FMT)


def round_progress(done, total):
    """Прогресс = (выполнено*100)/всего, округление до целого по правилам."""
    if not total:
        return 0
    return int(done * 100 / total + 0.5)


class GoalApp:
    def __init__(self, root):
        self.root = root
        root.title(APP_TITLE)
        root.geometry("1120x680")
        root.minsize(920, 560)

        self.goals = []
        self.tasks = []
        self.next_id = 1
        self.reminded = {}          # task_id -> deadline_iso (уже показанное напоминание)
        self.separate_done = tk.BooleanVar(value=True)

        self.load()
        self.build_menu()
        self.build_ui()
        self.refresh_goals()
        self.check_reminders()
        self.root.after(CHECK_INTERVAL_MS, self.loop_check)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------- данные ---
    def load(self):
        try:
            with open(DATA_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.goals = data.get("goals", [])
            self.tasks = data.get("tasks", [])
            self.next_id = data.get("next_id", 1)
        except (OSError, ValueError):
            self.goals, self.tasks, self.next_id = [], [], 1

    def save(self):
        with open(DATA_PATH, "w", encoding="utf-8") as f:
            json.dump({"goals": self.goals, "tasks": self.tasks,
                       "next_id": self.next_id}, f, ensure_ascii=False, indent=1)

    def on_close(self):
        self.save()
        self.root.destroy()

    def goal_by_id(self, gid):
        for g in self.goals:
            if g["id"] == gid:
                return g
        return None

    def goal_tasks(self, gid):
        ts = [t for t in self.tasks if t["goal_id"] == gid]
        ts.sort(key=lambda t: t["deadline"])
        return ts

    def new_id(self):
        i = self.next_id
        self.next_id += 1
        return i

    # -------------------------------------------------------------- меню ----
    def build_menu(self):
        bar = tk.Menu(self.root)
        m_file = tk.Menu(bar, tearoff=0)
        m_file.add_command(label="Заполнить тестовыми данными", command=self.seed_demo)
        m_file.add_command(label="Сохранить данные", command=lambda: (self.save(),
                           messagebox.showinfo(APP_TITLE, "Данные сохранены.")))
        m_file.add_separator()
        m_file.add_command(label="Выход", command=self.on_close)
        bar.add_cascade(label="Файл", menu=m_file)

        m_rep = tk.Menu(bar, tearoff=0)
        m_rep.add_command(label="Открыть отчёт «Динамика достижения целей»", command=self.open_report)
        bar.add_cascade(label="Отчёт", menu=m_rep)

        m_set = tk.Menu(bar, tearoff=0)
        m_set.add_command(label="Напоминать за N дней до срока...",
                          command=self.set_reminder_days)
        bar.add_cascade(label="Настройки", menu=m_set)
        self.root.config(menu=bar)

    def set_reminder_days(self):
        global REMINDER_DAYS
        n = simpledialog.askinteger("Настройки", "За сколько дней до срока напоминать?",
                                    parent=self.root, initialvalue=REMINDER_DAYS,
                                    minvalue=1, maxvalue=60)
        if n:
            REMINDER_DAYS = n
            self.reminded.clear()
            self.check_reminders()

    # ---------------------------------------------------------- интерфейс ---
    def build_ui(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Treeview.Heading", font=("TkDefaultFont", 10, "bold"))
        style.configure("Card.TLabelframe", padding=8)

        main = ttk.Frame(self.root, padding=8)
        main.pack(fill=tk.BOTH, expand=True)

        # ---- левая колонка: цели
        left = ttk.Frame(main)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))

        top = ttk.Frame(left)
        top.pack(fill=tk.X)
        ttk.Label(top, text="Цели").pack(side=tk.LEFT)
        ttk.Label(top, text="  поиск:").pack(side=tk.LEFT)
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.refresh_goals())
        ttk.Entry(top, textvariable=self.search_var, width=18).pack(side=tk.LEFT, padx=4)
        self.sort_var = tk.StringVar(value="По сроку")
        ttk.Combobox(top, textvariable=self.sort_var, width=14, state="readonly",
                     values=["По сроку", "По статусу", "По названию"],
                     ).pack(side=tk.RIGHT)
        self.sort_var.trace_add("write", lambda *_: self.refresh_goals())

        self.goals_tree = ttk.Treeview(left, columns=("deadline", "status", "progress"),
                                       show="tree headings", height=13)
        self.goals_tree.heading("#0", text="Название")
        self.goals_tree.heading("deadline", text="Срок")
        self.goals_tree.heading("status", text="Статус")
        self.goals_tree.heading("progress", text="Прогресс")
        self.goals_tree.column("#0", width=220)
        self.goals_tree.column("deadline", width=120, anchor=tk.CENTER)
        self.goals_tree.column("status", width=90, anchor=tk.CENTER)
        self.goals_tree.column("progress", width=80, anchor=tk.CENTER)
        self.goals_tree.pack(fill=tk.BOTH, expand=True, pady=4)
        self.goals_tree.bind("<<TreeviewSelect>>", lambda e: self.on_goal_select())
        self.goals_tree.bind("<Double-1>", lambda e: self.edit_goal())

        gb = ttk.Frame(left)
        gb.pack(fill=tk.X)
        for text, cmd in (("＋ Цель", self.add_goal), ("✎ Редактировать", self.edit_goal),
                          ("🗑 Удалить", self.del_goal), ("⧉ Копировать", self.copy_goal)):
            ttk.Button(gb, text=text, command=cmd).pack(side=tk.LEFT, padx=2, pady=3)

        # ---- правая колонка: задачи
        right = ttk.Frame(main)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        tt = ttk.Frame(right)
        tt.pack(fill=tk.X)
        ttk.Label(tt, text="Задачи выбранной цели").pack(side=tk.LEFT)
        ttk.Checkbutton(tt, text="Показывать выполненные отдельно",
                        variable=self.separate_done,
                        command=self.refresh_tasks).pack(side=tk.RIGHT)

        self.tasks_tree = ttk.Treeview(right, columns=("deadline", "done"),
                                       show="tree headings", height=13)
        self.tasks_tree.heading("#0", text="Этап")
        self.tasks_tree.heading("deadline", text="Срок")
        self.tasks_tree.heading("done", text="Выполнено")
        self.tasks_tree.column("#0", width=250)
        self.tasks_tree.column("deadline", width=130, anchor=tk.CENTER)
        self.tasks_tree.column("done", width=100, anchor=tk.CENTER)
        self.tasks_tree.pack(fill=tk.BOTH, expand=True, pady=4)
        self.tasks_tree.bind("<Double-1>", lambda e: self.edit_task())
        self.tasks_tree.tag_configure("done", foreground="#8a8a8a",
                                      font=("TkDefaultFont", 10, "overstrike"))
        self.tasks_tree.tag_configure("current", font=("TkDefaultFont", 10, "bold"))
        self.tasks_tree.tag_configure("future", font=("TkDefaultFont", 10))
        self.tasks_tree.tag_configure("section", foreground="#555555",
                                      font=("TkDefaultFont", 9, "italic"))

        tb = ttk.Frame(right)
        tb.pack(fill=tk.X)
        for text, cmd in (("＋ Задача", self.add_task), ("✎ Редактировать", self.edit_task),
                          ("🗑 Удалить", self.del_task), ("⧉ Копировать", self.copy_task),
                          ("✓ Выполнено", self.toggle_done)):
            ttk.Button(tb, text=text, command=cmd).pack(side=tk.LEFT, padx=2, pady=3)

        # ---- карточка цели внизу
        card = ttk.LabelFrame(main, text="Карточка цели", style="Card.TLabelframe")
        card.pack(fill=tk.X, side=tk.BOTTOM, pady=(6, 0))
        self.card_name = ttk.Label(card, text="Выберите цель", font=("TkDefaultFont", 11, "bold"))
        self.card_name.grid(row=0, column=0, columnspan=2, sticky="w")
        self.card_info = ttk.Label(card, text="", justify=tk.LEFT)
        self.card_info.grid(row=1, column=0, columnspan=2, sticky="w")
        self.card_progress = ttk.Progressbar(card, length=320, maximum=100)
        self.card_progress.grid(row=2, column=0, sticky="w", pady=4)
        self.card_pct = ttk.Label(card, text="")
        self.card_pct.grid(row=2, column=1, sticky="w", padx=8)

        self.on_goal_select()

    # ------------------------------------------------------------ цели ------
    def sorted_goals(self):
        key = self.sort_var.get()
        if key == "По названию":
            return sorted(self.goals, key=lambda g: g["name"].lower())
        if key == "По статусу":
            return sorted(self.goals, key=lambda g: (STATUSES.index(g["status"]),
                                                     g["deadline"]))
        return sorted(self.goals, key=lambda g: g["deadline"])

    def refresh_goals(self):
        sel = self.get_selected_goal_id()
        self.goals_tree.delete(*self.goals_tree.get_children())
        query = self.search_var.get().lower()
        for g in self.sorted_goals():
            if query and query not in g["name"].lower():
                continue
            done = sum(1 for t in self.goal_tasks(g["id"]) if t["done"])
            total = len(self.goal_tasks(g["id"]))
            p = round_progress(done, total)
            self.goals_tree.insert("", tk.END, iid=str(g["id"]),
                                   text=g["name"],
                                   values=(fmt_dt(g["deadline"]), g["status"], f"{p}%"))
        if sel:
            for iid in self.goals_tree.get_children():
                if iid == str(sel):
                    self.goals_tree.selection_set(iid)
                    break
        self.on_goal_select()

    def get_selected_goal(self):
        sel = self.goals_tree.selection()
        if not sel:
            return None
        return self.goal_by_id(int(sel[0]))

    def get_selected_task(self):
        sel = self.tasks_tree.selection()
        if not sel or not sel[0].startswith("t"):
            return None
        tid = int(sel[0][1:])
        for t in self.tasks:
            if t["id"] == tid:
                return t
        return None

    def on_goal_select(self):
        g = self.get_selected_goal()
        if not g:
            self.card_name.config(text="Выберите цель")
            self.card_info.config(text="")
            self.card_progress.config(value=0)
            self.card_pct.config(text="")
            self.tasks_tree.delete(*self.tasks_tree.get_children())
            return
        tasks = self.goal_tasks(g["id"])
        done = sum(1 for t in tasks if t["done"])
        p = round_progress(done, len(tasks))
        self.card_name.config(text=g["name"])
        desc = g["desc"].strip() or "—"
        self.card_info.config(text=f"Статус: {g['status']}   Срок: {fmt_dt(g['deadline'])}\n"
                                   f"Описание: {desc[:160]}")
        self.card_progress.config(value=p)
        self.card_pct.config(text=f"{p}%  ({done} из {len(tasks)})")
        self.refresh_tasks()

    def add_goal(self):
        self.goal_dialog(None)

    def edit_goal(self):
        g = self.get_selected_goal()
        if not g:
            messagebox.showwarning(APP_TITLE, "Выберите цель в списке.")
            return
        self.goal_dialog(g)

    def del_goal(self):
        g = self.get_selected_goal()
        if not g:
            messagebox.showwarning(APP_TITLE, "Выберите цель в списке.")
            return
        if not messagebox.askyesno(APP_TITLE,
                                   f"Удалить цель «{g['name']}» и все её задачи?"):
            return
        self.goals.remove(g)
        self.tasks = [t for t in self.tasks if t["goal_id"] != g["id"]]
        self.save()
        self.refresh_goals()
        self.refresh_tasks()

    def copy_goal(self):
        g = self.get_selected_goal()
        if not g:
            messagebox.showwarning(APP_TITLE, "Выберите цель в списке.")
            return
        new = dict(g)
        new["id"] = self.new_id()
        new["name"] = g["name"] + " (копия)"
        new["status"] = "Создана"
        self.goals.append(new)
        for t in self.goal_tasks(g["id"]):
            c = dict(t)
            c["id"] = self.new_id()
            c["goal_id"] = new["id"]
            self.tasks.append(c)
        self.save()
        self.refresh_goals()

    def goal_dialog(self, goal):
        win = tk.Toplevel(self.root)
        win.title("Новая цель" if goal is None else "Редактирование цели")
        win.transient(self.root)
        win.grab_set()
        frm = ttk.Frame(win, padding=10)
        frm.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frm, text="Название:").grid(row=0, column=0, sticky="w")
        e_name = ttk.Entry(frm, width=48)
        e_name.grid(row=1, column=0, columnspan=2, sticky="we", pady=(0, 6))

        ttk.Label(frm, text="Описание:").grid(row=2, column=0, sticky="nw")
        t_desc = tk.Text(frm, width=46, height=5, wrap=tk.WORD)
        t_desc.grid(row=3, column=0, columnspan=2, sticky="we", pady=(0, 6))

        ttk.Label(frm, text=f"Срок выполнения ({DT_HINT}):").grid(row=4, column=0, sticky="w")
        e_dt = ttk.Entry(frm, width=24)
        e_dt.grid(row=5, column=0, sticky="w", pady=(0, 6))

        ttk.Label(frm, text="Статус:").grid(row=6, column=0, sticky="w")
        cb_status = ttk.Combobox(frm, values=STATUSES, state="readonly", width=21)
        cb_status.grid(row=7, column=0, sticky="w", pady=(0, 10))

        if goal:
            e_name.insert(0, goal["name"])
            t_desc.insert("1.0", goal["desc"])
            e_dt.insert(0, fmt_dt(goal["deadline"]))
            cb_status.set(goal["status"])
        else:
            e_dt.insert(0, (datetime.now() + timedelta(days=30)).strftime(DT_FMT))
            cb_status.set("Активна")

        def on_save():
            name = e_name.get().strip()
            if not name:
                messagebox.showwarning(APP_TITLE, "Укажите название цели.", parent=win)
                return
            d = parse_dt(e_dt.get())
            if not d:
                messagebox.showwarning(APP_TITLE, f"Неверный формат даты. Пример: "
                                       f"{(datetime.now()+timedelta(days=1)).strftime(DT_FMT)}",
                                       parent=win)
                return
            new_deadline = d.isoformat()
            status = cb_status.get()
            # срок цели не может стать раньше сроков её задач
            if goal:
                for t in self.goal_tasks(goal["id"]):
                    if t["deadline"] > new_deadline:
                        messagebox.showwarning(APP_TITLE,
                            f"Срок цели не может быть раньше срока задачи «{t['name']}» "
                            f"({fmt_dt(t['deadline'])}).", parent=win)
                        return
            if goal:
                goal["name"], goal["desc"] = name, t_desc.get("1.0", tk.END).strip()
                goal["deadline"], goal["status"] = new_deadline, status
            else:
                self.goals.append({"id": self.new_id(), "name": name,
                                   "desc": t_desc.get("1.0", tk.END).strip(),
                                   "deadline": new_deadline, "status": status})
            self.save()
            self.reminded.clear()
            self.refresh_goals()
            win.destroy()

        ttk.Button(frm, text="Сохранить", command=on_save).grid(row=8, column=0, sticky="w")
        ttk.Button(frm, text="Отмена", command=win.destroy).grid(row=8, column=1, sticky="e")

    # ------------------------------------------------------------ задачи ----
    def selected_goal_for_task(self):
        g = self.get_selected_goal()
        if not g:
            messagebox.showwarning(APP_TITLE, "Сначала выберите цель в списке слева.")
        return g

    def add_task(self):
        g = self.selected_goal_for_task()
        if g:
            self.task_dialog(g, None)

    def edit_task(self):
        t = self.get_selected_task()
        if not t:
            messagebox.showwarning(APP_TITLE, "Выберите задачу в списке.")
            return
        self.task_dialog(self.goal_by_id(t["goal_id"]), t)

    def del_task(self):
        t = self.get_selected_task()
        if not t:
            messagebox.showwarning(APP_TITLE, "Выберите задачу в списке.")
            return
        if messagebox.askyesno(APP_TITLE, f"Удалить задачу «{t['name']}»?"):
            self.tasks.remove(t)
            self.save()
            self.refresh_goals()

    def copy_task(self):
        t = self.get_selected_task()
        if not t:
            messagebox.showwarning(APP_TITLE, "Выберите задачу в списке.")
            return
        d = datetime.fromisoformat(t["deadline"]) + timedelta(days=1)
        for _ in range(400):  # подбираем свободную дату, следующую за предыдущими
            err = self.task_date_error(self.goal_by_id(t["goal_id"]), None, d.isoformat())
            if not err:
                break
            d += timedelta(days=1)
        else:
            messagebox.showwarning(APP_TITLE, "Не удалось подобрать дату для копии.")
            return
        self.tasks.append({"id": self.new_id(), "goal_id": t["goal_id"],
                           "name": t["name"] + " (копия)", "desc": t["desc"],
                           "deadline": d.isoformat(), "done": False})
        self.save()
        self.reminded.clear()
        self.refresh_goals()

    def task_date_error(self, goal, editing_task, new_deadline_iso):
        """Проверки сроков задачи. Возвращает текст ошибки или None."""
        new_d = datetime.fromisoformat(new_deadline_iso)
        if new_d > datetime.fromisoformat(goal["deadline"]):
            return (f"Срок задачи не может превышать срок достижения цели "
                    f"({fmt_dt(goal['deadline'])}).")
        others = self.goal_tasks(goal["id"])
        if editing_task:
            others = [t for t in others if t["id"] != editing_task["id"]]
        else:
            others = others[:]
        if not others:
            return None
        if editing_task is None:
            prev = others[-1]  # самая поздняя из существующих
            if new_d <= datetime.fromisoformat(prev["deadline"]):
                return (f"Дата выполнения задачи должна быть позже предыдущего этапа "
                        f"«{prev['name']}» ({fmt_dt(prev['deadline'])}).")
        else:
            cur_d = datetime.fromisoformat(editing_task["deadline"])
            before = [t for t in others if t["deadline"] <= cur_d.isoformat()]
            after = [t for t in others if t["deadline"] > cur_d.isoformat()]
            if before:
                prev = before[-1]
                if new_d <= datetime.fromisoformat(prev["deadline"]):
                    return (f"Дата выполнения задачи должна быть позже предыдущего этапа "
                            f"«{prev['name']}» ({fmt_dt(prev['deadline'])}).")
            if after:
                nxt = after[0]
                if new_d >= datetime.fromisoformat(nxt["deadline"]):
                    return (f"Дата выполнения задачи не может быть позже следующего "
                            f"этапа «{nxt['name']}» ({fmt_dt(nxt['deadline'])}).")
        return None

    def complete_error(self, goal, task):
        """Нельзя выполнить задачу, пока не выполнены предыдущие этапы."""
        earlier = [t for t in self.goal_tasks(goal["id"])
                   if t["id"] != task["id"] and t["deadline"] < task["deadline"]]
        not_done = [t for t in earlier if not t["done"]]
        if not_done:
            return (f"Нельзя отметить задачу выполненной: предыдущий этап "
                    f"«{not_done[-1]['name']}» ещё не завершён.")
        return None

    def toggle_done(self):
        t = self.get_selected_task()
        if not t:
            messagebox.showwarning(APP_TITLE, "Выберите задачу в списке.")
            return
        g = self.goal_by_id(t["goal_id"])
        if t["done"]:
            t["done"] = False
            if g["status"] == "Завершена":
                g["status"] = "Активна"
        else:
            err = self.complete_error(g, t)
            if err:
                messagebox.showwarning(APP_TITLE, err)
                return
            t["done"] = True
            self.check_goal_completed(g)
        self.save()
        self.reminded.clear()
        self.refresh_goals()

    def check_goal_completed(self, g):
        tasks = self.goal_tasks(g["id"])
        if tasks and all(t["done"] for t in tasks) and g["status"] != "Завершена":
            g["status"] = "Завершена"
            messagebox.showinfo(APP_TITLE, DONE_MSG)
            return True
        return False

    def refresh_tasks(self):
        g = self.get_selected_goal()
        self.tasks_tree.delete(*self.tasks_tree.get_children())
        if not g:
            return
        tasks = self.goal_tasks(g["id"])
        current = next((t for t in tasks if not t["done"]), None)
        if self.separate_done.get():
            open_items = [t for t in tasks if not t["done"]]
            done_items = [t for t in tasks if t["done"]]
            for t in open_items:
                self.insert_task_row(g, t, "current" if t is current else "future")
            if done_items:
                self.tasks_tree.insert("", tk.END, iid="hdr_done", text="─ Завершённые задачи ─",
                                       values=("", ""), tags=("section",), open=False)
                for t in done_items:
                    self.insert_task_row(g, t, "done")
        else:
            for t in tasks:
                tag = "done" if t["done"] else ("current" if t is current else "future")
                self.insert_task_row(g, t, tag)

    def insert_task_row(self, g, t, tag):
        self.tasks_tree.insert("", tk.END, iid=f"t{t['id']}",
                               text=("✓ " if t["done"] else "") + t["name"],
                               values=(fmt_dt(t["deadline"]),
                                       "✔ да" if t["done"] else "— нет"),
                               tags=(tag,))

    def task_dialog(self, goal, task):
        win = tk.Toplevel(self.root)
        win.title("Новая задача" if task is None else "Редактирование задачи")
        win.transient(self.root)
        win.grab_set()
        frm = ttk.Frame(win, padding=10)
        frm.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frm, text=f"Цель: {goal['name']}").grid(row=0, column=0, columnspan=2,
                                                          sticky="w", pady=(0, 8))
        ttk.Label(frm, text="Название:").grid(row=1, column=0, sticky="w")
        e_name = ttk.Entry(frm, width=48)
        e_name.grid(row=2, column=0, columnspan=2, sticky="we", pady=(0, 6))

        ttk.Label(frm, text="Описание:").grid(row=3, column=0, sticky="nw")
        t_desc = tk.Text(frm, width=46, height=5, wrap=tk.WORD)
        t_desc.grid(row=4, column=0, columnspan=2, sticky="we", pady=(0, 6))

        ttk.Label(frm, text=f"Срок выполнения ({DT_HINT}):").grid(row=5, column=0, sticky="w")
        e_dt = ttk.Entry(frm, width=24)
        e_dt.grid(row=6, column=0, sticky="w", pady=(0, 6))

        done_var = tk.BooleanVar(value=bool(task and task["done"]))
        ttk.Checkbutton(frm, text="Отметка о выполнении", variable=done_var).grid(
            row=7, column=0, sticky="w", pady=(0, 10))

        if task:
            e_name.insert(0, task["name"])
            t_desc.insert("1.0", task["desc"])
            e_dt.insert(0, fmt_dt(task["deadline"]))
        else:
            nxt = self.goal_tasks(goal["id"])
            if nxt:
                d = datetime.fromisoformat(nxt[-1]["deadline"]) + timedelta(days=7)
            else:
                d = datetime.now() + timedelta(days=7)
            e_dt.insert(0, d.strftime(DT_FMT))

        def on_save():
            name = e_name.get().strip()
            if not name:
                messagebox.showwarning(APP_TITLE, "Укажите название задачи.", parent=win)
                return
            d = parse_dt(e_dt.get())
            if not d:
                messagebox.showwarning(APP_TITLE, f"Неверный формат даты. Пример: "
                                       f"{(datetime.now()+timedelta(days=1)).strftime(DT_FMT)}",
                                       parent=win)
                return
            iso = d.isoformat()
            err = self.task_date_error(goal, task, iso)
            if err:
                messagebox.showwarning(APP_TITLE, err, parent=win)
                return
            want_done = done_var.get()
            if task is None:
                obj = {"id": self.new_id(), "goal_id": goal["id"], "name": name,
                       "desc": t_desc.get("1.0", tk.END).strip(),
                       "deadline": iso, "done": False}
                self.tasks.append(obj)
            else:
                obj = task
                obj["name"], obj["desc"], obj["deadline"] = name, t_desc.get("1.0",
                                                                            tk.END).strip(), iso
            if want_done and not obj["done"]:
                err = self.complete_error(goal, obj)
                if err:
                    if task is None:
                        self.tasks.remove(obj)
                    messagebox.showwarning(APP_TITLE, err, parent=win)
                    return
                obj["done"] = True
            elif not want_done and obj["done"]:
                obj["done"] = False
                if goal["status"] == "Завершена":
                    goal["status"] = "Активна"
            self.save()
            self.reminded.clear()
            if obj["done"]:
                self.check_goal_completed(goal)
            self.refresh_goals()
            win.destroy()

        ttk.Button(frm, text="Сохранить", command=on_save).grid(row=8, column=0, sticky="w")
        ttk.Button(frm, text="Отмена", command=win.destroy).grid(row=8, column=1, sticky="e")

    # --------------------------------------------------------- напоминания --
    def loop_check(self):
        try:
            self.check_reminders()
        finally:
            self.root.after(CHECK_INTERVAL_MS, self.loop_check)

    def check_reminders(self):
        now = datetime.now()
        for t in list(self.tasks):
            if t["done"]:
                continue
            g = self.goal_by_id(t["goal_id"])
            if not g or g["status"] not in ("Активна", "Создана"):
                continue
            dl = datetime.fromisoformat(t["deadline"])
            if (dl - now) <= timedelta(days=REMINDER_DAYS):
                if self.reminded.get(t["id"]) != t["deadline"]:
                    self.reminded[t["id"]] = t["deadline"]
                    self.show_reminder(g, t)

    def show_reminder(self, goal, task, offset=0):
        dl = datetime.fromisoformat(task["deadline"])
        delta = dl - datetime.now()
        if delta.total_seconds() < 0:
            when = "срок уже истёк!"
        else:
            days, rem = delta.days, delta.seconds // 3600
            when = f"осталось {days} дн. {rem} ч." if days else f"осталось менее суток"
        win = tk.Toplevel(self.root)
        win.title("Напоминание о сроке")
        win.attributes("-topmost", True)
        x = self.root.winfo_x() + 40 + offset
        y = self.root.winfo_y() + 40 + offset
        win.geometry(f"+{x}+{y}")
        ttk.Label(win, text=f"Цель: {goal['name']}", font=("TkDefaultFont", 10, "bold")).pack(
            padx=14, pady=(12, 2), anchor="w")
        ttk.Label(win, text=f"Задача: {task['name']}", wraplength=340,
                  justify="left").pack(padx=14, anchor="w")
        ttk.Label(win, text=f"Срок: {fmt_dt(task['deadline'])} — {when}",
                  foreground="#b45309").pack(padx=14, pady=(6, 10))

        def open_task():
            win.destroy()
            self.goals_tree.selection_set(str(goal["id"]))
            self.task_dialog(goal, task)

        def reschedule():
            new = simpledialog.askstring("Перенос срока",
                                         f"Новый срок для «{task['name']}» ({DT_HINT}):",
                                         parent=win, initialvalue=fmt_dt(task["deadline"]))
            if not new:
                return
            d = parse_dt(new)
            if not d:
                messagebox.showwarning(APP_TITLE, "Неверный формат даты.", parent=win)
                return
            err = self.task_date_error(goal, task, d.isoformat())
            if err:
                messagebox.showwarning(APP_TITLE, err, parent=win)
                return
            task["deadline"] = d.isoformat()
            self.reminded.pop(task["id"], None)
            self.save()
            self.refresh_goals()
            win.destroy()

        def complete():
            err = self.complete_error(goal, task)
            if err:
                messagebox.showwarning(APP_TITLE, err, parent=win)
                return
            task["done"] = True
            self.reminded.pop(task["id"], None)
            self.save()
            self.refresh_goals()
            self.check_goal_completed(goal)
            win.destroy()

        row = ttk.Frame(win)
        row.pack(padx=10, pady=(0, 12))
        ttk.Button(row, text="Открыть задачу", command=open_task).pack(side=tk.LEFT, padx=3)
        ttk.Button(row, text="Перенести срок", command=reschedule).pack(side=tk.LEFT, padx=3)
        ttk.Button(row, text="Выполнить", command=complete).pack(side=tk.LEFT, padx=3)
        ttk.Button(row, text="Закрыть", command=win.destroy).pack(side=tk.LEFT, padx=3)

    # -------------------------------------------------------------- отчёт ---
    def open_report(self):
        win = tk.Toplevel(self.root)
        win.title("Отчёт «Динамика достижения целей»")
        win.geometry("760x520")
        top = ttk.Frame(win, padding=6)
        top.pack(fill=tk.X)
        ttk.Label(top, text="Отбор по цели:").pack(side=tk.LEFT)
        active = [g for g in self.sorted_goals() if g["status"] == "Активна"]
        cb = ttk.Combobox(top, state="readonly", width=42,
                          values=["Все активные цели"] + [g["name"] for g in active])
        cb.current(0)
        cb.pack(side=tk.LEFT, padx=6)

        tree = ttk.Treeview(win, columns=("info",), show="tree headings", height=16)
        tree.heading("#0", text="Динамика достижения целей")
        tree.column("#0", width=720)
        tree.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
        tree.tag_configure("goal", background="#e8f0fe",
                           font=("TkDefaultFont", 10, "bold"))
        tree.tag_configure("done", foreground="#8a8a8a",
                           font=("TkDefaultFont", 10, "overstrike"))
        tree.tag_configure("current", font=("TkDefaultFont", 10, "bold"))
        tree.tag_configure("future", font=("TkDefaultFont", 10))
        tree.tag_configure("progress", foreground="#0a6b2d",
                           font=("TkDefaultFont", 10, "italic"))

        def fill():
            tree.delete(*tree.get_children())
            chosen = cb.get()
            for g in active:
                if chosen != "Все активные цели" and g["name"] != chosen:
                    continue
                tasks = self.goal_tasks(g["id"])
                done = sum(1 for t in tasks if t["done"])
                p = round_progress(done, len(tasks))
                current = next((t for t in tasks if not t["done"]), None)
                gi = tree.insert("", tk.END, text=f"Цель: {g['name']}   |   срок: "
                                 f"{fmt_dt(g['deadline'])}   |   статус: {g['status']}",
                                 values=("",), tags=("goal",), open=True)
                for t in tasks:
                    tag = "done" if t["done"] else ("current" if t is current else "future")
                    mark = "✔ " if t["done"] else ""
                    tree.insert(gi, tk.END, text=f"{mark}{t['name']}   —   срок: "
                                f"{fmt_dt(t['deadline'])}", values=("",), tags=(tag,))
                tree.insert(gi, tk.END, text=f"Прогресс: {p}%", values=("",),
                            tags=("progress",))

        def export():
            path = os.path.join(app_dir(), "report.txt")
            lines = ["ОТЧЁТ «Динамика достижения целей»", "=" * 60]
            for g in active:
                if cb.get() != "Все активные цели" and g["name"] != cb.get():
                    continue
                tasks = self.goal_tasks(g["id"])
                done = sum(1 for t in tasks if t["done"])
                lines.append(f"\nЦель: {g['name']} | срок: {fmt_dt(g['deadline'])} | "
                             f"прогресс: {round_progress(done, len(tasks))}%")
                current = next((t for t in tasks if not t["done"]), None)
                for t in tasks:
                    if t["done"]:
                        lines.append(f"    [выполнено] {t['name']} — {fmt_dt(t['deadline'])}")
                    elif t is current:
                        lines.append(f"    [ТЕКУЩИЙ]  {t['name']} — {fmt_dt(t['deadline'])}")
                    else:
                        lines.append(f"    [будущий]  {t['name']} — {fmt_dt(t['deadline'])}")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            messagebox.showinfo(APP_TITLE, f"Отчёт сохранён:\n{path}")

        cb.bind("<<ComboboxSelected>>", lambda e: fill())
        fill()
        ttk.Button(win, text="Сохранить отчёт в файл", command=export).pack(pady=6)

    # ---------------------------------------------------- тестовые данные ---
    def seed_demo(self):
        if self.goals and not messagebox.askyesno(APP_TITLE,
                "Заменить текущие данные демонстрационным набором?"):
            return

        def dt(days, hour=12):
            return (datetime.now() + timedelta(days=days)).replace(
                hour=hour, minute=0, second=0, microsecond=0).isoformat()

        self.goals, self.tasks = [], []
        self.next_id = 1

        def goal(name, desc, dl, status):
            g = {"id": self.new_id(), "name": name, "desc": desc,
                 "deadline": dl, "status": status}
            self.goals.append(g)
            return g

        def task(g, name, desc, dl, done=False):
            self.tasks.append({"id": self.new_id(), "goal_id": g["id"], "name": name,
                               "desc": desc, "deadline": dl, "done": done})

        # 1) Завершена: 6 задач, все выполнены, прогресс 100%
        g1 = goal("Прочитать шесть книг за 6 месяцев",
                  "Расширить кругозор: по одной книге в месяц из списка классики "
                  "и нон-фикшн. Фиксировать короткие заметки после каждой книги.",
                  dt(-5), "Завершена")
        for i, (nm, dd) in enumerate([
                ("Составить список из шести книг", -175),
                ("Прочитать первую книгу из списка", -150),
                ("Прочитать вторую книгу из списка", -120),
                ("Прочитать третью книгу из списка", -90),
                ("Прочитать четвёртую книгу из списка", -60),
                ("Прочитать пятую и шестую книги из списка", -10)]):
            task(g1, nm, f"Этап {i + 1} читательского плана.", dt(dd), done=True)

        # 2) Активна, 6 задач, выполнена 1 → прогресс 17% (до 20%)
        g2 = goal("Выучить английский язык до уровня B1",
                  "Довести английский до уровня B1 за полгода: слова, грамматика, "
                  "разговорная практика и чтение адаптированной литературы.",
                  dt(120), "Активна")
        for i, (nm, dd, dn) in enumerate([
                ("Пройти входной тест и определить текущий уровень", -20, True),
                ("Выучить 300 базовых слов", 1, False),
                ("Повторить основные времена английского языка", 15, False),
                ("Смотреть по одному видео на английском в неделю", 45, False),
                ("Практиковать разговорную речь два раза в неделю", 80, False),
                ("Пройти итоговый тест уровня B1", 115, False)]):
            task(g2, nm, f"Этап {i + 1} языкового плана.", dt(dd), done=dn)

        # 3) Активна, 8 задач, выполнено 4 → прогресс 50% (середина пути)
        g3 = goal("Подготовиться к забегу на 10 километров",
                  "От нулевой подготовки до бега на 10 км без остановки за два "
                  "месяца: осмотр, экипировка, постепенный рост дистанции.",
                  dt(65), "Активна")
        for i, (nm, dd, dn) in enumerate([
                ("Пройти медицинский осмотр", -30, True),
                ("Подобрать удобную спортивную обувь", -25, True),
                ("Составить тренировочный план", -18, True),
                ("Пробежать 2 километра без остановки", -10, True),
                ("Увеличить дистанцию до 5 километров", 3, False),
                ("Добавить силовые тренировки два раза в неделю", 20, False),
                ("Провести пробный забег на 8 километров", 40, False),
                ("Пробежать дистанцию 10 километров", 60, False)]):
            task(g3, nm, f"Этап {i + 1} беговой подготовки.", dt(dd), done=dn)

        # 4) Активна, 5 задач, выполнено 4 → прогресс 80%
        g4 = goal("Создать мобильное приложение",
                  "Довести до релиза учебное мобильное приложение: от идеи и "
                  "прототипа до авторизации, навигации и тестирования.",
                  dt(30), "Активна")
        for i, (nm, dd, dn) in enumerate([
                ("Определить идею и целевую аудиторию приложения", -40, True),
                ("Составить список основных функций", -35, True),
                ("Создать прототип экранов", -28, True),
                ("Реализовать экран авторизации", -20, True),
                ("Провести тестирование и подготовить презентацию проекта", 2, False)]):
            task(g4, nm, f"Этап {i + 1} разработки приложения.", dt(dd), done=dn)

        # 5) Отменена
        g5 = goal("Подготовиться к экзамену по информатике за 30 дней",
                  "План подготовки отменён: экзамен перенесли на следующий семестр, "
                  "цель вернётся в работу позже.",
                  dt(20), "Отменена")
        for i, (nm, dd, dn) in enumerate([
                ("Повторить теорию", -15, True),
                ("Изучить основные алгоритмы", -12, True),
                ("Решить 20 практических заданий", -5, False),
                ("Пройти пробный тест и исправить ошибки", 5, False)]):
            task(g5, nm, f"Этап {i + 1} подготовки к экзамену.", dt(dd), done=dn)

        self.reminded.clear()
        self.save()
        self.refresh_goals()
        messagebox.showinfo(APP_TITLE,
                            "Загружен демонстрационный набор: 5 целей. "
                            "Через минуту появятся напоминания о близких сроках.")


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    GoalApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
