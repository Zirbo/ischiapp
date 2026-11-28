#!/usr/bin/env python3
"""
Prompts for exercises via tkinter, and saves results to json.
Daily totals are stored, and you can check what you did the past days by checking the json.

Usage:
    ischiapp.py [-c /path/to/json.json]
"""

import argparse
import json
import os
import socket
import sys
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

DEFAULT_MEMORY_FILE = os.path.expanduser("~/.local/share/ischiapp/entries.json")
DEFAULT_FIELDS_FILE = os.path.expanduser("~/.local/share/ischiapp/fields.json")

# can be overriden with -c
DATA_FILE = DEFAULT_MEMORY_FILE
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
    """Return a bound socket to hold for the process lifetime, or None if
    another instance is already running."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", LOCK_PORT))
        sock.listen(1)
        return sock
    except OSError:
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
        help=f"path to the entries JSON file (default: {DEFAULT_FIELDS_FILE})",
    )
    args = parser.parse_args()
    DATA_FILE = os.path.expanduser(args.memoryfile)
    FIELDS_FILE = os.path.expanduser(args.fieldsfile)
    try:
        with open(os.path.expanduser(args.fieldsfile), 'r') as fields_file:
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
    """Show whole numbers without a trailing .0"""
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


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

        self.save_btn = ttk.Button(frm, text="Save", command=self.on_save)
        self.save_btn.grid(row=len(FIELDS) + 2, column=0, columnspan=3, pady=(12, 6), sticky="ew")

        self.totals_label = ttk.Label(frm, text="", justify="left")
        self.totals_label.grid(row=len(FIELDS) + 3, column=0, columnspan=3, pady=(6, 0))

        self.refresh_totals()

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