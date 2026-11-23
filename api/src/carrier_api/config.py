"""Runtime configuration, read from the environment (and `.env` locally)."""

from typing import Annotated, Any, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

CsvList = Annotated[list[str], NoDecode]


def _split_csv(value: Any) -> list[str]:
    if value is None:
        return []
    items = value.split(",") if isinstance(value, str) else list(value)
    return [str(item).strip() for item in items if str(item).strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    tms_host: str = "tramway.proxy.rlwy.net"
    tms_port: int = 17159
    tms_token: SecretStr
    fmcsa_web_key: SecretStr
    happyrobot_api_key: SecretStr
    happyrobot_api_base: str = "https://platform.happyrobot.ai/api/v2"
    otp_sender_hook_url: str = ""
    # The OTP Sender trigger's own key (its enhanced security checks x-api-key); not the org key.
    otp_sender_hook_key: SecretStr = SecretStr("")
    otp_secret: SecretStr
    # Channels the OTP Sender can actually deliver on; callers are only offered these.
    otp_channels: CsvList = Field(default_factory=lambda: ["email", "sms"])
    workflow_api_keys: CsvList = Field(default_factory=list)
    admin_api_keys: CsvList = Field(default_factory=list)
    twin_environment: Literal["production", "staging"] = "production"
    qcmobile_base: str = "https://mobile.fmcsa.dot.gov/qc/services"
    census_base: str = "https://data.transportation.gov/resource/az4n-8mr2.json"
    socrata_app_token: str = ""
    senior_rep_roster: CsvList = Field(
        default_factory=lambda: ["Dana Whitfield", "Marcus Lee", "Priya Patel"]
    )
    log_level: str = "INFO"

    @field_validator("workflow_api_keys", "admin_api_keys", "senior_rep_roster", mode="before")
    @classmethod
    def _parse_csv(cls, value: Any) -> list[str]:
        return _split_csv(value)

    @field_validator("otp_channels", mode="before")
    @classmethod
    def _parse_channels(cls, value: Any) -> list[str]:
        channels = [channel.lower() for channel in _split_csv(value)]
        if not channels or not set(channels) <= {"email", "sms"}:
            raise ValueError(f"OTP_CHANNELS must list email and/or sms: {channels}")
        return channels

    def secret_values(self) -> list[str]:
        """Every value that must never appear in logs."""
        secrets = [
            self.tms_token.get_secret_value(),
            self.fmcsa_web_key.get_secret_value(),
            self.happyrobot_api_key.get_secret_value(),
            self.otp_secret.get_secret_value(),
            self.otp_sender_hook_key.get_secret_value(),
            self.socrata_app_token,
        ]
        return secrets + list(self.workflow_api_keys) + list(self.admin_api_keys)
