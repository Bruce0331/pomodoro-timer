/* ═══════════════════════════════════════════════════════════════════════════
   🍅 Pomodoro Timer H5 — Application Logic
   ═══════════════════════════════════════════════════════════════════════════ */

/* ── Constants ────────────────────────────────────────────────────────────── */

const STORAGE_KEY = 'pomodoro_data';
const CIRCUMFERENCE = 2 * Math.PI * 108; // 678.584

const DEFAULT_CONFIG = {
  work_min: 25,
  break_min: 5,
  long_break_min: 15,
  long_break_interval: 4,
  auto_start_break: false,
  auto_start_work: false,
  sound_enabled: true,
  theme: 'dark',
};

const COLORS = {
  work:      '#BE514B',
  break:     '#D4A574',
  long_break: '#8B9DAF',
  idle:      '#A09890',
};

/* ── DataManager ──────────────────────────────────────────────────────────── */

class DataManager {
  constructor() {
    this.data = this._load();
  }

  _load() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        // Normalize theme to lowercase
        if (parsed.config && parsed.config.theme) {
          parsed.config.theme = parsed.config.theme.toLowerCase();
        }
        return parsed;
      }
    } catch (e) {
      console.warn('Failed to load data, using defaults:', e);
    }
    return { config: {}, tasks: [], stats: {}, sessions: [] };
  }

  _save() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(this.data));
    } catch (e) {
      if (e.name === 'QuotaExceededError') {
        // Trim old sessions and retry
        const sessions = this.data.sessions || [];
        if (sessions.length > 100) {
          this.data.sessions = sessions.slice(-100);
          this._save();
        }
      } else {
        console.warn('Failed to save data:', e);
      }
    }
  }

  // ── Config ──

  getConfig() {
    return { ...DEFAULT_CONFIG, ...(this.data.config || {}) };
  }

  setConfig(key, value) {
    if (!this.data.config) this.data.config = {};
    this.data.config[key] = value;
    this._save();
  }

  setConfigMany(updates) {
    if (!this.data.config) this.data.config = {};
    Object.assign(this.data.config, updates);
    this._save();
  }

  // ── Tasks ──

  getTasks() {
    return this.data.tasks || [];
  }

  addTask(text) {
    const tasks = (this.data.tasks ||= []);
    tasks.push({ id: Date.now(), text: text.trim(), done: false });
    this._save();
  }

  toggleTask(id) {
    const tasks = this.data.tasks || [];
    for (const t of tasks) {
      if (t.id === id) { t.done = !t.done; break; }
    }
    this._save();
  }

  deleteTask(id) {
    this.data.tasks = (this.data.tasks || []).filter(t => t.id !== id);
    this._save();
  }

  // ── Sessions & Stats ──

  recordSession(type, durationMin) {
    const today = new Date().toISOString().slice(0, 10);
    const now = new Date();
    const timeStr = String(now.getHours()).padStart(2, '0') + ':' +
                    String(now.getMinutes()).padStart(2, '0');

    // Per-day stats
    const stats = (this.data.stats ||= {});
    const day = (stats[today] ||= { count: 0, focus_min: 0, sessions: [] });
    day.count += 1;
    if (type === 'work') day.focus_min += durationMin;
    day.sessions.push({ type, duration: durationMin, time: timeStr });

    // Global session log (keep last 500)
    const sessions = (this.data.sessions ||= []);
    sessions.push({ date: today, type, duration: durationMin, time: timeStr });
    if (sessions.length > 500) {
      this.data.sessions = sessions.slice(-500);
    }

    this._save();
  }

  getTodayStats() {
    const today = new Date().toISOString().slice(0, 10);
    const stats = this.data.stats || {};
    return stats[today] || { count: 0, focus_min: 0 };
  }

  getWeekStats() {
    const stats = this.data.stats || {};
    const today = new Date();
    let totalCount = 0;
    let totalFocus = 0;
    for (let i = 0; i < 7; i++) {
      const d = new Date(today);
      d.setDate(d.getDate() - i);
      const key = d.toISOString().slice(0, 10);
      const day = stats[key];
      if (day) {
        totalCount += day.count || 0;
        totalFocus += day.focus_min || 0;
      }
    }
    return { count: totalCount, focus_min: totalFocus };
  }

  getAllTimeStats() {
    const stats = this.data.stats || {};
    let totalCount = 0;
    let totalFocus = 0;
    let daysActive = 0;
    for (const day of Object.values(stats)) {
      totalCount += day.count || 0;
      totalFocus += day.focus_min || 0;
      daysActive++;
    }
    return { count: totalCount, focus_min: totalFocus, days_active: daysActive };
  }
}

