"""Bounded farewell playback and conservative opt-in silence tracking."""
import asyncio
import struct
import time


class SilenceTracker:
    def __init__(self, warning=0, hangup=0, now=None):
        if warning < 0 or hangup < 0 or (hangup and not 0 < warning < hangup):
            raise ValueError('Silence warning must be positive and shorter than hangup')
        self.warning, self.hangup = warning, hangup
        self.last_activity = time.monotonic() if now is None else now
        self.warned = False

    def activity(self, now):
        self.last_activity = now
        self.warned = False

    def action(self, now):
        if not self.hangup and not self.warning:
            return None
        elapsed = now - self.last_activity
        if self.hangup and elapsed >= self.hangup:
            return 'hangup'
        if self.warning and elapsed >= self.warning and not self.warned:
            self.warned = True
            return 'warn'
        return None


async def drain_and_terminate(playback, writer, timeout=20, tail=.35, should_terminate=None):
    try:
        await asyncio.wait_for(playback.join(), timeout=timeout)
    except asyncio.TimeoutError:
        pass
    await asyncio.sleep(tail)
    if should_terminate and not should_terminate():
        return
    writer.write(struct.pack('!BH', 0x00, 0))
    await asyncio.wait_for(writer.drain(), timeout=3)
