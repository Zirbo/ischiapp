#!/usr/bin/env python3
"""
IschiApp - Exercise snacks tracker.

Tracks daily exercise totals, successful-day streaks,
and goal completion over the last 30 active days.

Usage:
    ischiapp.py [-m /path/to/json.json] [-f /path/to/fields.json]
"""

import argparse
import json
import os
import socket
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

DEFAULT_MEMORY_FILE = os.path.expanduser("~/.local/share/ischiapp/entries.json")
DEFAULT_FIELDS_FILE = os.path.expanduser("~/.local/share/ischiapp/fields.json")

# overwrite with -m, see argparse
DATA_FILE = DEFAULT_MEMORY_FILE
# overwrite with -f, see argparse
FIELDS_FILE = DEFAULT_FIELDS_FILE


# --- defaults, will be overridden with the content of DEFAULT_FIELDS_FILE ---
FIELDS = [
    ("Squats", "reps", 50),
    ("Front Plank", "minutes", 2),
    ("Back plank", "minutes", 2),
    ("Toe touch stretching", "minutes", 2),
    ("Side split stretching", "minutes", 2),
    ("Pullups", "reps", 0),
    ("Pushups", "reps", 0),
    ("Situps", "reps", 0),
]
# -------------------------------------------------------------

LOCK_PORT = 47835  # any rarely-used port; second instance exits quietly