/* ── PomodoroTimer ────────────────────────────────────────────────────────── */

class PomodoroTimer {
  static STATE_IDLE     = 'idle';
  static STATE_RUNNING  = 'running';
  static STATE_PAUSED   = 'paused';
  static STATE_FINISHED = 'finished';

  static PHASE_WORK       = 'work';
  static PHASE_BREAK      = 'break';
  static PHASE_LONG_BREAK = 'long_break';

  constructor(dataManager) {
    this.data = dataManager;
    this.config = dataManager.getConfig();

    this.phase = PomodoroTimer.PHASE_WORK;
    this.state = PomodoroTimer.STATE_IDLE;
    this.remainingSeconds = 0;
    this.totalSeconds = 0;
    this.pomodoroCount = 0;

    // Wall-clock tracking
    this._endTime = null;
    this._intervalId = null;
    this._pausedRemaining = 0;

    // Callbacks
    this.onTick = null;
    this.onPhaseChange = null;
    this.onFinish = null;
  }

  reloadConfig() {
    this.config = this.data.getConfig();
  }

  _getDurationSeconds() {
    const m = this.config;
    if (this.phase === PomodoroTimer.PHASE_WORK) return m.work_min * 60;
    if (this.phase === PomodoroTimer.PHASE_LONG_BREAK) return m.long_break_min * 60;
    return m.break_min * 60;
  }

  start() {
    if (this.state === PomodoroTimer.STATE_IDLE ||
        this.state === PomodoroTimer.STATE_FINISHED) {
      this.remainingSeconds = this._getDurationSeconds();
      this.totalSeconds = this.remainingSeconds;
      this._pausedRemaining = 0;
    } else if (this.state === PomodoroTimer.STATE_PAUSED) {
      // Resume from pause
      this.remainingSeconds = this._pausedRemaining;
    } else {
      return; // Already running
    }

    this.state = PomodoroTimer.STATE_RUNNING;
    this._endTime = Date.now() + this.remainingSeconds * 1000;
    this._startInterval();
  }

  _startInterval() {
    if (this._intervalId) clearInterval(this._intervalId);
    this._intervalId = setInterval(() => this._tick(), 250);
  }

  pause() {
    if (this.state !== PomodoroTimer.STATE_RUNNING) return;
    this.state = PomodoroTimer.STATE_PAUSED;
    if (this._intervalId) {
      clearInterval(this._intervalId);
      this._intervalId = null;
    }
    // Save remaining time from wall clock
    this._pausedRemaining = Math.max(0, Math.ceil((this._endTime - Date.now()) / 1000));
  }

  reset() {
    if (this._intervalId) {
      clearInterval(this._intervalId);
      this._intervalId = null;
    }
    this.state = PomodoroTimer.STATE_IDLE;
    this.remainingSeconds = 0;
    this.totalSeconds = 0;
    this._endTime = null;
    this._pausedRemaining = 0;
    if (this.onTick) this.onTick(0, 0, this.phase, this.state);
  }

  skip() {
    if (this._intervalId) {
      clearInterval(this._intervalId);
      this._intervalId = null;
    }
    this._advancePhase(true);
  }

  _tick() {
    if (this.state !== PomodoroTimer.STATE_RUNNING) return;

    const now = Date.now();
    this.remainingSeconds = Math.max(0, Math.ceil((this._endTime - now) / 1000));

    if (this.onTick) {
      this.onTick(this.remainingSeconds, this.totalSeconds, this.phase, this.state);
    }

    if (this.remainingSeconds <= 0) {
      // Timer finished
      if (this._intervalId) {
        clearInterval(this._intervalId);
        this._intervalId = null;
      }
      this.state = PomodoroTimer.STATE_FINISHED;

      if (this.onTick) this.onTick(0, this.totalSeconds, this.phase, this.state);

      // Record session
      const durationMin = Math.floor(this.totalSeconds / 60);
      this.data.recordSession(this.phase, durationMin);

      if (this.phase === PomodoroTimer.PHASE_WORK) {
        this.pomodoroCount++;
      }

      if (this.onFinish) this.onFinish(this.phase);
      this._advancePhase(false);
    }
  }

