"""Central configuration and paths for GaitGuard."""

from pathlib import Path

# ---- Project paths ----
ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "db" / "gaitguard.db"

# ---- Frontend settings (from the imported frontend) ----
BASE_DIR = ROOT
ASSETS_DIR = BASE_DIR / "frontend" / "assets"
DATABASE_DIR = BASE_DIR / "db"
UPLOADS_DIR = BASE_DIR / "data" / "uploads"

LOGO_PATH = ASSETS_DIR / "logo.png"
STYLES_PATH = ASSETS_DIR / "styles.css"

APP_NAME = "GaitGuard"
APP_TAGLINE = "AI-Based Gait Analysis & Clinical Movement Intelligence"
APP_VERSION = "2.0.0"

ALLOWED_VIDEO_EXTENSIONS = ["mp4", "mov", "avi", "webm"]
MAX_VIDEO_SIZE_MB = 200

MIN_PASSWORD_LENGTH = 10

# ---- Sign-in security ----
SECRETS_PATH = BASE_DIR / ".streamlit" / "secrets.toml"
CODE_VALID_MINUTES = 10  # emailed codes for Sign Up, Forgot Password and email changes
CODE_RESEND_SECONDS = 60
MAX_CODE_TRIES = 5
MAX_CODES_PER_HOUR = 5
MAX_PATIENT_SIGN_UP_CODES_PER_HOUR = 50  # all patients together; protects the sending mailbox
MAX_FAILED_SIGN_INS = 5
LOCK_MINUTES = 15
IDLE_LOGOUT_MINUTES = 30
MAX_SESSION_HOURS = 12
STAY_SIGNED_IN_DAYS = 30  # only for patients who tick the box
SESSION_COOKIE = "gaitguard_session"

# Names, units and decimals for display only. These are NOT clinical thresholds.
# Any threshold must be approved by the physiotherapist before it is added here.
GAIT_METRICS = {
    "walking_speed": ("Walking Speed", "m/s", 2),
    "step_length": ("Step Length", "m", 2),
    "stride_length": ("Stride Length", "m", 2),
    "cadence": ("Cadence", "steps/min", 1),
    "stance_phase": ("Stance Phase", "%", 1),
    "swing_phase": ("Swing Phase", "%", 1),
    "symmetry": ("L-R Symmetry", "%", 1),
}

ADVISORY_TEXT = (
    "GaitGuard is decision support for physiotherapists. It is not a diagnostic device "
    "and its output is not a diagnosis."
)

SESSION_STATUS_LABELS = {
    "awaiting_analysis": "Analysis not available yet",
    "completed": "Completed",
    "failed": "Analysis failed",
}

ROLE_LABELS = {
    "patient": "Patient",
    "physiotherapist": "Physiotherapist",
    "admin": "Administrator",
}

ROLE_PAGE_PATHS = {
    "patient": "frontend/app_pages/patient_dashboard.py",
    "physiotherapist": "frontend/app_pages/physiotherapist_dashboard.py",
    "admin": "frontend/app_pages/admin_dashboard.py",
}

PALETTE = {
    "primary": "#0F766E",
    "primary_light": "#14B8A6",
    "secondary": "#0284C7",
    "indigo": "#4F46E5",
    "success": "#10B981",
    "warning": "#F59E0B",
    "danger": "#EF4444",
    "navy": "#0F172A",
    "slate": "#475569",
    "muted": "#64748B",
    "surface": "#FFFFFF",
    "background": "#F8FAFC",
    "border": "#E2E8F0",
}


def ensure_directories() -> None:
    """Create required runtime directories if they do not exist."""
    for directory in (ASSETS_DIR, DATABASE_DIR, UPLOADS_DIR):
        directory.mkdir(parents=True, exist_ok=True)
