from decimal import Decimal
from functools import lru_cache
import os
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / '.env', extra='ignore', populate_by_name=True,
                                     alias_generator=str.upper, hide_input_in_errors=True)
    app_env: str = 'development'
    database_url: str = Field(default='', repr=False)
    test_database_url: str = Field(default='', repr=False)
    session_secret: SecretStr = Field(default=SecretStr(''), repr=False)
    bootstrap_admin_username: str = 'admin'
    bootstrap_admin_password: SecretStr = Field(default=SecretStr(''), repr=False)
    cookie_secure: bool = False
    cors_origins: str = 'http://localhost:18084,http://127.0.0.1:18084'
    media_root: Path = ROOT / '.local/media'
    ffmpeg_bin: str = 'ffmpeg'
    ffprobe_bin: str = 'ffprobe'
    chinese_font_path: str = ''
    aliyun_api_profile: str = 'token_plan'
    dashscope_api_key: SecretStr = Field(default=SecretStr(''), repr=False)
    dashscope_base_url: str = 'https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1'
    dashscope_native_base_url: str = 'https://token-plan.cn-beijing.maas.aliyuncs.com'
    answer_model: str = 'qwen3.7-plus'
    asr_model: str = 'qwen-audio-3.0-asr-flash'
    cloud_enabled: bool = False
    cloud_bulk_enabled: bool = False
    cloud_daily_limit_credits: Decimal = Decimal('0')
    cloud_max_reserved_credits_per_run: Decimal = Decimal('0')
    cloud_credit_reserve_per_call: Decimal = Decimal('100')
    cloud_max_concurrency: int = 1
    asr_chunk_target_seconds: int = 60
    asr_overlap_ms: int = 500
    job_lease_seconds: int = 60
    job_heartbeat_seconds: int = 20
    video_render_timeout_seconds: int = 300
    tos_access_key: SecretStr = Field(default=SecretStr(''), repr=False)
    tos_secret_key: SecretStr = Field(default=SecretStr(''), repr=False)
    tos_endpoint: str = 'https://tos-cn-beijing.volces.com'
    tos_region: str = 'cn-beijing'
    tos_bucket: str = Field(default='', repr=False)
    tos_prefix: str = 'livestream-clipper/development/'
    material_center_base_url: str = ''
    material_center_service_token: SecretStr = Field(default=SecretStr(''), repr=False)
    delivery_enabled: bool = False

    @model_validator(mode='after')
    def validate_profile(self):
        origin = 'https://token-plan.cn-beijing.maas.aliyuncs.com'
        if self.aliyun_api_profile != 'token_plan':
            raise ValueError('Only the user-selected Token Plan profile is configured')
        for value in [self.dashscope_base_url, self.dashscope_native_base_url]:
            p = urlsplit(value)
            if f'{p.scheme}://{p.netloc}' != origin or p.username or p.query or p.fragment:
                raise ValueError('The selected profile requires its matching service origin')
        if self.dashscope_base_url.rstrip('/') != origin + '/compatible-mode/v1':
            raise ValueError('The chat base requires /compatible-mode/v1')
        if self.dashscope_native_base_url.rstrip('/') != origin:
            raise ValueError('The native base requires the selected origin')
        if min(self.cloud_daily_limit_credits, self.cloud_max_reserved_credits_per_run,
               self.cloud_credit_reserve_per_call) < 0:
            raise ValueError('Internal reservation limits cannot be negative')
        return self

    def validate_runtime(self):
        if not self.database_url or len(self.session_secret.get_secret_value()) < 32:
            raise ValueError('Prepare the independent database and session configuration first')
        if self.app_env == 'production' and not self.cookie_secure:
            raise ValueError('Production requires HTTPS and secure cookies')


@lru_cache
def get_settings():
    return Settings(_env_file=os.getenv('CLIPPER_ENV_FILE', str(ROOT / '.env')))
