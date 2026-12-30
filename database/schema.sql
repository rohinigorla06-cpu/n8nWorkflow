PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS students (
    student_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    branch TEXT NOT NULL,
    year INTEGER NOT NULL CHECK (year BETWEEN 1 AND 5),
    email TEXT UNIQUE,
    study_hours_per_day REAL NOT NULL DEFAULT 3.0 CHECK (study_hours_per_day BETWEEN 0.5 AND 16),
    study_days TEXT NOT NULL DEFAULT '[0,1,2,3,4,5,6]',
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 120),
    subject TEXT NOT NULL,
    task_type TEXT NOT NULL CHECK (task_type IN
        ('Assignment','Lab Record','Exam','Presentation','Project','Seminar','Other')),
    deadline TEXT NOT NULL,
    estimated_hours REAL NOT NULL CHECK (estimated_hours > 0 AND estimated_hours <= 100),
    progress_percent INTEGER NOT NULL DEFAULT 0 CHECK (progress_percent BETWEEN 0 AND 100),
    difficulty TEXT NOT NULL CHECK (difficulty IN ('Low','Medium','High')),
    importance TEXT NOT NULL CHECK (importance IN ('Low','Medium','High')),
    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending','In Progress','Completed')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_student ON tasks(student_id);

CREATE TABLE IF NOT EXISTS workload_analyses (
    analysis_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    run_at TEXT NOT NULL,
    horizon_end TEXT NOT NULL,
    total_pending_hours REAL NOT NULL,
    total_capacity_hours REAL NOT NULL,
    utilisation REAL NOT NULL,
    load_level TEXT NOT NULL CHECK (load_level IN ('Normal','Heavy','Overloaded')),
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS study_plans (
    plan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    analysis_id INTEGER REFERENCES workload_analyses(analysis_id) ON DELETE SET NULL,
    version INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('Proposed','Accepted','Revised')),
    ai_explanation TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plan_sessions (
    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL REFERENCES study_plans(plan_id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks(task_id) ON DELETE CASCADE,
    session_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    planned_hours REAL NOT NULL CHECK (planned_hours > 0),
    session_status TEXT NOT NULL DEFAULT 'Planned'
        CHECK (session_status IN ('Planned','Done','Skipped'))
);

CREATE INDEX IF NOT EXISTS idx_sessions_plan ON plan_sessions(plan_id);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    dedupe_key TEXT NOT NULL UNIQUE,
    sent_at TEXT,
    channel TEXT,
    status TEXT NOT NULL CHECK (status IN ('Sent','Failed')),
    error TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS error_logs (
    error_id INTEGER PRIMARY KEY AUTOINCREMENT,
    workflow TEXT NOT NULL,
    at TEXT NOT NULL,
    message TEXT NOT NULL
);
