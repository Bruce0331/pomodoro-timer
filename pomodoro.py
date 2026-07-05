"""
🍅 Pomodoro Timer - 桌面番茄钟
A modern, feature-rich Pomodoro timer built with customtkinter.
"""

import json
import os
import time
import threading
from datetime import datetime, date
from pathlib import Path
from collections import defaultdict

import customtkinter as ctk
from PIL import Image
import winsound

# ── Constants ───────────────────────────────────────────────────────────────

APP_NAME = "🍅 番茄钟"
DATA_DIR = Path.home() / ".pomodoro"
DATA_FILE = DATA_DIR / "data.json"
ICON_SIZE = (20, 20)

# Default settings
DEFAULT_CONFIG = {
    "work_min": 25,
    "break_min": 5,
    "long_break_min": 15,
    "long_break_interval": 4,  # pomodoros before long break
    "auto_start_break": False,
    "auto_start_work": False,
    "sound_enabled": True,
    "theme": "Dark",
    "always_on_top": False,
}

COLORS = {
    "work": "#E74C3C",
    "break": "#2ECC71",
    "long_break": "#3498DB",
    "idle": "#7F8C8D",
}

# ── Data Persistence ────────────────────────────────────────────────────────


class DataManager:
    """Manages persistent data (settings, tasks, stats)."""

    def __init__(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.data = self._load()

    def _load(self):
        if DATA_FILE.exists():
            try:
                return json.loads(DATA_FILE.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        return {"config": {}, "tasks": [], "stats": {}, "sessions": []}

    def _save(self):
        DATA_FILE.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    # Config
    def get_config(self):
        cfg = dict(DEFAULT_CONFIG)
        cfg.update(self.data.get("config", {}))
        return cfg

    def set_config(self, key, value):
        self.data.setdefault("config", {})[key] = value
        self._save()

    def set_config_many(self, updates: dict):
        self.data.setdefault("config", {}).update(updates)
        self._save()

    # Tasks
    def get_tasks(self):
        return self.data.get("tasks", [])

    def add_task(self, text: str):
        tasks = self.data.setdefault("tasks", [])
        tasks.append({"id": int(time.time() * 1000), "text": text, "done": False})
        self._save()

    def toggle_task(self, task_id: int):
        for t in self.data.get("tasks", []):
            if t["id"] == task_id:
                t["done"] = not t["done"]
                break
        self._save()

    def delete_task(self, task_id: int):
        self.data["tasks"] = [t for t in self.data.get("tasks", []) if t["id"] != task_id]
        self._save()

    # Stats
    def record_session(self, session_type: str, duration_min: int):
        today = date.today().isoformat()
        stats = self.data.setdefault("stats", {})
        day = stats.setdefault(today, {"count": 0, "focus_min": 0, "sessions": []})
        day["count"] += 1
        if session_type == "work":
            day["focus_min"] += duration_min
        day["sessions"].append({
            "type": session_type,
            "duration": duration_min,
            "time": datetime.now().strftime("%H:%M"),
        })

        sessions = self.data.setdefault("sessions", [])
        sessions.append({
            "date": today,
            "type": session_type,
            "duration": duration_min,
            "time": datetime.now().strftime("%H:%M"),
        })
        # Keep last 500 sessions
        self.data["sessions"] = sessions[-500:]
        self._save()

    def get_today_stats(self):
        today = date.today().isoformat()
        stats = self.data.get("stats", {})
        day = stats.get(today, {"count": 0, "focus_min": 0})
        return day

    def get_week_stats(self):
        stats = self.data.get("stats", {})
        today = date.today()
        week_start = today.isoformat()
        # Go back 7 days
        from datetime import timedelta
        week_dates = [(today - timedelta(days=i)).isoformat() for i in range(7)]
        total_count = sum(stats.get(d, {}).get("count", 0) for d in week_dates)
        total_focus = sum(stats.get(d, {}).get("focus_min", 0) for d in week_dates)
        return {"count": total_count, "focus_min": total_focus}

    def get_all_time_stats(self):
        stats = self.data.get("stats", {})
        total_count = sum(d.get("count", 0) for d in stats.values())
        total_focus = sum(d.get("focus_min", 0) for d in stats.values())
        days_active = len(stats)
        return {"count": total_count, "focus_min": total_focus, "days_active": days_active}


# ── Circular Progress Widget ────────────────────────────────────────────────


class CircularProgress(ctk.CTkCanvas):
    """A circular progress indicator drawn on a canvas."""

    def __init__(self, master, size=220, **kwargs):
        self._bg_color = "#1a1a2e"
        super().__init__(
            master,
            width=size,
            height=size,
            highlightthickness=0,
            bg=self._bg_color,
            **kwargs,
        )
        self.size = size
        self.progress = 0.0
        self.phase_color = COLORS["idle"]
        self.draw_bg()

    def set_colors(self, bg_color):
        if isinstance(bg_color, (tuple, list)):
            bg_color = bg_color[1] if len(bg_color) > 1 else bg_color[0]
        self._bg_color = bg_color
        self.configure(bg=bg_color)

    def draw_bg(self):
        self.delete("all")
        w, h = self.size, self.size
        cx, cy = w // 2, h // 2
        r = (w // 2) - 12
        # Background ring
        self.create_oval(
            cx - r, cy - r, cx + r, cy + r,
            outline="#333333",
            width=6,
        )
        self.bg_ring = r

    def set_progress(self, pct: float, color: str = None):
        """pct: 0.0 ~ 1.0"""
        self.progress = max(0.0, min(1.0, pct))
        if color:
            self.phase_color = color
        self._redraw()

    def _redraw(self):
        self.delete("progress")
        w, h = self.size, self.size
        cx, cy = w // 2, h // 2
        r = (w // 2) - 12

        if self.progress <= 0:
            return

        angle = int(360 * self.progress)
        # Draw arc
        self.create_arc(
            cx - r, cy - r, cx + r, cy + r,
            start=90,
            extent=-angle,
            outline=self.phase_color,
            width=6,
            style="arc",
            tag="progress",
        )


# ── Timer Logic ─────────────────────────────────────────────────────────────


class PomodoroTimer:
    """Core timer logic, runs in a background thread."""

    STATE_IDLE = "idle"
    STATE_RUNNING = "running"
    STATE_PAUSED = "paused"
    STATE_FINISHED = "finished"

    PHASE_WORK = "work"
    PHASE_BREAK = "break"
    PHASE_LONG_BREAK = "long_break"

    def __init__(self, data_manager: DataManager):
        self.data = data_manager
        self.config = data_manager.get_config()

        self.phase = self.PHASE_WORK
        self.state = self.STATE_IDLE
        self.remaining_seconds = 0
        self.total_seconds = 0
        self.pomodoro_count = 0  # Completed work sessions in current cycle
        self._timer_thread = None
        self._stop_event = threading.Event()

        # Callbacks
        self.on_tick = None          # called every second with (remaining, total, phase, state)
        self.on_phase_change = None  # called when phase switches
        self.on_finish = None        # called when a session completes

    def reload_config(self):
        self.config = self.data.get_config()

    def _get_duration(self):
        if self.phase == self.PHASE_WORK:
            return self.config["work_min"] * 60
        elif self.phase == self.PHASE_LONG_BREAK:
            return self.config["long_break_min"] * 60
        else:
            return self.config["break_min"] * 60

    def start(self):
        if self.state == self.STATE_IDLE or self.state == self.STATE_FINISHED:
            self.remaining_seconds = self._get_duration()
            self.total_seconds = self.remaining_seconds
        elif self.state == self.STATE_PAUSED:
            pass  # Resume from where paused
        else:
            return

        self.state = self.STATE_RUNNING
        self._stop_event.clear()
        self._timer_thread = threading.Thread(target=self._run, daemon=True)
        self._timer_thread.start()

    def pause(self):
        if self.state == self.STATE_RUNNING:
            self.state = self.STATE_PAUSED
            self._stop_event.set()

    def reset(self):
        self.state = self.STATE_IDLE
        self._stop_event.set()
        self.remaining_seconds = 0
        self.total_seconds = 0
        if self.on_tick:
            self.on_tick(0, 0, self.phase, self.state)

    def skip(self):
        """Skip to next phase."""
        self._stop_event.set()
        self._advance_phase(skipped=True)

    def _run(self):
        while self.remaining_seconds > 0 and not self._stop_event.is_set():
            time.sleep(1)
            if self._stop_event.is_set():
                return
            self.remaining_seconds -= 1
            if self.on_tick:
                self.on_tick(self.remaining_seconds, self.total_seconds, self.phase, self.state)

        # Timer reached zero
        if not self._stop_event.is_set():
            self.state = self.STATE_FINISHED
            if self.on_tick:
                self.on_tick(0, self.total_seconds, self.phase, self.state)
            if self.on_finish:
                self.on_finish(self.phase)

            # Record session
            duration_min = self.total_seconds // 60
            self.data.record_session(self.phase, duration_min)

            # Update count
            if self.phase == self.PHASE_WORK:
                self.pomodoro_count += 1

            self._advance_phase()

    def _advance_phase(self, skipped=False):
        config = self.config
        long_interval = config["long_break_interval"]

        if self.phase == self.PHASE_WORK:
            # After work → break or long break
            if self.pomodoro_count > 0 and self.pomodoro_count % long_break_interval == 0:
                self.phase = self.PHASE_LONG_BREAK
            else:
                self.phase = self.PHASE_BREAK

            # Auto-start break
            if config["auto_start_break"] and not skipped:
                self.state = self.STATE_IDLE
                self.total_seconds = self._get_duration()
                self.remaining_seconds = self.total_seconds
                self.start()
            else:
                self.state = self.STATE_IDLE

        else:
            # After break → work
            self.phase = self.PHASE_WORK
            if config["auto_start_work"] and not skipped:
                self.state = self.STATE_IDLE
                self.total_seconds = self._get_duration()
                self.remaining_seconds = self.total_seconds
                self.start()
            else:
                self.state = self.STATE_IDLE

        if self.on_phase_change:
            self.on_phase_change(self.phase)

    def get_phase_label(self):
        labels = {
            self.PHASE_WORK: "专注时间",
            self.PHASE_BREAK: "短休息",
            self.PHASE_LONG_BREAK: "长休息",
        }
        return labels.get(self.phase, "准备就绪")

    def get_phase_color(self):
        colors = {
            self.PHASE_WORK: COLORS["work"],
            self.PHASE_BREAK: COLORS["break"],
            self.PHASE_LONG_BREAK: COLORS["long_break"],
        }
        return colors.get(self.phase, COLORS["idle"])


# ── Task Widget ─────────────────────────────────────────────────────────────


class TaskItem(ctk.CTkFrame):
    """A single task row with checkbox and delete button."""

    def __init__(self, master, task_data: dict, on_toggle, on_delete, **kwargs):
        super().__init__(master, **kwargs)
        self.task_id = task_data["id"]
        self.configure(fg_color="transparent")

        self.checkbox = ctk.CTkCheckBox(
            self,
            text=task_data["text"],
            command=lambda: on_toggle(self.task_id),
            checkbox_width=22,
            checkbox_height=22,
            corner_radius=4,
        )
        self.checkbox.pack(side="left", fill="x", expand=True, padx=(4, 4), pady=2)

        if task_data.get("done"):
            self.checkbox.select()
            self.checkbox.configure(
                text_color="#666666",
                font=ctk.CTkFont(slant="italic"),
            )

        self.del_btn = ctk.CTkButton(
            self,
            text="✕",
            width=28,
            height=28,
            corner_radius=14,
            fg_color="transparent",
            hover_color="#E74C3C33",
            text_color="#888888",
            font=ctk.CTkFont(size=14),
            command=lambda: on_delete(self.task_id),
        )
        self.del_btn.pack(side="right", padx=(0, 4))


# ── Main Application ────────────────────────────────────────────────────────


class PomodoroApp(ctk.CTk):
    """Main application window."""

    def __init__(self):
        super().__init__()

        self.data = DataManager()
        self.timer = PomodoroTimer(self.data)
        cfg = self.data.get_config()

        # Window setup
        self.title(APP_NAME)
        self.geometry("420x680")
        self.minsize(380, 600)
        self.configure(fg_color=("#F5F5F5", "#1a1a2e"))

        # Set icon if available
        try:
            icon_path = DATA_DIR / "icon.png"
            if icon_path.exists():
                icon_img = Image.open(icon_path)
                self.iconphoto(True, ctk.CTkImage(icon_img, size=(32, 32)))
        except Exception:
            pass

        # Apply theme
        ctk.set_appearance_mode(cfg.get("theme", "Dark"))
        self.attributes("-topmost", cfg.get("always_on_top", False))

        # ── Build UI ──
        self._build_header()
        self._build_timer()
        self._build_pomodoro_tracker()
        self._build_controls()
        self._build_tasks()
        self._build_stats()
        self._build_footer()

        # Register callbacks
        self.timer.on_tick = self._on_tick
        self.timer.on_phase_change = self._on_phase_change
        self.timer.on_finish = self._on_finish

        # Update stats display
        self._refresh_stats()

        # Handle window close
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── UI Builders ──────────────────────────────────────────────────────────

    def _build_header(self):
        """Top bar with title and settings button."""
        self.header_frame = ctk.CTkFrame(self, fg_color="transparent", height=50)
        self.header_frame.pack(fill="x", padx=20, pady=(15, 5))

        ctk.CTkLabel(
            self.header_frame,
            text="🍅 番茄钟",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).pack(side="left")

        self.settings_btn = ctk.CTkButton(
            self.header_frame,
            text="⚙",
            width=36,
            height=36,
            corner_radius=18,
            fg_color="transparent",
            hover_color=("#DDDDDD", "#333333"),
            text_color=("#333333", "#CCCCCC"),
            font=ctk.CTkFont(size=18),
            command=self._open_settings,
        )
        self.settings_btn.pack(side="right")

    def _build_timer(self):
        """Timer display with circular progress."""
        self.timer_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.timer_frame.pack(pady=(10, 5))

        # Circular progress
        self.progress = CircularProgress(self.timer_frame, size=240)
        self.progress.pack(pady=(0, 10))
        # Make background follow theme
        self._update_progress_bg()

        # Phase label
        self.phase_label = ctk.CTkLabel(
            self.timer_frame,
            text=self.timer.get_phase_label(),
            font=ctk.CTkFont(size=16),
            text_color="#888888",
        )
        self.phase_label.pack()

        # Time display (overlaid on canvas - we'll use a label below)
        self.time_label = ctk.CTkLabel(
            self.timer_frame,
            text="25:00",
            font=ctk.CTkFont(size=64, weight="bold"),
            text_color=("#1a1a2e", "#FFFFFF"),
        )
        self.time_label.pack(pady=(5, 0))

        # State indicator
        self.state_label = ctk.CTkLabel(
            self.timer_frame,
            text="准备就绪",
            font=ctk.CTkFont(size=13),
            text_color="#666666",
        )
        self.state_label.pack(pady=(0, 5))

    def _update_progress_bg(self):
        bg = self.timer_frame.cget("fg_color")
        # CTkFrame with fg_color="transparent" returns ("transparent", "transparent")
        if isinstance(bg, (tuple, list)):
            bg = bg[1] if len(bg) > 1 else bg[0]
        if not bg or bg.lower() == "transparent":
            bg = "#1a1a2e"  # Dark mode fallback
        self.progress.set_colors(bg)

    def _build_pomodoro_tracker(self):
        """Visual tracker showing completed pomodoros."""
        self.tracker_frame = ctk.CTkFrame(self, fg_color="transparent", height=30)
        self.tracker_frame.pack(fill="x", padx=20, pady=(0, 5))

        self.tracker_label = ctk.CTkLabel(
            self.tracker_frame,
            text="",
            font=ctk.CTkFont(size=14),
        )
        self.tracker_label.pack()
        self._update_tracker()

    def _update_tracker(self):
        count = self.timer.pomodoro_count
        interval = self.timer.config["long_break_interval"]
        tomatoes = ""
        for i in range(count):
            if i > 0 and i % interval == 0:
                tomatoes += " 🎯"
            else:
                tomatoes += " 🍅"
        if not tomatoes:
            tomatoes = "还没有完成番茄钟，开始第一个吧！"
        self.tracker_label.configure(text=tomatoes)

    def _build_controls(self):
        """Start / Pause / Reset buttons."""
        self.controls_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.controls_frame.pack(pady=(10, 15))

        self.start_btn = ctk.CTkButton(
            self.controls_frame,
            text="▶ 开始",
            width=110,
            height=44,
            corner_radius=22,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=COLORS["work"],
            hover_color="#C0392B",
            command=self._on_start,
        )
        self.start_btn.pack(side="left", padx=6)

        self.pause_btn = ctk.CTkButton(
            self.controls_frame,
            text="⏸ 暂停",
            width=90,
            height=44,
            corner_radius=22,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color="#555555",
            hover_color="#444444",
            command=self._on_pause,
        )
        self.pause_btn.pack(side="left", padx=6)

        self.reset_btn = ctk.CTkButton(
            self.controls_frame,
            text="↺ 重置",
            width=90,
            height=44,
            corner_radius=22,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color="#555555",
            hover_color="#444444",
            command=self._on_reset,
        )
        self.reset_btn.pack(side="left", padx=6)

        self.skip_btn = ctk.CTkButton(
            self.controls_frame,
            text="⏭ 跳过",
            width=70,
            height=44,
            corner_radius=22,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#555555",
            hover_color="#444444",
            command=self._on_skip,
        )
        self.skip_btn.pack(side="left", padx=6)

    def _build_tasks(self):
        """Task list section."""
        self.tasks_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.tasks_frame.pack(fill="both", expand=True, padx=20, pady=(5, 5))

        # Section header
        header_row = ctk.CTkFrame(self.tasks_frame, fg_color="transparent")
        header_row.pack(fill="x", pady=(5, 8))

        ctk.CTkLabel(
            header_row,
            text="📋 待办事项",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(side="left")

        self.task_count_label = ctk.CTkLabel(
            header_row,
            text="",
            font=ctk.CTkFont(size=12),
            text_color="#888888",
        )
        self.task_count_label.pack(side="right")

        # Input row
        input_row = ctk.CTkFrame(self.tasks_frame, fg_color="transparent")
        input_row.pack(fill="x", pady=(0, 8))

        self.task_entry = ctk.CTkEntry(
            input_row,
            placeholder_text="添加新任务...",
            height=36,
            corner_radius=18,
            border_width=1,
        )
        self.task_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.task_entry.bind("<Return>", lambda e: self._add_task())

        self.add_task_btn = ctk.CTkButton(
            input_row,
            text="＋",
            width=36,
            height=36,
            corner_radius=18,
            font=ctk.CTkFont(size=18),
            command=self._add_task,
        )
        self.add_task_btn.pack(side="right")

        # Scrollable task list
        self.task_list_frame = ctk.CTkScrollableFrame(
            self.tasks_frame,
            corner_radius=8,
            border_width=0,
            fg_color="transparent",
            height=120,
        )
        self.task_list_frame.pack(fill="both", expand=True)

        # Separator before stats
        ctk.CTkFrame(self, fg_color="#333333", height=1).pack(fill="x", padx=20, pady=(5, 0))

    def _build_stats(self):
        """Statistics section."""
        self.stats_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.stats_frame.pack(fill="x", padx=20, pady=(10, 5))

        ctk.CTkLabel(
            self.stats_frame,
            text="📊 今日统计",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w")

        stats_row = ctk.CTkFrame(self.stats_frame, fg_color="transparent")
        stats_row.pack(fill="x", pady=(5, 0))

        # Today's pomodoros
        self.today_count_frame = self._make_stat_card(stats_row, "🍅", "0", "完成番茄")
        self.today_count_frame.pack(side="left", fill="x", expand=True, padx=(0, 5))

        # Today's focus time
        self.today_time_frame = self._make_stat_card(stats_row, "⏱", "0m", "专注时间")
        self.today_time_frame.pack(side="left", fill="x", expand=True, padx=(5, 0))

        # Weekly stats
        self.week_count_frame = self._make_stat_card(stats_row, "📅", "0", "本周")
        self.week_count_frame.pack(side="left", fill="x", expand=True, padx=(5, 0))

    def _make_stat_card(self, master, icon, value, label):
        frame = ctk.CTkFrame(master, corner_radius=10, height=60)
        ctk.CTkLabel(frame, text=icon, font=ctk.CTkFont(size=18)).pack(anchor="w", padx=10, pady=(8, 0))
        val_label = ctk.CTkLabel(frame, text=value, font=ctk.CTkFont(size=16, weight="bold"))
        val_label.pack(anchor="w", padx=10)
        ctk.CTkLabel(frame, text=label, font=ctk.CTkFont(size=11), text_color="#888888").pack(anchor="w", padx=10, pady=(0, 6))
        frame._value_label = val_label
        return frame

    def _build_footer(self):
        """Bottom status bar."""
        self.footer_frame = ctk.CTkFrame(self, fg_color="transparent", height=30)
        self.footer_frame.pack(fill="x", padx=20, pady=(5, 10))

        # Progress percentage
        self.progress_label = ctk.CTkLabel(
            self.footer_frame,
            text="",
            font=ctk.CTkFont(size=12),
            text_color="#666666",
        )
        self.progress_label.pack(side="left")

        # Version
        ctk.CTkLabel(
            self.footer_frame,
            text="v1.0",
            font=ctk.CTkFont(size=11),
            text_color="#444444",
        ).pack(side="right")

    # ── Event Handlers ──────────────────────────────────────────────────────

    def _on_start(self):
        self.timer.reload_config()
        self.timer.start()
        self._update_ui_state()

    def _on_pause(self):
        if self.timer.state == PomodoroTimer.STATE_RUNNING:
            self.timer.pause()
        elif self.timer.state == PomodoroTimer.STATE_PAUSED:
            self.timer.start()
        self._update_ui_state()

    def _on_reset(self):
        self.timer.reset()
        self._update_ui_state()
        self.progress.set_progress(0, COLORS["idle"])
        self.progress_label.configure(text="")

    def _on_skip(self):
        self.timer.skip()
        self._update_ui_state()
        self.progress.set_progress(0, self.timer.get_phase_color())

    def _on_tick(self, remaining, total, phase, state):
        if total > 0:
            pct = 1.0 - (remaining / total) if remaining > 0 else 1.0
            self.progress.set_progress(pct, self.timer.get_phase_color())

        mins, secs = divmod(remaining, 60)
        time_str = f"{mins:02d}:{secs:02d}"
        self.time_label.configure(text=time_str)

        # Update progress percentage
        if total > 0:
            pct_done = int((1 - remaining / total) * 100) if remaining > 0 else 100
            self.progress_label.configure(text=f"{pct_done}%")

    def _on_phase_change(self, phase):
        c = self.timer.get_phase_color()
        self.phase_label.configure(text=self.timer.get_phase_label())
        self._update_tracker()
        self._update_ui_state()

        # Flash taskbar
        self.after(100, lambda: self.focus_force())

    def _on_finish(self, phase):
        # Play sound
        cfg = self.data.get_config()
        if cfg.get("sound_enabled", True):
            self._play_notification()

        # Show notification via window title
        phase_names = {
            PomodoroTimer.PHASE_WORK: "专注",
            PomodoroTimer.PHASE_BREAK: "休息",
            PomodoroTimer.PHASE_LONG_BREAK: "长休息",
        }
        old_title = self.title()
        self.title(f"✅ {phase_names.get(phase, '')}完成！")
        self.after(3000, lambda: self.title(old_title))

        # Update stats
        self._refresh_stats()
        self._update_tracker()

    def _play_notification(self):
        """Play notification sound."""
        try:
            # Play a chime - Windows beep
            for freq, dur in [(800, 150), (1000, 150), (1200, 200)]:
                winsound.Beep(freq, dur)
        except Exception:
            pass

    def _update_ui_state(self):
        """Update button states and labels based on timer state."""
        state = self.timer.state
        phase = self.timer.phase

        if state == PomodoroTimer.STATE_RUNNING:
            self.start_btn.configure(text="▶ 运行中", state="disabled", fg_color="#555555")
            self.pause_btn.configure(text="⏸ 暂停", state="normal")
            self.state_label.configure(text="专注中...")
        elif state == PomodoroTimer.STATE_PAUSED:
            self.start_btn.configure(text="▶ 已暂停", state="disabled", fg_color="#555555")
            self.pause_btn.configure(text="▶ 继续", state="normal")
            self.state_label.configure(text="已暂停")
        else:
            self.start_btn.configure(text="▶ 开始", state="normal", fg_color=COLORS["work"])
            self.pause_btn.configure(text="⏸ 暂停", state="disabled")
            self.state_label.configure(text="准备就绪")

        # Phase-specific styling
        c = self.timer.get_phase_color()
        self.phase_label.configure(text_color=c)

    def _update_time_display(self):
        """Reset time display to current phase duration."""
        cfg = self.timer.config
        if self.timer.phase == PomodoroTimer.PHASE_WORK:
            mins = cfg["work_min"]
        elif self.timer.phase == PomodoroTimer.PHASE_LONG_BREAK:
            mins = cfg["long_break_min"]
        else:
            mins = cfg["break_min"]
        self.time_label.configure(text=f"{mins:02d}:00")

    # ── Tasks ───────────────────────────────────────────────────────────────

    def _add_task(self):
        text = self.task_entry.get().strip()
        if not text:
            return
        self.data.add_task(text)
        self.task_entry.delete(0, "end")
        self._refresh_tasks()

    def _toggle_task(self, task_id):
        self.data.toggle_task(task_id)
        self._refresh_tasks()

    def _delete_task(self, task_id):
        self.data.delete_task(task_id)
        self._refresh_tasks()

    def _refresh_tasks(self):
        for w in self.task_list_frame.winfo_children():
            w.destroy()

        tasks = self.data.get_tasks()
        # Show incomplete first
        tasks_sorted = sorted(tasks, key=lambda t: (t.get("done", False), -t["id"]))
        tasks_sorted = tasks_sorted[:20]  # Show at most 20

        for task in tasks_sorted:
            item = TaskItem(
                self.task_list_frame,
                task,
                on_toggle=self._toggle_task,
                on_delete=self._delete_task,
            )
            item.pack(fill="x", pady=1)

        # Update count
        total = len(tasks)
        done = sum(1 for t in tasks if t.get("done"))
        pending = total - done
        self.task_count_label.configure(text=f"{pending} 个待办 / {total} 个总计")

    # ── Stats ────────────────────────────────────────────────────────────────

    def _refresh_stats(self):
        today = self.data.get_today_stats()
        week = self.data.get_week_stats()

        # Update stat cards via stored references
        if hasattr(self.today_count_frame, "_value_label"):
            self.today_count_frame._value_label.configure(text=str(today["count"]))
        if hasattr(self.today_time_frame, "_value_label"):
            self.today_time_frame._value_label.configure(text=f"{today['focus_min']}m")
        if hasattr(self.week_count_frame, "_value_label"):
            self.week_count_frame._value_label.configure(text=str(week["count"]))

    # ── Settings Dialog ─────────────────────────────────────────────────────

    def _open_settings(self):
        dialog = SettingsDialog(self, self.data, self._on_settings_saved)
        dialog.grab_set()

    def _on_settings_saved(self):
        self.timer.reload_config()
        cfg = self.data.get_config()
        self._update_ui_state()
        self._update_time_display()
        self.progress.set_progress(0, self.timer.get_phase_color())

        # Apply theme
        ctk.set_appearance_mode(cfg.get("theme", "Dark"))
        self.attributes("-topmost", cfg.get("always_on_top", False))
        self._update_progress_bg()

    # ── Close handler ───────────────────────────────────────────────────────

    def _on_close(self):
        # Pause timer if running
        if self.timer.state == PomodoroTimer.STATE_RUNNING:
            self.timer.pause()
        self.destroy()


# ── Settings Dialog ──────────────────────────────────────────────────────────


class SettingsDialog(ctk.CTkToplevel):
    """Settings window."""

    def __init__(self, parent, data_manager: DataManager, on_save_callback):
        super().__init__(parent)
        self.data = data_manager
        self.on_save = on_save_callback
        self.cfg = data_manager.get_config()

        self.title("⚙ 设置")
        self.geometry("380x520")
        self.resizable(False, False)
        self.transient(parent)

        # Make it modal-ish
        self.attributes("-topmost", True)

        self._build_ui()

    def _build_ui(self):
        padding = {"padx": 24, "pady": (12, 4)}

        # Header
        ctk.CTkLabel(
            self,
            text="番茄钟设置",
            font=ctk.CTkFont(size=18, weight="bold"),
        ).pack(anchor="w", **padding)

        ctk.CTkFrame(self, fg_color="#333333", height=1).pack(fill="x", **padding)

        # ── Timer durations ──
        ctk.CTkLabel(
            self,
            text="⏱ 时长设置",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", **padding)

        self.work_var = ctk.IntVar(value=self.cfg["work_min"])
        self._make_slider("专注时长（分钟）", self.work_var, 5, 60, 1)

        self.break_var = ctk.IntVar(value=self.cfg["break_min"])
        self._make_slider("短休息时长（分钟）", self.break_var, 1, 30, 1)

        self.long_break_var = ctk.IntVar(value=self.cfg["long_break_min"])
        self._make_slider("长休息时长（分钟）", self.long_break_var, 5, 45, 1)

        self.interval_var = ctk.IntVar(value=self.cfg["long_break_interval"])
        self._make_slider("长休息间隔（番茄数）", self.interval_var, 2, 8, 1)

        ctk.CTkFrame(self, fg_color="#333333", height=1).pack(fill="x", **padding)

        # ── Options ──
        ctk.CTkLabel(
            self,
            text="🔧 选项",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", **padding)

        self.auto_break_var = ctk.BooleanVar(value=self.cfg["auto_start_break"])
        self._make_switch("自动开始休息", self.auto_break_var)

        self.auto_work_var = ctk.BooleanVar(value=self.cfg["auto_start_work"])
        self._make_switch("自动开始专注", self.auto_work_var)

        self.sound_var = ctk.BooleanVar(value=self.cfg["sound_enabled"])
        self._make_switch("提示音", self.sound_var)

        self.top_var = ctk.BooleanVar(value=self.cfg.get("always_on_top", False))
        self._make_switch("窗口置顶", self.top_var)

        ctk.CTkFrame(self, fg_color="#333333", height=1).pack(fill="x", **padding)

        # ── Theme ──
        theme_frame = ctk.CTkFrame(self, fg_color="transparent")
        theme_frame.pack(fill="x", padx=24, pady=(12, 4))
        ctk.CTkLabel(theme_frame, text="🎨 主题", font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w")

        self.theme_var = ctk.StringVar(value=self.cfg.get("theme", "Dark"))
        theme_selector = ctk.CTkSegmentedButton(
            self,
            values=["Dark", "Light", "System"],
            variable=self.theme_var,
            command=lambda v: ctk.set_appearance_mode(v),
        )
        theme_selector.pack(padx=24, pady=(5, 10), fill="x")

        # ── Save button ──
        ctk.CTkButton(
            self,
            text="💾 保存设置",
            height=44,
            corner_radius=22,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=COLORS["work"],
            hover_color="#C0392B",
            command=self._save,
        ).pack(pady=(15, 20))

    def _make_slider(self, label, variable, min_v, max_v, step):
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="x", padx=24, pady=(8, 2))

        label_w = ctk.CTkLabel(frame, text=label, font=ctk.CTkFont(size=13))
        label_w.pack(side="left")

        value_label = ctk.CTkLabel(frame, text=str(variable.get()),
                                   font=ctk.CTkFont(size=13, weight="bold"))
        value_label.pack(side="right")

        slider = ctk.CTkSlider(
            self,
            from_=min_v,
            to=max_v,
            number_of_steps=(max_v - min_v) // step if step > 0 else 1,
            variable=variable,
            command=lambda v, vl=value_label: vl.configure(text=str(int(v))),
        )
        slider.pack(fill="x", padx=24, pady=(2, 4))

    def _make_switch(self, label, variable):
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="x", padx=24, pady=(4, 2))

        ctk.CTkLabel(frame, text=label, font=ctk.CTkFont(size=13)).pack(side="left")
        switch = ctk.CTkSwitch(frame, text="", variable=variable, onvalue=True, offvalue=False)
        switch.pack(side="right")

    def _save(self):
        updates = {
            "work_min": self.work_var.get(),
            "break_min": self.break_var.get(),
            "long_break_min": self.long_break_var.get(),
            "long_break_interval": self.interval_var.get(),
            "auto_start_break": self.auto_break_var.get(),
            "auto_start_work": self.auto_work_var.get(),
            "sound_enabled": self.sound_var.get(),
            "always_on_top": self.top_var.get(),
            "theme": self.theme_var.get(),
        }
        self.data.set_config_many(updates)
        if self.on_save:
            self.on_save()
        self.destroy()


# ── Entry Point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = PomodoroApp()
    app.mainloop()