def acquire_single_instance_lock():
    """Prevent multiple instances from running simultaneously."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    try:
        sock.bind(("127.0.0.1", LOCK_PORT))
        sock.listen(1)
        return sock
    except OSError:
        sock.close()
        return None


def parse_args():
    global DATA_FILE, FIELDS_FILE, FIELDS

    parser = argparse.ArgumentParser(description="IschiApp: track daily activity")

    parser.add_argument(
        "-m", "--memoryfile",
        metavar="PATH",
        default=DEFAULT_MEMORY_FILE,
        help=f"path to the entries JSON file (default: {DEFAULT_MEMORY_FILE})",
    )

    parser.add_argument(
        "-f", "--fieldsfile",
        metavar="PATH",
        default=DEFAULT_FIELDS_FILE,
        help=f"path to the fields JSON file (default: {DEFAULT_FIELDS_FILE})",
    )

    args = parser.parse_args()

    DATA_FILE = os.path.expanduser(args.memoryfile)
    FIELDS_FILE = os.path.expanduser(args.fieldsfile)

    try:
        with open(FIELDS_FILE, "r") as fields_file:
            FIELDS = json.load(fields_file)
    except (FileNotFoundError, json.JSONDecodeError):
        pass # will use defaults


def normalize_date(raw):
    """Accept 'YYYY-MM-DD' or ISO datetime strings; return 'YYYY-MM-DD' or None."""
    if not isinstance(raw, str):
        return None
    part = raw.strip().split("T")[0].split(" ")[0]
    try:
        return datetime.strptime(part, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        return None


def load_entries():
    try:
        with open(DATA_FILE) as f:
            entries = json.load(f)
        if isinstance(entries, list):
            return [e for e in entries if isinstance(e, dict)]
    except (FileNotFoundError, json.JSONDecodeError):
        pass # will create new
    return []


def compute_today_totals(entries):
    """Return the values stored for today, or zeros if no entry yet."""
    today = datetime.now().strftime("%Y-%m-%d")
    entry = next((e for e in entries if normalize_date(e.get("date")) == today), None)
    values = entry.get("values", {}) if entry else {}
    return {name: ( values.get(name, 0.0), goal ) for name, _, goal in FIELDS}


def fmt(value):
    """Show whole numbers without trailing .0."""
    value = float(value)
    return str(int(value)) if value.is_integer() else f"{value:g}"


def save_entry(values):
    entries = load_entries()
    today = datetime.now().strftime("%Y-%m-%d")

    # Normalize every entry's date first, so old/malformed entries can't
    # accidentally collide with (or masquerade as) today's entry
    cleaned = []
    for entry in entries:
        date = normalize_date(entry.get("date"))
        if date is None:
            continue  # drop unparseable junk rather than misfile it
        entry["date"] = date
        entry.pop("time", None)  # migrate legacy entries
        if not isinstance(entry.get("values"), dict):
            entry["values"] = {}
        cleaned.append(entry)
    entries = cleaned

    # Find today's existing entry, if any
    entry = next((e for e in entries if e["date"] == today), None)
    if entry is None:
        entry = {"date": today, "values": {}}
        entries.append(entry)

    # Add new inputs on top of today's running totals
    daily = entry.setdefault("values", {})
    for name, value in values.items():
        old = daily.get(name)
        base = old if isinstance(old, (int, float)) else 0.0
        daily[name] = base + value

    # Keep the file ordered by date for easy history browsing
    entries.sort(key=lambda e: e["date"])

    os.makedirs(os.path.dirname(os.path.abspath(DATA_FILE)), exist_ok=True)
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(entries, f, indent=2)
        f.write("\n")
    os.replace(tmp, DATA_FILE)  # atomic write, never corrupts history
    return entry


# ============================================================
# STATISTICS
# ============================================================

def is_active_day(entry):
    """
    An active day is a day on which at least one exercise
    has a recorded value greater than zero.
    """

    values = entry.get("values", {})

    return any(isinstance(values.get(name), (int, float)) and values.get(name, 0) > 0 for name, _, _ in FIELDS)


def calculate_daily_percentage(entry):
    """
    Calculate overall goal completion for a day.

    Exercises with goal 0 are ignored.
    Each exercise contributes at most 100%.
    """

    goals = [ (name, goal) for name, _, goal in FIELDS if goal > 0 ]
    if not goals:
        return 0.0

    percentages = []
    values = entry.get("values", {})

    for name, goal in goals:
        value = values.get(name, 0)

        if not isinstance(value, (int, float)):
            value = 0

        percentage = min(100.0, max(0.0, value / goal * 100))

        percentages.append(percentage)

    return sum(percentages) / len(percentages)


def calculate_statistics(entries):
    """
    Return:
        streak_active: streak of consecutive active days
        complete_days: days in the active streak where you met your goal
        streak_complete: streak of consecutive days where you met your goal
        active_days: most recent 30 active days

    Missing calendar days are ignored.
    """

    daily_entries = {}

    for entry in entries:
        date = normalize_date(entry.get("date"))

        if date is None:
            continue

        if not isinstance(entry.get("values"), dict):
            continue

        if not is_active_day(entry):
            continue

        daily_entries[date] = entry

    active_entries = sorted(
        daily_entries.values(),
        key=lambda e: e["date"],
    )

    active_days = [
        {
            "date": entry["date"],
            "percentage": calculate_daily_percentage(entry),
        }
        for entry in active_entries
    ]

    # Calculate streaks backwards from the latest active day.
    streak_active = len(active_days)
    complete_days = 0
    streak_complete = 0

    #for day in reversed(active_days):
    for day in active_days:
        if day["percentage"] >= 100:
            complete_days += 1
            streak_complete += 1
        elif day["percentage"] < 100 and day["percentage"] >= 0:
            streak_complete = 0
        else:
            break

    # Keep the most recent 30 active days.
    return streak_active, complete_days, streak_complete, active_days[-30:]


# ============================================================
# MAIN APPLICATION
# ============================================================

class ExerciseSnacksApp:
    def __init__(self, root):
        self.root = root
        root.title("IschiApp")
        root.resizable(False, False)

        pad = {"padx": 10, "pady": 4}
        frm = ttk.Frame(root, padding=10)
        frm.grid(sticky="nsew")

        ttk.Label(frm, text=f"ISCHI-APP - Exercise snacks!").grid(row=0, column=0, columnspan=3, **pad)

        ttk.Label(
            frm, text=f"Saving to: {DATA_FILE}\nFields from: {FIELDS_FILE}", foreground="gray"
        ).grid(row=1, column=0, columnspan=3, pady=(0, 8))

        self.entries = {}
        for i, (name, unit, totals) in enumerate(FIELDS, start=1):
            ttk.Label(frm, text=name).grid(row=i+1, column=0, sticky="w", **pad)
            var = tk.StringVar()
            ttk.Entry(frm, textvariable=var, width=12).grid(row=i+1, column=1, **pad)
            ttk.Label(frm, text=unit, foreground="gray").grid(row=i+1, column=2, sticky="w")
            self.entries[name] = var

        next_row = len(FIELDS) + 2

        # Save button
        self.save_btn = ttk.Button(frm, text="Save", command=self.on_save)
        self.save_btn.grid(row=next_row, column=0, columnspan=3, pady=(12, 6), sticky="ew")

        # Today's totals
        self.totals_label = ttk.Label(frm, text="", justify="left")
        self.totals_label.grid(row=next_row + 1, column=0, columnspan=3, pady=(6, 0))

        # Statistics checkbox
        self.show_statistics = tk.BooleanVar(value=False)
        self.statistics_check = ttk.Checkbutton(
            frm,
            text="Show streak and statistics",
            variable=self.show_statistics,
            command=self.toggle_statistics,
        )

        self.statistics_check.grid(row=next_row + 2, column=0, columnspan=3, pady=(12, 4))

        # Statistics frame (hidden by default)
        self.statistics_frame = ttk.LabelFrame(frm, text="Your statistics", padding=10)

        # Streak display
        self.streak_label = ttk.Label(self.statistics_frame, text="", font=("TkDefaultFont", 12, "bold"))
        self.streak_label.pack(pady=(0, 10))

        # Graph dimensions
        self.graph_width = 340
        self.graph_height = 170

        self.graph = tk.Canvas(
            self.statistics_frame,
            width=self.graph_width,
            height=self.graph_height,
            background="white",
            highlightthickness=1,
            highlightbackground="lightgray",
        )

        self.graph.pack(fill="x")

        self.graph_info = ttk.Label(
            self.statistics_frame,
            text="Last 30 active days",
            foreground="gray",
        )

        self.graph_info.pack(pady=(5, 0))

        self.refresh_totals()

    # ========================================================
    # STATISTICS DISPLAY
    # ========================================================

    def toggle_statistics(self):

        if self.show_statistics.get():

            self.statistics_frame.grid(
                row=len(FIELDS) + 5,
                column=0,
                columnspan=3,
                pady=(10, 5),
                sticky="ew",
            )

            self.refresh_statistics()

        else:
            self.statistics_frame.grid_remove()

    def refresh_statistics(self):

        entries = load_entries()

        streak_active, complete_days, streak_complete, active_days = calculate_statistics(entries)

        cacca = f"🔥 Current streak: {streak_active} active days"
        if complete_days > 0:
            cacca += f",\nof which {complete_days} where the full goals were met."
        if streak_complete > 0:
            cacca += f"\n{streak_complete} days in a row of meeting your goals!"
        self.streak_label.config(text=cacca)

        self.draw_graph(active_days)

    def draw_graph(self, active_days):

        canvas = self.graph
        canvas.delete("all")

        width = self.graph_width
        height = self.graph_height

        left = 35
        right = 10
        top = 15
        bottom = 30

        graph_height = height - top - bottom
        graph_width = width - left - right

        # Horizontal grid lines and percentage labels
        for percentage in (0, 25, 50, 75, 100):
            y = top + graph_height * (1 - percentage / 100)
            canvas.create_line(left, y, width - right, y, fill="#dddddd")
            canvas.create_text(left - 5, y, text=str(percentage), anchor="e", fill="gray", font=("TkDefaultFont", 8))

        if not active_days:
            canvas.create_text(width / 2, height / 2, text="No active days recorded yet", fill="gray")
            self.graph_info.config(text="Last 30 active days")
            return

        count = len(active_days)
        slot_width = graph_width / count
        bar_width = max(2, slot_width * 0.7)

        for i, day in enumerate(active_days):
            percentage = day["percentage"]
            x_center = left + (i + 0.5) * slot_width
            bar_height = graph_height * percentage / 100

            x1 = x_center - bar_width / 2
            x2 = x_center + bar_width / 2

            y1 = top + graph_height - bar_height
            y2 = top + graph_height

            # Color based on completion percentage
            if percentage >= 100:
                color = "#2e9d50"
            elif percentage >= 50:
                color = "#e6a23c"
            else:
                color = "#d9534f"

            canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="")

            # Display selected date labels
            if count <= 10 or i % 5 == 0 or i == count - 1:
                date_label = datetime.strptime(day["date"], "%Y-%m-%d").strftime("%d/%m")
                canvas.create_text(x_center, height - 15, text=date_label, fill="gray", font=("TkDefaultFont", 7))

        average = sum(d["percentage"] for d in active_days) / count
        self.graph_info.config(text=f"Last {count} active days | Average: {average:.1f}%")

    # ========================================================
    # DAILY TOTALS
    # ========================================================

    def refresh_totals(self):
        totals = compute_today_totals(load_entries())
        lines = "Today's totals:\n"
        unreached_goals = False
        for name, val in totals.items():
            total = val[0]
            goal = val[1]
            if goal != 0 and total >= goal:
                lines += f"  {name}: {fmt(total)}/{fmt(goal)} (GOAL REACHED!)\n"
            elif goal != 0:
                lines += f"  {name}: {fmt(total)}/{fmt(goal)}\n"
                unreached_goals = True
            elif total != 0:
                lines += f"  {name}: {fmt(total)}\n"
        if not unreached_goals:
            lines += f"TODAY'S GOALS REACHED! AMAZING!\n"
        self.totals_label.config(text=lines)

    def parse_field(self, name, raw):
        raw = raw.strip().replace(",", ".")
        if not raw:
            return None, None  # empty field is skipped
        try:
            value = float(raw)
        except ValueError:
            return None, f"'{raw}' is not a number ({name})"
        return value, None

    def on_save(self):
        values, errors = {}, []
        for name, _, _ in FIELDS:
            value, err = self.parse_field(name, self.entries[name].get())
            if err:
                errors.append(err)
            elif value is not None:
                values[name] = value

        if errors:
            messagebox.showerror("Invalid input", "\n".join(errors))
            return
        if not values:
            messagebox.showwarning("Nothing to save", "Enter at least one value.")
            return

        entry = save_entry(values)
        for var in self.entries.values():
            var.set("")
        self.refresh_totals()
        messagebox.showinfo(
            "Saved",
            f"Today's totals are now:\n\n"
            + "\n".join(f"{k}: {fmt(v)}" for k, v in entry["values"].items()),
        )


# ============================================================
# PROGRAM STARTUP
# ============================================================

def main():
    parse_args()
    lock = acquire_single_instance_lock()
    if lock is None:
        return  # window already open, don't stack duplicates
    root = tk.Tk()

    ExerciseSnacksApp(root)

    root.mainloop()
    lock.close()  # keep reference alive until exit


if __name__ == "__main__":
    main()