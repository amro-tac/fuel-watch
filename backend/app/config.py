import sys
from pydantic_settings import BaseSettings


DEFAULT_SECRET = "dev-secret-change-in-production"


class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite+aiosqlite:///./fuelwatch.db"
    SECRET_KEY: str = DEFAULT_SECRET

    # Off by default so anything not explicitly a dev box is treated as
    # exposed. Controls the interactive API docs and whether the app is
    # willing to run on placeholder secrets.
    DEBUG: bool = False

    # 12 hours, not a week. A stolen token is usable until it expires,
    # and "signed out" in the browser does nothing to a token someone
    # else already has — see token_version on User for the revocation.
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 12

    # Login throttling. In-memory, so it protects a single process; put
    # a real limiter at the reverse proxy if you run several workers.
    LOGIN_MAX_ATTEMPTS: int = 8
    LOGIN_WINDOW_SECONDS: int = 300
    LOGIN_LOCKOUT_SECONDS: int = 900

    # Comma-separated allowed CORS origins
    ALLOWED_ORIGINS: str = "http://localhost:5173,http://localhost:4173"

    CURRENCY: str = "₪"

    # ── Detection thresholds ────────────────────────────────────
    # A fill's consumption is scored as a robust z against the truck's
    # own history. Percent thresholds are the fallback used until the
    # truck has MIN_BASELINE_SAMPLES segments of history.
    Z_REVIEW: float = 2.5
    Z_INVESTIGATE: float = 3.5
    PCT_REVIEW: float = 20.0
    PCT_INVESTIGATE: float = 40.0
    MIN_BASELINE_SAMPLES: int = 5

    # Unaccounted distance = odometer delta − sum of logged trip km.
    # Flagged when it exceeds BOTH the absolute and percentage floors,
    # so short hops don't trip on rounding.
    UNACCOUNTED_KM_ABS: float = 15.0
    UNACCOUNTED_KM_PCT: float = 15.0

    # Litres a loaded truck spends per 100 m of climbing. Off by default:
    # the learned per-truck baseline already absorbs the average hilliness
    # of that truck's usual work, so this correction only earns its keep
    # once the route mix varies — and only with a constant fitted from
    # your own data rather than guessed.
    ELEV_LITERS_PER_100M_CLIMB: float = 0.0

    # Physically implausible readings — almost always a typo, but they
    # have to be caught or they poison the baseline.
    MIN_PLAUSIBLE_L_PER_100KM: float = 8.0
    MAX_PLAUSIBLE_L_PER_100KM: float = 120.0
    # Two fills on one truck closer together than this are suspicious.
    RAPID_REFILL_MINUTES: int = 30

    # Litres an idling truck burns per hour. Checkpoint queues, loading
    # bays and traffic are ordinary here, and diesel burned standing
    # still has to be allowed for or the drivers who had the worst days
    # are exactly the ones the system accuses.
    IDLE_LITERS_PER_HOUR: float = 2.5

    # ── Yard tank reconciliation ────────────────────────────────
    # opening dip + deliveries − recorded fills should equal the closing
    # dip. The percentage floor matters: diesel expands about 0.08% per
    # °C, so a tank read cold in the morning and warm in the afternoon
    # legitimately differs by over 1% across a summer day.
    TANK_VARIANCE_ABS_L: float = 40.0
    TANK_VARIANCE_PCT: float = 1.5

    # ── Efficiency drift (maintenance, not misuse) ──────────────
    # A truck's recent median vs its older median. Creeping consumption
    # is injectors, tyres or a clogged filter — flagged for the workshop.
    DRIFT_PCT: float = 8.0
    DRIFT_WINDOW_SEGMENTS: int = 6

    # ── Pump feed ───────────────────────────────────────────────
    # A DIY controller publishing to a broker.
    MQTT_HOST: str = ""
    MQTT_PORT: int = 1883
    MQTT_USERNAME: str = ""
    MQTT_PASSWORD: str = ""
    MQTT_TOPIC: str = "fuelwatch/pump/+/dispense"

    # Shared secret for POST /api/v1/pump/ingest. The caller signs the
    # raw request body: HMAC-SHA256 hex in X-Fuelwatch-Signature.
    PUMP_INGEST_SECRET: str = ""

    # Modbus polling, for controllers with an RS-485 board.
    # REGISTERS IS DELIBERATELY EMPTY. Register maps differ between
    # models and firmware revisions, and a guessed address reads a
    # plausible-looking wrong number rather than failing loudly — which
    # would put invented litres into the ledger. Copy the addresses out
    # of your unit's manual before enabling this.
    MODBUS_ENABLED: bool = False
    MODBUS_MODE: str = "rtu"              # rtu (serial) | tcp
    MODBUS_PORT: str = "/dev/ttyUSB0"     # rtu only
    MODBUS_BAUDRATE: int = 9600
    MODBUS_HOST: str = ""                 # tcp only
    MODBUS_TCP_PORT: int = 502
    MODBUS_UNIT_ID: int = 1
    MODBUS_POLL_SECONDS: int = 60
    MODBUS_DEVICE_SERIAL: str = ""        # which PumpDevice these reads belong to
    # JSON: {"totalizer": {"address": 40001, "words": 2, "scale": 0.01}, ...}
    MODBUS_REGISTERS: str = ""

    # ── Phase 2: GPS trips (Traccar) ────────────────────────────
    TRACCAR_URL: str = ""
    TRACCAR_TOKEN: str = ""
    TRACCAR_SYNC_INTERVAL_MINUTES: int = 30

    # ── Alerts ──────────────────────────────────────────────────
    # A flag nobody opens is not a control. Every channel below is
    # optional and silently inert until configured.
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    # Any endpoint accepting a JSON POST — WhatsApp Business relays,
    # Slack, n8n, whatever the yard already runs.
    ALERT_WEBHOOK_URL: str = ""
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    ALERT_EMAIL_TO: str = ""     # comma-separated
    # Only investigate-level flags interrupt anyone. Review-level ones
    # wait for the weekly digest.
    ALERT_ON_REVIEW: bool = False
    DIGEST_ENABLED: bool = False
    DIGEST_WEEKDAY: int = 6      # 0=Monday … 6=Sunday
    DIGEST_HOUR: int = 7         # local server hour
    PUBLIC_URL: str = "http://localhost:5175"

    # Uploaded odometer photos
    MAX_UPLOAD_MB: int = 10

    class Config:
        env_file = ".env"

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def pump_feed_enabled(self) -> bool:
        """Any automated path configured. The UI also checks whether a
        device has actually reported recently — configured is not the
        same as working, and the pump lamp must not claim otherwise."""
        return bool(self.MQTT_HOST or self.PUMP_INGEST_SECRET or self.MODBUS_ENABLED)

    @property
    def modbus_registers(self) -> dict:
        import json
        try:
            return json.loads(self.MODBUS_REGISTERS) if self.MODBUS_REGISTERS else {}
        except json.JSONDecodeError:
            return {}

    @property
    def gps_enabled(self) -> bool:
        return bool(self.TRACCAR_URL and self.TRACCAR_TOKEN)


settings = Settings()

if settings.SECRET_KEY == DEFAULT_SECRET:
    # A warning here used to be enough. It isn't: in a container it
    # scrolls past before anyone reads it, and the default key is
    # published in .env.example — so anyone who can read the repo can
    # mint an admin token for a deployment that kept it. Refusing to
    # start is the only version of this that actually protects anyone.
    if not settings.DEBUG:
        raise RuntimeError(
            "SECRET_KEY is still the published default, so anyone who has seen "
            "this project's .env.example could forge an admin session.\n"
            "Generate a real key:\n"
            '    python -c "import secrets; print(secrets.token_hex(32))"\n'
            "and set SECRET_KEY in your .env — or set DEBUG=true if this is a "
            "throwaway local instance."
        )
    print(
        "\n⚠️  DEBUG mode with the default SECRET_KEY. Fine locally, never deployed.\n",
        file=sys.stderr,
    )
