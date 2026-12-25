# In simple words: All settings in one place. They come from environment variables and Secret Manager, so no
# password is written in the code.

"""Runtime configuration (12-factor: everything comes from env vars / Secret Manager)."""

import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # .env = cloud config + secrets (read by the infra scripts); .env.local = local-testing overrides
    model_config = SettingsConfigDict(env_file=(".env", ".env.local"), extra="ignore")

    # ---- runtime -------------------------------------------------------------------------
    role: str = "api"  # api | worker | all  (all = api + worker routes in one process, for local dev)
    local_mode: bool = False  # in-memory store + inline bus + local crypto + dev tokens (tests / offline dev)
    log_level: str = "INFO"
    # Local testing against the REAL Firebase project (Auth + Firestore) without deploying:
    #   USE_PUBSUB=0       process events in-process instead of publishing to Pub/Sub
    #   LOCAL_SCHEDULER=1  run the 1-min poll / 15-min renew jobs inside the API process
    use_pubsub: bool | None = None  # default: on, unless LOCAL_MODE
    use_kms: bool | None = None  # default: on, unless LOCAL_MODE
    local_scheduler: bool = False

    # ---- GCP -------------------------------------------------------------------------------
    gcp_project_id: str = ""
    gcp_region: str = "us-central1"
    kms_key_name: str = ""  # projects/<p>/locations/us-central1/keyRings/signalhub/cryptoKeys/tokens
    pubsub_topic: str = "signal-events"

    # ---- URLs ------------------------------------------------------------------------------
    api_base_url: str = "http://localhost:8080"  # public URL of the api service (OAuth + webhooks)
    web_base_url: str = "http://localhost:8081"  # Firebase Hosting URL (web app / Teams tab)
    cors_extra_origins: str = "http://localhost:8081,http://localhost:19006"

    # ---- product limits ------------------------------------------------------------------------
    max_users: int = 100
    item_retention_days: int = 30
    poll_interval_seconds: int = 60
    renew_window_minutes: int = 30

    # ---- secrets (Secret Manager in prod). The two defaults are only for running it on your own computer ----
    state_signing_key: str = "dev-only-state-key-change-me"
    local_encryption_key: str = "dev-only-local-encryption-key"

    slack_client_id: str = ""
    slack_client_secret: str = ""
    slack_signing_secret: str = ""

    ms_client_id: str = ""
    ms_client_secret: str = ""
    ms_oauth_tenant: str = "common"  # common = work/school + personal Microsoft accounts

    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""

    teams_bot_client_id: str = ""
    teams_bot_client_secret: str = ""
    teams_bot_tenant_id: str = ""

    # iCloud link of the shared "Capture to SignalHub" Apple Shortcut (created once, see docs/siri-shortcut.md)
    siri_shortcut_url: str = ""

    @property
    def kms_key(self) -> str:
        return self.kms_key_name or (
            f"projects/{self.gcp_project_id}/locations/{self.gcp_region}/keyRings/signalhub/cryptoKeys/tokens"
            if self.gcp_project_id else ""
        )

    @property
    def pubsub_enabled(self) -> bool:
        return (not self.local_mode) if self.use_pubsub is None else self.use_pubsub

    @property
    def kms_enabled(self) -> bool:
        return (not self.local_mode) if self.use_kms is None else self.use_kms

    @property
    def cors_origins(self) -> list[str]:
        extra = [o.strip() for o in self.cors_extra_origins.split(",") if o.strip()]
        return list(dict.fromkeys([self.web_base_url.rstrip("/"), *extra]))


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    # K_SERVICE is set by Cloud Run. The default key is public, so anyone could sign their own sign-in state with it
    if os.environ.get("K_SERVICE") and settings.state_signing_key == Settings.model_fields["state_signing_key"].default:
        raise RuntimeError("STATE_SIGNING_KEY is not set. Run infra/push-secrets.sh, then infra/deploy.sh.")
    return settings
