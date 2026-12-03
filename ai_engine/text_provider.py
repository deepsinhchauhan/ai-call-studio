"""Configurable OpenAI-compatible reasoning, including Groq, with fixed per-call config."""
import json
import urllib.request
from .local.llm import LocalLLM
from .http_client import validate_base_url, public_opener
from .secrets import read_key
from .health import Category, ProviderFailure


class CompatibleLLM(LocalLLM):
    def __init__(self, profile):
        self.profile = profile
        self.base_url = validate_base_url(profile.base_url)
        self.url = self.base_url + '/chat/completions'
        self.model = profile.model
        self.opener = public_opener()
        self.key = read_key(profile.id, profile.base_url)  # freeze a credential snapshot for this call

    def headers(self):
        if not self.key:
            raise ProviderFailure(Category.AUTH)
        return {'Authorization': 'Bearer '+self.key, 'Content-Type': 'application/json'}

    def models(self):
        request = urllib.request.Request(self.base_url+'/models', headers=self.headers())
        with self.opener.open(request, timeout=5) as response:
            data = json.loads(response.read(1024*1024))
        return sorted(row['id'] for row in data.get('data', [])
                      if isinstance(row.get('id'), str) and row.get('active', True))

    async def ready(self):
        self.headers()
        if not self.model:
            raise ProviderFailure(Category.CONFIG)

    def _request(self, messages, stream=False):
        body = json.dumps({'model': self.model, 'messages': messages, 'stream': stream,
                           'max_tokens': 300, 'temperature': .2}).encode()
        request = urllib.request.Request(self.url, data=body, headers=self.headers())
        return self.opener.open(request, timeout=self.timeout)


def selected_profile(settings, profile_id=None):
    name = 'local' if settings.mode == 'local_only' else profile_id or settings.fallback_provider
    return next(p for p in settings.llm_profiles if p.id == name)


def text_provider(settings, profile_id=None):
    profile = selected_profile(settings, profile_id)
    client=LocalLLM(profile.base_url,profile.model) if profile.kind == 'local' else CompatibleLLM(profile)
    client.timeout=settings.llm_timeout
    return client
