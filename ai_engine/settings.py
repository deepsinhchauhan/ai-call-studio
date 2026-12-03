"""Public non-secret preferences. Paths and credentials remain server-side."""
import os
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from typing import Literal


def configured_models():
    import json
    from .secrets import secret_path
    models={'gemini-3.8-live'}
    models.update(x.strip() for x in os.getenv('GEMINI_LIVE_MODELS','').split(',') if x.strip())
    path=secret_path().parent/'gemini-live-models.json'
    if path.exists():
        models.update(json.loads(path.read_text(encoding='utf-8')))
    return tuple(sorted(models))


def configured_summary_models():
    import json
    from .secrets import secret_path
    models=set(configured_models())
    models.update(x.strip() for x in os.getenv('GEMINI_SUMMARY_MODELS','').split(',') if x.strip())
    if os.getenv('SUMMARY_MODEL'):models.add(os.environ['SUMMARY_MODEL'])
    path=secret_path().parent/'gemini-summary-models.json'
    if path.exists():models.update(json.loads(path.read_text(encoding='utf-8')))
    return tuple(sorted(models))


def default_summary_model():
    return os.getenv('SUMMARY_MODEL','gemini-3.8-live')


class LLMProfile(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^[a-z][a-z0-9_]{0,39}$')
    name: str = Field(min_length=1, max_length=80)
    kind: Literal['openai_compatible', 'local'] = 'openai_compatible'
    base_url: str = Field(default='https://api.groq.com/openai/v1', max_length=400)
    model: str = Field(default='', max_length=200, pattern=r'^[a-zA-Z0-9_./:-]*$')

    @model_validator(mode='after')
    def endpoint(self):
        from .http_client import validate_base_url
        if self.id=='local' and self.kind!='local':
            raise ValueError('The local profile must use the self-hosted adapter')
        if self.kind == 'local':
            if self.id != 'local':
                raise ValueError('The local profile must have id local')
            if self.base_url:
                from .local.llm import local_url
                local_url(self.base_url.rstrip('/')+'/chat/completions')
        else:
            validate_base_url(self.base_url)
        return self


class EngineSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mode: Literal['auto', 'gemini_only', 'pipeline_only', 'local_only'] = 'auto'
    gemini_model: str = Field(default='gemini-3.8-live',max_length=200,pattern=r'^gemini-[a-zA-Z0-9_.-]+$')
    fallback_provider: str = 'groq'
    secondary_provider: str | None = None
    llm_profiles: list[LLMProfile] = Field(default_factory=lambda: [
        LLMProfile(id='groq', name='Groq'),
        LLMProfile(id='local', name='Self-hosted LLM', kind='local', base_url='')], max_length=10)
    local_llm: Literal['configured'] = 'configured'
    local_stt: Literal['indic_lekhan_int8'] = 'indic_lekhan_int8'
    local_voice: Literal['male', 'female'] = 'male'
    retries: int = Field(default=1, ge=0, le=2)
    connect_timeout: float = Field(default=8, ge=1, le=20)
    retry_delay: float = Field(default=.3, ge=0, le=3)
    circuit_cooldown: float = Field(default=60, ge=10, le=3600)
    local_init_timeout: float = Field(default=40, ge=3, le=60)
    llm_timeout: float = Field(default=15, ge=2, le=30)
    max_call_seconds: int = Field(default=300, ge=15, le=300)
    farewell_timeout: float = Field(default=15, ge=1, le=15)
    playback_drain_timeout: float = Field(default=20, ge=1, le=20)
    recent_audio_seconds: int = Field(default=6, ge=2, le=10)
    silence_warning_seconds: int = Field(default_factory=lambda:int(os.getenv('SILENCE_WARNING_SECONDS','0')), ge=0, le=240)
    silence_hangup_seconds: int = Field(default_factory=lambda:int(os.getenv('SILENCE_HANGUP_SECONDS','0')), ge=0, le=300)
    require_pre_ai_consent: bool = False
    summary_mode: Literal['auto','call_pipeline','local_only','disabled'] = 'auto'
    summary_gemini_model: str = Field(default_factory=default_summary_model,max_length=200,pattern=r'^gemini-[a-zA-Z0-9_.-]+$')
    warm_local: bool = False
    vad_rms: int = Field(default_factory=lambda:int(os.getenv('SILENCE_RMS_THRESHOLD','250')), ge=20, le=5000)
    vad_silence_ms: int = Field(default=600, ge=200, le=2000)
    vad_min_speech_ms: int = Field(default=80, ge=40, le=500)

    @model_validator(mode='after')
    def profile_selection(self):
        ids = [p.id for p in self.llm_profiles]
        if len(set(ids)) != len(ids) or 'local' not in ids or 'gemini' in ids:
            raise ValueError('Profiles need unique IDs and a local entry')
        if self.fallback_provider not in ids or (self.secondary_provider and self.secondary_provider not in ids):
            raise ValueError('Selected fallback profile does not exist')
        if self.secondary_provider == self.fallback_provider:
            raise ValueError('Choose a different secondary profile (another model can have its own profile)')
        if self.silence_hangup_seconds and not 0 < self.silence_warning_seconds < self.silence_hangup_seconds:
            raise ValueError('Silence warning must be positive and shorter than silence hangup')
        return self
