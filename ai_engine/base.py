from dataclasses import dataclass, field
from typing import AsyncIterator, Protocol


@dataclass
class Event:
    kind: str
    text: str = ''
    audio: bytes = b''
    rate: int = 8000
    speaker: str = ''
    turn: str = ''
    data: dict = field(default_factory=dict)


class Provider(Protocol):
    name: str
    async def open(self, state): ...
    async def send_audio(self, pcm: bytes): ...  # always 8 kHz PCM16 mono
    def events(self) -> AsyncIterator[Event]: ...
    async def instruct(self, text: str): ...
    async def close(self): ...