  _advancePhase(skipped = false) {
    const cfg = this.config;
    const longInterval = cfg.long_break_interval;

    if (this.phase === PomodoroTimer.PHASE_WORK) {
      // After work → short break or long break
      if (this.pomodoroCount > 0 && this.pomodoroCount % longInterval === 0) {
        this.phase = PomodoroTimer.PHASE_LONG_BREAK;
      } else {
        this.phase = PomodoroTimer.PHASE_BREAK;
      }

      if (cfg.auto_start_break && !skipped) {
        this.state = PomodoroTimer.STATE_IDLE;
        this.remainingSeconds = this._getDurationSeconds();
        this.totalSeconds = this.remainingSeconds;
        this.start();
      } else {
        this.state = PomodoroTimer.STATE_IDLE;
      }
    } else {
      // After break → work
      this.phase = PomodoroTimer.PHASE_WORK;

      if (cfg.auto_start_work && !skipped) {
        this.state = PomodoroTimer.STATE_IDLE;
        this.remainingSeconds = this._getDurationSeconds();
        this.totalSeconds = this.remainingSeconds;
        this.start();
      } else {
        this.state = PomodoroTimer.STATE_IDLE;
      }
    }

    if (this.onPhaseChange) this.onPhaseChange(this.phase);
  }

  getPhaseLabel() {
    const labels = {
      [PomodoroTimer.PHASE_WORK]:       '专注时间',
      [PomodoroTimer.PHASE_BREAK]:      '短休息',
      [PomodoroTimer.PHASE_LONG_BREAK]: '长休息',
    };
    return labels[this.phase] || '准备就绪';
  }

  getPhaseColor() {
    const colors = {
      [PomodoroTimer.PHASE_WORK]:       COLORS.work,
      [PomodoroTimer.PHASE_BREAK]:      COLORS.break,
      [PomodoroTimer.PHASE_LONG_BREAK]: COLORS.long_break,
    };
    return colors[this.phase] || COLORS.idle;
  }
}

/* ── PomodoroApp ──────────────────────────────────────────────────────────── */

class PomodoroApp {
  constructor() {
    this.data = new DataManager();
    this.timer = new PomodoroTimer(this.data);

    // Audio context — created lazily on first user interaction
    this._audioCtx = null;

    this._cacheDom();
    this._applyTheme();
    this._bindEvents();
    this._wireTimerCallbacks();
    this._renderTasks();
    this._refreshStats();
    this._updateTracker();
    this._updateTimeDisplay();
    this._requestNotificationPermission();
  }

  _cacheDom() {
    this.els = {};
    const ids = [
      'btn-start', 'btn-pause', 'btn-reset', 'btn-skip',
      'time-display', 'phase-label', 'state-label',
      'progress-arc', 'progress-pct',
      'tracker-text',
      'task-input', 'btn-add-task', 'task-list', 'task-count',
      'btn-settings', 'settings-modal', 'btn-close-settings',
      'btn-save-settings', 'theme-selector',
      'setting-work', 'setting-break', 'setting-long-break', 'setting-interval',
      'setting-work-val', 'setting-break-val', 'setting-long-break-val', 'setting-interval-val',
      'setting-auto-break', 'setting-auto-work', 'setting-sound',
      'stat-today-count', 'stat-today-time', 'stat-week-count',
    ];
    for (const id of ids) {
      this.els[id] = document.getElementById(id);
    }
  }

  // ── Theme ────────────────────────────────────────────────────────────────

