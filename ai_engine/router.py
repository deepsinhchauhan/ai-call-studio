"""One call, one provider at a time; transport and clock survive every handover."""
import asyncio
from contextlib import suppress
import time
from .base import Event
from .conversation import RecentAudio
from .health import Category, Health, ProviderFailure, normalize
from .local.vad import VAD
from .metrics import distribution


class EngineRouter:
    def __init__(self, settings, state, factories, health, sink):
        self.settings, self.state = settings, state
        self.factories, self.health, self.sink = factories, health, sink
        self.provider = None
        self.epoch = 0
        self.input = asyncio.Queue(maxsize=100)
        self.overload = asyncio.Event()
        self.recent = RecentAudio(settings.recent_audio_seconds)
        self.endpoint = VAD(settings.vad_rms, settings.vad_silence_ms, settings.vad_min_speech_ms)
        self.last_endpoint = 0
        self.acknowledged_endpoint = 0
        self.pending_ack = False
        self.closed = False
        self.metrics = {}
        self.revision = 0
        self.reason = None
        self.endpoint_at = None
        self.handover_at = None
        self.audio_turns = set()
        self.awaiting_endpoint = False
        self.audio_before_endpoint = False
        self.fault = asyncio.Event()
        self.fault_category = None
        self.initial_failure = None

    def inject_failure(self,category):
        if self.state.provider!='gemini' or self.state.hangup:return False
        self.fault_category=Category(category)
        self.fault.set()
        return True

    def receive_audio(self, pcm):
        if self.closed or self.state.hangup:
            return
        self.recent.add(pcm)
        started, utterance = self.endpoint.feed(pcm)
        if started:
            self.awaiting_endpoint=True
            self.audio_before_endpoint=False
            self.endpoint_at=None
        if utterance:
            self.last_endpoint = self.recent.sequence
            self.endpoint_at = None if self.audio_before_endpoint else time.perf_counter()
            self.awaiting_endpoint=False
            if self.pending_ack:
                self.recent.acknowledge(self.last_endpoint)
                self.acknowledged_endpoint=self.last_endpoint
                self.pending_ack=False
        if self.input.full():
            self.input.get_nowait()
            if self.provider:
                self.overload.set()
        self.input.put_nowait(pcm)

    async def publish(self, status='active'):
        self.revision += 1
        await self.sink(Event('engine', data={
            'revision': self.revision, 'engine_mode': self.settings.mode,
            'engine_config': self.settings.model_dump(),
            'initial_provider': self.state.initial_provider,
            'final_provider': self.state.provider, 'engine_status': status,
            'failover_reason': self.reason, 'provider_switches': self.state.switches,
            'engine_metrics': {key:distribution(values) for key,values in self.metrics.items()}, 'engine_health': self.health.snapshot()}))

    async def close_provider(self):
        provider, self.provider = self.provider, None
        if provider:
            with suppress(Exception):
                await asyncio.wait_for(provider.close(), 4)

    async def activate(self, name, factory):
        provider = factory()
        self.health.providers.setdefault(name, Health())
        start = time.perf_counter()
        try:
            await asyncio.wait_for(provider.open(self.state), self.settings.connect_timeout if name == 'gemini' else self.settings.local_init_timeout)
        except BaseException:
            with suppress(Exception):
                await asyncio.wait_for(provider.close(), 4)
            raise
        self.provider = provider
        self.epoch += 1
        previous = self.state.provider
        self.state.provider = name
        self.state.initial_provider = self.state.initial_provider or name
        if previous and previous != name:
            self.state.switches.append({'from': previous, 'to': name, 'reason': self.reason,
                                        'elapsed_ms': round((time.monotonic()-self.state.started)*1000)})
        self.metrics.setdefault(name+'_connect_ms', []).append((time.perf_counter()-start)*1000)
        if name=='gemini':self.health.success(name)
        else:self.health.providers[name].status='INITIALIZING'
        self.overload.clear()
        self.fault.clear()
        await self.publish()
        # Snapshot and drain atomically before yielding; newly arriving input then queues once.
        replay = self.recent.snapshot()
        while not self.input.empty():
            self.input.get_nowait()
        try:
            for offset in range(0, len(replay), 320):
                await asyncio.wait_for(provider.send_audio(replay[offset:offset+320]), 2)
        except BaseException:
            await self.close_provider()
            raise

    async def feed(self, provider):
        while True:
            pcm = await self.input.get()
            if self.state.hangup: continue
            await asyncio.wait_for(provider.send_audio(pcm), 2)

    async def observe(self, provider):
        async for event in provider.events():
            if self.closed:
                return
            event.data['provider'] = self.state.provider
            event.data['epoch'] = self.epoch
            if event.kind == 'transcript':
                turn = None
                if event.speaker=='caller' and event.data.get('replace_partial'):
                    turn=next((t for t in reversed(self.state.history) if t.speaker=='caller' and t.delivery=='partial'),None)
                    if turn:
                        event.data['replace_seq']=turn.seq
                        turn.text,turn.provider,turn.turn,turn.delivery=event.text,self.state.provider,event.turn,'captured'
                if turn is None:
                    turn = self.state.add(event, self.state.provider)
                if not turn:
                    continue
                if event.speaker == 'caller' and not event.data.get('incomplete'):
                    if self.last_endpoint>self.acknowledged_endpoint:
                        self.recent.acknowledge(self.last_endpoint)
                        self.acknowledged_endpoint=self.last_endpoint
                    else:
                        self.pending_ack=True
                await self.sink(event)
            elif event.kind == 'consent':
                # Refusal is sticky across all providers.
                if self.state.consent != 'refused':
                    self.state.consent = event.text
                if self.state.consent == 'refused':
                    self.state.hangup = 'consent_refused'
                    await self.sink(Event('end_call', data={'reason': 'consent_refused'}))
            elif event.kind == 'end_call':
                if not self.state.hangup:
                    self.state.hangup = event.data['reason']
                self.state.objective_complete = self.state.hangup == 'objective_complete'
                if self.state.hangup == 'consent_refused':
                    self.state.consent = 'refused'
                await self.sink(event)
            elif event.kind == 'metric':
                for key, value in event.data.items():
                    if key not in {'provider', 'epoch'} and isinstance(value, (int, float)):
                        self.metrics[key] = (self.metrics.get(key, [])+[value])[-100:]
            else:
                if event.kind=='audio' and event.audio:
                    key=(self.state.provider,event.turn)
                    if key not in self.audio_turns:
                        self.audio_turns.add(key)
                        first_inference=self.health.providers[self.state.provider].status!='HEALTHY'
                        latency=None
                        if self.awaiting_endpoint:self.audio_before_endpoint=True
                        if self.endpoint_at:
                            latency=(time.perf_counter()-self.endpoint_at)*1000
                            self.metrics.setdefault(self.state.provider+'_first_audio_ms',[]).append(latency)
                            self.endpoint_at=None
                        if self.handover_at:
                            self.metrics.setdefault('failover_to_first_audio_ms',[]).append((time.perf_counter()-self.handover_at)*1000)
                            self.handover_at=None
                        self.health.success(self.state.provider,latency)
                        if first_inference:await self.publish()
                await self.sink(event)
        if not self.closed:
            raise ProviderFailure(Category.CLOSED)

    async def serve_provider(self):
        provider = self.provider
        tasks = [asyncio.create_task(self.feed(provider)), asyncio.create_task(self.observe(provider)),
                 asyncio.create_task(self.overload.wait()),asyncio.create_task(self.fault.wait())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if tasks[3] in done:raise ProviderFailure(self.fault_category,injected=True)
            for task in done:
                task.result()
            if tasks[2] in done:
                raise ProviderFailure(Category.TIMEOUT)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def run(self):
        attempted = set()
        mode = self.settings.mode
        candidates = self.factories if mode == 'auto' else [p for p in self.factories
                      if (p[0] == 'gemini') == (mode == 'gemini_only')]
        if mode == 'local_only':
            candidates = [p for p in candidates if p[0] == 'local']
        try:
            for name, factory in candidates:
                if self.closed or self.state.hangup:
                    break
                self.health.providers.setdefault(name, Health())
                if name in attempted or not self.health.eligible(name):
                    self.reason = self.health.providers[name].category or 'circuit_open'
                    continue
                attempted.add(name)
                attempts = self.settings.retries+1 if name == 'gemini' else 1
                connected = False
                for attempt in range(attempts):
                    try:
                        if name=='gemini' and self.initial_failure:
                            category=self.initial_failure;self.initial_failure=None
                            raise ProviderFailure(category,injected=True)
                        await self.activate(name, factory)
                        connected = True
                        break
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        error = normalize(exc)
                        self.reason = ('test_' if error.injected else '')+error.category.value
                        if error.injected:break
                        retry = error.category in {Category.TIMEOUT, Category.SERVER, Category.NETWORK, Category.CLOSED}
                        if not retry or attempt == attempts-1 or error.retry_after>2:
                            self.health.failure(name, error, self.settings.circuit_cooldown)
                            break
                        await asyncio.sleep(max(self.settings.retry_delay, min(error.retry_after, 2)))
                if connected:
                    try:
                        await self.serve_provider()
                        return
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        error = normalize(exc)
                        self.reason = ('test_' if error.injected else '')+error.category.value
                        if not error.injected:self.health.failure(name, error, self.settings.circuit_cooldown)
                failure_at = time.perf_counter()
                self.handover_at = failure_at
                await self.sink(Event('interrupted'))
                await self.close_provider()
                self.metrics.setdefault('provider_stop_ms', []).append((time.perf_counter()-failure_at)*1000)
                await self.publish('transitioning')
                # Never resurrect an ending/refused call by starting another provider.
                if self.state.hangup:
                    return
            if not self.closed:
                await self.publish('unavailable')
                await self.sink(Event('unavailable', text=self.reason or 'no_provider_ready'))
        finally:
            await self.close_provider()
            for name in attempted:
                self.health.providers[name].trial=False

    async def instruct(self, text):
        if self.provider:
            await self.provider.instruct(text)

    async def close(self):
        self.closed = True
        self.recent.clear()
        while not self.input.empty():
            self.input.get_nowait()
        await self.close_provider()
