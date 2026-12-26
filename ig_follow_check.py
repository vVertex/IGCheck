import csv
import glob
import json
import os
import re
import sys
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk


THEMES = {
    "dark": {
        "bg": "#121212",
        "surface": "#1e1e1e",
        "surface_alt": "#2a2a2a",
        "fg": "#e6e6e6",
        "muted": "#a0a0a0",
        "border": "#333333",
        "accent": "#3b82f6",
        "accent_hover": "#2563eb",
        "select_bg": "#2563eb",
        "select_fg": "#ffffff",
    },
    "light": {
        "bg": "#f3f4f6",
        "surface": "#ffffff",
        "surface_alt": "#e5e7eb",
        "fg": "#111827",
        "muted": "#4b5563",
        "border": "#d1d5db",
        "accent": "#2563eb",
        "accent_hover": "#1d4ed8",
        "select_bg": "#2563eb",
        "select_fg": "#ffffff",
    },
}


def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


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
    BATCH_SIZE = 10

    def __init__(self):
        super().__init__()
        self.title("Instagram Follower Comparison")
        self.geometry("780x560")

        self.theme_name = "dark"
        self.style = ttk.Style(self)
        self.style.theme_use("clam")

        self.folder_var = tk.StringVar(value=app_dir())
        self.search_var = tk.StringVar()
        self.mode_var = tk.StringVar(value="not_following_back")

        self.not_back: list[str] = []
        self.mutuals: list[str] = []
        self.fans: list[str] = []
        self.followers_count = 0
        self.following_count = 0
        self.batch_offset = 0

        self._build_ui()
        self.apply_theme()
        self.search_var.trace_add("write", lambda *_: self.reset_and_refresh())
        self.run_scan()

    def _build_ui(self):
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="Export Folder:").pack(side="left")
        ttk.Entry(top, textvariable=self.folder_var).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(top, text="Browse...", command=self.pick_folder).pack(side="left", padx=(0, 6))
        ttk.Button(top, text="Compare", command=self.run_scan).pack(side="left", padx=(0, 6))
        self.theme_btn = ttk.Button(top, text="Light Mode", command=self.toggle_theme)
        self.theme_btn.pack(side="left")

        summary = ttk.Frame(self, padding=(10, 0, 10, 6))
        summary.pack(fill="x")
        self.summary_lbl = ttk.Label(summary, text="Ready.")
        self.summary_lbl.pack(side="left")

        filters = ttk.Frame(self, padding=(10, 0, 10, 6))
        filters.pack(fill="x")
        ttk.Radiobutton(
            filters, text="Don't follow back", variable=self.mode_var,
            value="not_following_back", command=self.reset_and_refresh
        ).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(
            filters, text="Mutuals", variable=self.mode_var,
            value="mutuals", command=self.reset_and_refresh
        ).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(
            filters, text="Fans (you don't follow)", variable=self.mode_var,
            value="fans", command=self.reset_and_refresh
        ).pack(side="left", padx=(0, 12))

        ttk.Label(filters, text="Filter:").pack(side="left", padx=(12, 4))
        ttk.Entry(filters, textvariable=self.search_var, width=22).pack(side="left")

        list_frame = ttk.Frame(self, padding=(10, 0, 10, 6))
        list_frame.pack(fill="both", expand=True)

        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side="right", fill="y")

        self.listbox = tk.Listbox(
            list_frame,
            yscrollcommand=scrollbar.set,
            selectmode="extended",
            font=("Consolas", 10),
            borderwidth=1,
            relief="solid",
            highlightthickness=0,
        )
        self.listbox.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.listbox.yview)

        # Double-click or press Enter to open selected profile(s)
        self.listbox.bind("<Double-Button-1>", lambda _e: self.open_selected())
        self.listbox.bind("<Return>", lambda _e: self.open_selected())

        bottom = ttk.Frame(self, padding=(10, 0, 10, 10))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Open Selected", command=self.open_selected).pack(side="left", padx=(0, 6))
        self.batch_btn = ttk.Button(bottom, text=f"Open Next {self.BATCH_SIZE}", command=self.open_next_batch)
        self.batch_btn.pack(side="left", padx=(0, 6))
        ttk.Button(bottom, text="Reset Batch", command=self.reset_batch).pack(side="left", padx=(0, 12))
        ttk.Button(bottom, text="Copy Visible", command=self.copy_visible).pack(side="left", padx=(0, 6))
        ttk.Button(bottom, text="Export CSV", command=self.export_csv).pack(side="left")
        self.count_lbl = ttk.Label(bottom, text="")
        self.count_lbl.pack(side="right")

    def toggle_theme(self):
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.theme_btn.config(text="Light Mode" if self.theme_name == "dark" else "Dark Mode")
        self.apply_theme()

    def apply_theme(self):
        t = THEMES[self.theme_name]
        self.configure(bg=t["bg"])

        self.style.configure(".", background=t["bg"], foreground=t["fg"])
        self.style.configure("TFrame", background=t["bg"])
        self.style.configure("TLabel", background=t["bg"], foreground=t["fg"])
        self.style.configure(
            "TButton",
            background=t["surface_alt"],
            foreground=t["fg"],
            bordercolor=t["border"],
            padding=(8, 4),
        )
        self.style.map(
            "TButton",
            background=[("active", t["accent"]), ("pressed", t["accent_hover"])],
            foreground=[("active", "#ffffff"), ("pressed", "#ffffff")],
        )
        self.style.configure(
            "TEntry",
            fieldbackground=t["surface"],
            foreground=t["fg"],
            insertcolor=t["fg"],
            bordercolor=t["border"],
            lightcolor=t["border"],
            darkcolor=t["border"],
        )
        self.style.configure(
            "TRadiobutton",
            background=t["bg"],
            foreground=t["fg"],
            indicatorbackground=t["surface"],
            indicatorforeground=t["accent"],
        )
        self.style.map(
            "TRadiobutton",
            background=[("active", t["bg"])],
            foreground=[("active", t["fg"])],
            indicatorbackground=[("selected", t["accent"])],
        )
        self.style.configure(
            "Vertical.TScrollbar",
            background=t["surface_alt"],
            troughcolor=t["surface"],
            bordercolor=t["border"],
            arrowcolor=t["fg"],
        )
        self.style.map(
            "Vertical.TScrollbar",
            background=[("active", t["muted"])],
        )

        self.listbox.configure(
            bg=t["surface"],
            fg=t["fg"],
            selectbackground=t["select_bg"],
            selectforeground=t["select_fg"],
            highlightbackground=t["border"],
        )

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
        self.reset_and_refresh()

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

    def reset_and_refresh(self):
        self.batch_offset = 0
        self.refresh_list()

    def reset_batch(self):
        self.batch_offset = 0
        self._update_count_label(len(self.current_items()))

    def refresh_list(self):
        items = self.current_items()
        self.listbox.delete(0, tk.END)
        for u in items:
            self.listbox.insert(tk.END, u)
        self._update_count_label(len(items))

    def _update_count_label(self, total: int):
        if self.batch_offset > 0:
            self.count_lbl.config(text=f"Showing: {total}  (Batch pos: {self.batch_offset}/{total})")
        else:
            self.count_lbl.config(text=f"Showing: {total}")

    def _open_profiles(self, usernames: list[str]):
        for u in usernames:
            webbrowser.open_new_tab(f"https://www.instagram.com/{u}/")

    def open_selected(self):
        idxs = self.listbox.curselection()
        if not idxs:
            return
        usernames = [self.listbox.get(i) for i in idxs]
        if len(usernames) > 15:
            ok = messagebox.askyesno(
                "Open Many Tabs",
                f"Open {len(usernames)} Instagram tabs in your browser?"
            )
            if not ok:
                return
        self._open_profiles(usernames)

    def open_next_batch(self):
        items = self.current_items()
        if not items:
            return
        if self.batch_offset >= len(items):
            messagebox.showinfo("Done", "You've reached the end of the list. Click 'Reset Batch' to start over.")
            return

        start = self.batch_offset
        end = min(start + self.BATCH_SIZE, len(items))
        batch = items[start:end]

        self.listbox.selection_clear(0, tk.END)
        for i in range(start, end):
            self.listbox.selection_set(i)
        self.listbox.see(start)

        self._open_profiles(batch)
        self.batch_offset = end
        self._update_count_label(len(items))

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