  _applyTheme() {
    const cfg = this.data.getConfig();
    let theme = cfg.theme || 'dark';
    if (theme === 'system') {
      theme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    }
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]').content =
      theme === 'dark' ? '#1A1614' : '#F6EFED';
  }

  // ── SVG Progress Ring ────────────────────────────────────────────────────

  _updateProgressRing(pct) {
    const arc = this.els['progress-arc'];
    const offset = CIRCUMFERENCE * (1 - Math.max(0, Math.min(1, pct)));
    arc.style.strokeDashoffset = String(offset);
  }

  _setProgressColor(color) {
    this.els['progress-arc'].style.stroke = color;
  }

  // ── Event Binding ────────────────────────────────────────────────────────

  _bindEvents() {
    // Timer controls
    this.els['btn-start'].addEventListener('click', () => this._onStart());
    this.els['btn-pause'].addEventListener('click', () => this._onPause());
    this.els['btn-reset'].addEventListener('click', () => this._onReset());
    this.els['btn-skip'].addEventListener('click', () => this._onSkip());

    // Task input
    this.els['task-input'].addEventListener('keydown', (e) => {
      if (e.key === 'Enter') this._addTask();
    });
    this.els['btn-add-task'].addEventListener('click', () => this._addTask());

    // Settings modal
    this.els['btn-settings'].addEventListener('click', () => this._openSettings());
    this.els['btn-close-settings'].addEventListener('click', () => this._closeSettings());
    this.els['btn-save-settings'].addEventListener('click', () => this._saveSettings());
    this.els['settings-modal'].addEventListener('click', (e) => {
      if (e.target === this.els['settings-modal']) this._closeSettings();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') this._closeSettings();
    });

    // Sliders — live value display
    this.els['setting-work'].addEventListener('input', (e) => {
      this.els['setting-work-val'].textContent = e.target.value;
    });
    this.els['setting-break'].addEventListener('input', (e) => {
      this.els['setting-break-val'].textContent = e.target.value;
    });
    this.els['setting-long-break'].addEventListener('input', (e) => {
      this.els['setting-long-break-val'].textContent = e.target.value;
    });
    this.els['setting-interval'].addEventListener('input', (e) => {
      this.els['setting-interval-val'].textContent = e.target.value;
    });

    // Theme selector
    this.els['theme-selector'].addEventListener('click', (e) => {
      const btn = e.target.closest('.theme-btn');
      if (!btn) return;
      const themeValue = btn.dataset.themeValue;
      if (!themeValue) return;
      this._selectTheme(themeValue);
    });

    // Visibility change — force tick when returning to tab
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && this.timer.state === PomodoroTimer.STATE_RUNNING) {
        this.timer._tick();
      }
    });
  }

  _wireTimerCallbacks() {
    this.timer.onTick = (remaining, total, _phase, _state) => this._onTick(remaining, total, _phase, _state);
    this.timer.onPhaseChange = (phase) => this._onPhaseChange(phase);
    this.timer.onFinish = (phase) => this._onFinish(phase);
  }

  // ── Timer Handlers ───────────────────────────────────────────────────────

  _onStart() {
    // Initialize AudioContext on first user gesture
    this._ensureAudioContext();
    this.timer.reloadConfig();
    this.timer.start();
    this._updateUiState();
  }

  _onPause() {
    if (this.timer.state === PomodoroTimer.STATE_RUNNING) {
      this.timer.pause();
    } else if (this.timer.state === PomodoroTimer.STATE_PAUSED) {
      this.timer.start();
    }
    this._updateUiState();
  }

  _onReset() {
    this.timer.reset();
    this._updateUiState();
    this._updateProgressRing(0);
    this._setProgressColor(COLORS.idle);
    this.els['progress-pct'].textContent = '';
  }

  _onSkip() {
    this.timer.skip();
    this._updateUiState();
    this._updateProgressRing(0);
    this._setProgressColor(this.timer.getPhaseColor());
  }

  _onTick(remaining, total, _phase, _state) {
    const pct = total > 0 ? 1.0 - Math.max(0, remaining) / total : 0;
    this._updateProgressRing(pct);

    const mins = Math.floor(remaining / 60);
    const secs = remaining % 60;
    this.els['time-display'].textContent =
      String(mins).padStart(2, '0') + ':' + String(secs).padStart(2, '0');

    if (total > 0) {
      const pctDone = remaining > 0 ? Math.round((1 - remaining / total) * 100) : 100;
      this.els['progress-pct'].textContent = pctDone + '%';
    }
  }

  _onPhaseChange(_phase) {
    const c = this.timer.getPhaseColor();
    this.els['phase-label'].textContent = this.timer.getPhaseLabel();
    this.els['phase-label'].style.color = c;
    this._updateTracker();
    this._updateUiState();
  }

  _onFinish(phase) {
    const cfg = this.data.getConfig();
    if (cfg.sound_enabled) this._notifySound();

    // Flash title
    const phaseNames = {
      [PomodoroTimer.PHASE_WORK]:       '专注',
      [PomodoroTimer.PHASE_BREAK]:      '休息',
      [PomodoroTimer.PHASE_LONG_BREAK]: '长休息',
    };
    const oldTitle = document.title;
    document.title = `✅ ${phaseNames[phase] || ''}完成！`;
    setTimeout(() => { document.title = oldTitle; }, 3000);

    // Browser notification
    this._notifyBrowser('🍅 番茄钟', `${phaseNames[phase] || ''}完成！`);

    this._refreshStats();
    this._updateTracker();
  }

  // ── UI State ─────────────────────────────────────────────────────────────

  _updateUiState() {
    const state = this.timer.state;
    const startBtn = this.els['btn-start'];
    const pauseBtn = this.els['btn-pause'];
    const stateLabel = this.els['state-label'];

    if (state === PomodoroTimer.STATE_RUNNING) {
      startBtn.textContent = '▶ 运行中';
      startBtn.disabled = true;
      pauseBtn.textContent = '⏸ 暂停';
      pauseBtn.disabled = false;
      stateLabel.textContent = '专注中...';
    } else if (state === PomodoroTimer.STATE_PAUSED) {
      startBtn.textContent = '▶ 已暂停';
      startBtn.disabled = true;
      pauseBtn.textContent = '▶ 继续';
      pauseBtn.disabled = false;
      stateLabel.textContent = '已暂停';
    } else {
      startBtn.textContent = '▶ 开始';
      startBtn.disabled = false;
      pauseBtn.textContent = '⏸ 暂停';
      pauseBtn.disabled = true;
      stateLabel.textContent = '准备就绪';
    }

    // Phase label color
    this.els['phase-label'].style.color = this.timer.getPhaseColor();
  }

  _updateTimeDisplay() {
    const cfg = this.timer.config;
    let mins;
    if (this.timer.phase === PomodoroTimer.PHASE_WORK) {
      mins = cfg.work_min;
    } else if (this.timer.phase === PomodoroTimer.PHASE_LONG_BREAK) {
      mins = cfg.long_break_min;
    } else {
      mins = cfg.break_min;
    }
    this.els['time-display'].textContent =
      String(mins).padStart(2, '0') + ':00';
  }

  // ── Tracker ──────────────────────────────────────────────────────────────

  _updateTracker() {
    const count = this.timer.pomodoroCount;
    const interval = this.timer.config.long_break_interval;
    let tomatoes = '';
    for (let i = 0; i < count; i++) {
      if (i > 0 && i % interval === 0) {
        tomatoes += ' 🎯';
      } else {
        tomatoes += ' 🍅';
      }
    }
    this.els['tracker-text'].textContent = tomatoes || '还没有完成番茄钟，开始第一个吧！';
  }

  // ── Tasks ────────────────────────────────────────────────────────────────

  _addTask() {
    const input = this.els['task-input'];
    const text = input.value.trim();
    if (!text) return;
    this.data.addTask(text);
    input.value = '';
    this._renderTasks();
  }

  _toggleTask(id) {
    this.data.toggleTask(id);
    this._renderTasks();
  }

  _deleteTask(id) {
    this.data.deleteTask(id);
    this._renderTasks();
  }

  _renderTasks() {
    const list = this.els['task-list'];
    list.innerHTML = '';

    const tasks = this.data.getTasks();
    // Sort: incomplete first, then by id descending (newest first)
    const sorted = [...tasks]
      .sort((a, b) => {
        if (a.done !== b.done) return a.done ? 1 : -1;
        return b.id - a.id;
      })
      .slice(0, 20);

    for (const task of sorted) {
      const li = this._createTaskElement(task);
      list.appendChild(li);
    }

    const total = tasks.length;
    const done = tasks.filter(t => t.done).length;
    const pending = total - done;
    this.els['task-count'].textContent = `${pending} 个待办 / ${total} 个总计`;
  }

  _createTaskElement(task) {
    const li = document.createElement('li');
    li.className = 'task-item';

    // Checkbox
    const label = document.createElement('label');
    label.className = 'task-item__checkbox';
    const cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.checked = task.done;
    const checkmark = document.createElement('span');
    checkmark.className = 'task-item__checkmark';
    label.appendChild(cb);
    label.appendChild(checkmark);

    cb.addEventListener('change', () => this._toggleTask(task.id));

    // Text
    const span = document.createElement('span');
    span.className = 'task-item__text' + (task.done ? ' task-item__text--done' : '');
    span.textContent = task.text;

    // Delete button
    const delBtn = document.createElement('button');
    delBtn.className = 'task-item__delete';
    delBtn.textContent = '✕';
    delBtn.setAttribute('aria-label', '删除任务');
    delBtn.addEventListener('click', () => this._deleteTask(task.id));

    li.appendChild(label);
    li.appendChild(span);
    li.appendChild(delBtn);
    return li;
  }

  // ── Stats ────────────────────────────────────────────────────────────────

  _refreshStats() {
    const today = this.data.getTodayStats();
    const week = this.data.getWeekStats();
    this.els['stat-today-count'].textContent = String(today.count);
    this.els['stat-today-time'].textContent = today.focus_min + 'm';
    this.els['stat-week-count'].textContent = String(week.count);
  }

  // ── Settings ─────────────────────────────────────────────────────────────

  _openSettings() {
    const cfg = this.data.getConfig();

    // Set slider values
    this.els['setting-work'].value = cfg.work_min;
    this.els['setting-work-val'].textContent = cfg.work_min;
    this.els['setting-break'].value = cfg.break_min;
    this.els['setting-break-val'].textContent = cfg.break_min;
    this.els['setting-long-break'].value = cfg.long_break_min;
    this.els['setting-long-break-val'].textContent = cfg.long_break_min;
    this.els['setting-interval'].value = cfg.long_break_interval;
    this.els['setting-interval-val'].textContent = cfg.long_break_interval;

    // Set switches
    this.els['setting-auto-break'].checked = cfg.auto_start_break;
    this.els['setting-auto-work'].checked = cfg.auto_start_work;
    this.els['setting-sound'].checked = cfg.sound_enabled;

    // Set theme
    this._selectTheme(cfg.theme || 'dark');

    // Show modal
    this.els['settings-modal'].classList.add('modal-overlay--open');
    document.body.style.overflow = 'hidden';
  }

  _closeSettings() {
    this.els['settings-modal'].classList.remove('modal-overlay--open');
    document.body.style.overflow = '';
  }

  _selectTheme(value) {
    // Update active button
    const btns = this.els['theme-selector'].querySelectorAll('.theme-btn');
    btns.forEach(btn => {
      btn.classList.toggle('theme-btn--active', btn.dataset.themeValue === value);
    });
    // Check the hidden radio
    const radio = this.els['theme-selector'].querySelector(
      `input[name="theme"][value="${value}"]`
    );
    if (radio) radio.checked = true;
  }

  _saveSettings() {
    const updates = {
      work_min: parseInt(this.els['setting-work'].value, 10),
      break_min: parseInt(this.els['setting-break'].value, 10),
      long_break_min: parseInt(this.els['setting-long-break'].value, 10),
      long_break_interval: parseInt(this.els['setting-interval'].value, 10),
      auto_start_break: this.els['setting-auto-break'].checked,
      auto_start_work: this.els['setting-auto-work'].checked,
      sound_enabled: this.els['setting-sound'].checked,
      theme: this.els['theme-selector'].querySelector('input[name="theme"]:checked').value,
    };
    this.data.setConfigMany(updates);
    this.timer.reloadConfig();
    this._applyTheme();
    this._updateUiState();
    this._updateTimeDisplay();
    this._updateProgressRing(0);
    this._setProgressColor(this.timer.getPhaseColor());
    this._closeSettings();
  }

  // ── Notifications ────────────────────────────────────────────────────────

  _ensureAudioContext() {
    if (this._audioCtx) return;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    this._audioCtx = new AC();
  }

  _notifySound() {
    if (!this._audioCtx) return;
    const ctx = this._audioCtx;
    if (ctx.state === 'suspended') ctx.resume();

    const notes = [[800, 150], [1000, 150], [1200, 200]];
    let startTime = ctx.currentTime;

    for (const [freq, dur] of notes) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.type = 'sine';
      osc.frequency.value = freq;
      gain.gain.value = 0.15;
      gain.gain.exponentialRampToValueAtTime(0.001, startTime + dur / 1000);
      osc.start(startTime);
      osc.stop(startTime + dur / 1000);
      startTime += dur / 1000;
    }
  }

  async _requestNotificationPermission() {
    if (!('Notification' in window)) return;
    if (Notification.permission === 'default') {
      try {
        await Notification.requestPermission();
      } catch (e) {
        // Silently fail
      }
    }
  }

  _notifyBrowser(title, body) {
    if (!('Notification' in window)) return;
    if (Notification.permission !== 'granted') return;
    try {
      new Notification(title, { body, silent: true });
    } catch (e) {
      // Silently fail
    }
  }
}

/* ── Entry Point ──────────────────────────────────────────────────────────── */

document.addEventListener('DOMContentLoaded', () => {
  new PomodoroApp();
});
