"""Lightweight telephone energy VAD with pre-roll and configurable endpointing.

This is deliberately a tunable baseline, not a claim of neural/noise robustness.
"""
import audioop


class VAD:
    def __init__(self, threshold=250, silence_ms=600, min_speech_ms=80, max_seconds=15):
        self.threshold, self.silence_ms, self.minimum = threshold, silence_ms, min_speech_ms
        self.maximum = max_seconds * 16000
        self.reset()

    def reset(self):
        self.buffer = bytearray()
        self.preroll = bytearray()
        self.speech_ms = self.quiet_ms = 0
        self.active = False

    def feed(self, pcm):
        if len(pcm) % 2:
            raise ValueError('PCM16 requires complete samples')
        ms = len(pcm) / 16
        voiced = bool(pcm) and audioop.rms(pcm, 2) >= self.threshold
        started = False
        if not self.active:
            self.preroll.extend(pcm)
            del self.preroll[:-3200]
            self.speech_ms = self.speech_ms + ms if voiced else 0
            if self.speech_ms >= self.minimum:
                self.active, started = True, True
                self.buffer.extend(self.preroll)
                self.preroll.clear()
        else:
            self.buffer.extend(pcm)
        if self.active:
            self.quiet_ms = 0 if voiced else self.quiet_ms + ms
            if self.quiet_ms >= self.silence_ms or len(self.buffer) >= self.maximum:
                result = bytes(self.buffer[:self.maximum])
                self.reset()
                return started, result
        return started, None
