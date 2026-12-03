"""Bounded state independent of any live provider session."""
from collections import deque
from dataclasses import dataclass, field
import json
import time


@dataclass
class Turn:
    speaker: str
    text: str
    provider: str
    turn: str
    delivery: str = 'captured'
    seq: int | None = None


@dataclass
class Conversation:
    call_id: str
    instructions: str
    greeting: str
    language: str = 'Automatic'
    objective: str = ''
    direction: str = 'unknown'
    caller_number: str | None = None
    contact_name: str | None = None
    telephony_id: str | None = None
    started_at: str | None = None
    started: float = field(default_factory=time.monotonic)
    maximum: float = 300
    greeting_started: bool = False
    consent: str = 'unknown'
    provider: str | None = None
    initial_provider: str | None = None
    pending_action: str = ''
    objective_complete: bool = False
    hangup: str | None = None
    collected: dict = field(default_factory=dict)
    pending_questions: list = field(default_factory=list)
    history: deque = field(default_factory=lambda: deque(maxlen=120))
    switches: list = field(default_factory=list)
    seen: set = field(default_factory=set)

    @property
    def remaining(self):
        return max(0, self.maximum - (time.monotonic() - self.started))

    def add(self, event, provider):
        key = (provider, event.turn, event.speaker)
        if key in self.seen or not event.text.strip():
            return None
        if len(self.seen) >= 1000:
            # Five-minute calls are bounded; fail closed rather than lose deduplication.
            raise ValueError('Conversation event limit exceeded')
        self.seen.add(key)
        turn = Turn(event.speaker, event.text.strip(), provider, event.turn,
                    'generated' if event.speaker == 'agent' else 'partial' if event.data.get('incomplete') else 'captured')
        self.history.append(turn)
        return turn

    def context(self, budget=10000):
        selected, used = [], 0
        for t in reversed(self.history):
            row = {'speaker': t.speaker, 'text': t.text, 'delivery': t.delivery}
            size = len(json.dumps(row, ensure_ascii=False))
            if used + size > budget:
                break
            selected.append(row)
            used += size
        return {'instructions': self.instructions, 'objective': self.objective,
                'language': self.language, 'consent': self.consent,
                'greeting_already_started': self.greeting_started,
                'remaining_seconds': round(self.remaining),
                'collected': self.collected, 'pending_questions': self.pending_questions,
                'pending_action': self.pending_action, 'objective_complete': self.objective_complete,
                'history': list(reversed(selected))}


class RecentAudio:
    """Only unconfirmed audio; bounded by bytes, not by frame count."""
    def __init__(self, seconds=6):
        self.limit = int(seconds * 16000)
        self.frames = deque()
        self.size = 0
        self.sequence = 0

    def add(self, pcm):
        self.sequence += 1
        self.frames.append((self.sequence, pcm))
        self.size += len(pcm)
        while self.size > self.limit and self.frames:
            _, old = self.frames.popleft()
            self.size -= len(old)

    def acknowledge(self, through):
        while self.frames and self.frames[0][0] <= through:
            _, pcm = self.frames.popleft()
            self.size -= len(pcm)

    def snapshot(self):
        return b''.join(pcm for _, pcm in self.frames)

    def clear(self):
        self.frames.clear()
        self.size = 0
