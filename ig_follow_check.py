import csv
import glob
import json
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


import re


def _handle_from_href(href: str) -> str:
    href = href.strip().rstrip("/")
    match = re.search(r"instagram\.com/(?:_u/)?([^/?#]+)$", href, re.IGNORECASE)
    return match.group(1).lower() if match else ""


def extract_usernames(node) -> set[str]:
    found: set[str] = set()

    def walk(obj):
        if isinstance(obj, dict):
            sld = obj.get("string_list_data")
            matched_in_sld = False
            if isinstance(sld, list) and sld:
                for entry in sld:
                    if not isinstance(entry, dict):
                        continue
                    val = entry.get("value")
                    href = entry.get("href")
                    if isinstance(val, str) and val.strip():
                        found.add(val.strip().lower())
                        matched_in_sld = True
                    elif isinstance(href, str) and href.strip():
                        handle = _handle_from_href(href)
                        if handle:
                            found.add(handle)
                            matched_in_sld = True

            title = obj.get("title")
            if not matched_in_sld and isinstance(title, str) and title.strip():
                found.add(title.strip().lower())

            for k, v in obj.items():
                if k != "string_list_data":
                    walk(v)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(node)
    return found


def load_json(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


class FollowCheckerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Instagram Follower Comparison")
        self.geometry("720x540")

        self.folder_var = tk.StringVar(value=app_dir())
        self.search_var = tk.StringVar()
        self.mode_var = tk.StringVar(value="not_following_back")

        self.not_back: list[str] = []
        self.mutuals: list[str] = []
        self.fans: list[str] = []
        self.followers_count = 0
        self.following_count = 0

        self._build_ui()
        self.search_var.trace_add("write", lambda *_: self.refresh_list())
        self.run_scan()

    def _build_ui(self):
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="Export Folder:").pack(side="left")
        ttk.Entry(top, textvariable=self.folder_var).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(top, text="Browse...", command=self.pick_folder).pack(side="left", padx=(0, 6))
        ttk.Button(top, text="Compare", command=self.run_scan).pack(side="left")

        summary = ttk.Frame(self, padding=(10, 0, 10, 6))
        summary.pack(fill="x")
        self.summary_lbl = ttk.Label(summary, text="Ready.")
        self.summary_lbl.pack(side="left")

        filters = ttk.Frame(self, padding=(10, 0, 10, 6))
        filters.pack(fill="x")
        ttk.Radiobutton(
            filters, text="Don't follow back", variable=self.mode_var,
            value="not_following_back", command=self.refresh_list
        ).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(
            filters, text="Mutuals", variable=self.mode_var,
            value="mutuals", command=self.refresh_list
        ).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(
            filters, text="Fans (you don't follow)", variable=self.mode_var,
            value="fans", command=self.refresh_list
        ).pack(side="left", padx=(0, 12))

        ttk.Label(filters, text="Filter:").pack(side="left", padx=(12, 4))
        ttk.Entry(filters, textvariable=self.search_var, width=22).pack(side="left")

        list_frame = ttk.Frame(self, padding=(10, 0, 10, 6))
        list_frame.pack(fill="both", expand=True)

        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side="right", fill="y")

        self.listbox = tk.Listbox(list_frame, yscrollcommand=scrollbar.set, selectmode="extended", font=("Consolas", 10))
        self.listbox.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.listbox.yview)

        bottom = ttk.Frame(self, padding=(10, 0, 10, 10))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Copy Visible", command=self.copy_visible).pack(side="left", padx=(0, 8))
        ttk.Button(bottom, text="Export CSV", command=self.export_csv).pack(side="left")
        self.count_lbl = ttk.Label(bottom, text="")
        self.count_lbl.pack(side="right")

    def pick_folder(self):
        chosen = filedialog.askdirectory(initialdir=self.folder_var.get() or app_dir())
        if chosen:
            self.folder_var.set(chosen)
            self.run_scan()

    def run_scan(self):
        folder = self.folder_var.get().strip()
        following_path = os.path.join(folder, "following.json")
        follower_paths = sorted(glob.glob(os.path.join(folder, "followers_*.json")))

        if not os.path.isfile(following_path) or not follower_paths:
            self.summary_lbl.config(text="Select a folder containing following.json and followers_*.json.")
            self.listbox.delete(0, tk.END)
            self.count_lbl.config(text="")
            return

        try:
            following_data = load_json(following_path)
            following_root = (
                following_data.get("relationships_following", following_data)
                if isinstance(following_data, dict)
                else following_data
            )
            following_set = extract_usernames(following_root)

            followers_set: set[str] = set()
            for fp in follower_paths:
                followers_set |= extract_usernames(load_json(fp))
        except Exception as exc:
            messagebox.showerror("Parse Error", f"Failed to read JSON files:\n{exc}")
            return

        self.following_count = len(following_set)
        self.followers_count = len(followers_set)
        self.not_back = sorted(following_set - followers_set)
        self.mutuals = sorted(following_set & followers_set)
        self.fans = sorted(followers_set - following_set)

        self.summary_lbl.config(
            text=(
                f"Following: {self.following_count} | "
                f"Followers: {self.followers_count} | "
                f"Don't follow back: {len(self.not_back)}"
            )
        )
        self.refresh_list()

    def current_items(self) -> list[str]:
        mode = self.mode_var.get()
        if mode == "mutuals":
            base = self.mutuals
        elif mode == "fans":
            base = self.fans
        else:
            base = self.not_back

        q = self.search_var.get().strip().lower()
        if not q:
            return base
        return [u for u in base if q in u]

    def refresh_list(self):
        items = self.current_items()
        self.listbox.delete(0, tk.END)
        for u in items:
            self.listbox.insert(tk.END, u)
        self.count_lbl.config(text=f"Showing: {len(items)}")

    def copy_visible(self):
        items = self.current_items()
        if not items:
            return
        self.clipboard_clear()
        self.clipboard_append("\n".join(items))
        messagebox.showinfo("Copied", f"Copied {len(items)} usernames to clipboard.")

    def export_csv(self):
        items = self.current_items()
        if not items:
            return
        out_path = filedialog.asksaveasfilename(
            initialdir=self.folder_var.get() or app_dir(),
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile=f"ig_{self.mode_var.get()}.csv",
        )
        if not out_path:
            return
        with open(out_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["username", "category"])
            for u in items:
                writer.writerow([u, self.mode_var.get()])
        messagebox.showinfo("Exported", f"Saved {len(items)} rows to:\n{out_path}")


if __name__ == "__main__":
    FollowCheckerApp().mainloop()