"""Shared AudioSocket lifecycle, playback, consent option and termination."""
import asyncio
import audioop
from contextlib import suppress
from pathlib import Path
import os
import struct
import time
import uuid
import wave
from bridge_control import SilenceTracker, drain_and_terminate
from .conversation import Conversation
from .gemini_live import GeminiLive
from .local_pipeline import LocalPipeline
from .router import EngineRouter
from .settings import EngineSettings

ASSETS = Path(__file__).resolve().parent.parent/'assets/announcements'


class CallSession:
    def __init__(self, reader, writer, studio_factory, speech, health, client_factory):
        self.reader, self.writer = reader, writer
        self.studio_factory, self.speech, self.health = studio_factory, speech, health
        self.client_factory = client_factory
        self.studio = self.router = self.state = None
        self.settings = EngineSettings()
        # Thirty seconds is still < 0.5 MB of telephone PCM; normal short turns fit
        # without blocking native Gemini interruption messages behind playback.
        self.playback = asyncio.Queue(maxsize=1500)
        self.buffer = bytearray()
        self.rate_state = None
        self.play_generation = 0
        self.end_requested = asyncio.Event()
        self.farewell_complete = asyncio.Event()
        self.finished = asyncio.Event()
        self.keypad = asyncio.Queue(maxsize=4)
        self.call_status = 'ended'
        self.reason = 'remote_hangup'
        self.termination_sent = False
        self.audio_ready = {}
        self.played_turns = set()
        self.transition_played = False
        self.accept_audio = False
        self.silence = SilenceTracker()

    def delivery(self, turn, status):
        if turn.delivery != 'generated': return
        turn.delivery = status
        if turn.seq and hasattr(self.studio,'delivery'): self.studio.delivery(turn.seq,status)

    def clear_playback(self):
        self.play_generation += 1
        self.buffer.clear(); self.rate_state = None
        while not self.playback.empty():
            self.playback.get_nowait(); self.playback.task_done()
        if self.state:
            for turn in self.state.history:
                if turn.speaker == 'agent': self.delivery(turn,'interrupted')

    async def enqueue(self, frame, turn='', provider=''):
        await self.playback.put((self.play_generation,frame,turn,provider))

    async def asset(self,name):
        with wave.open(str(ASSETS/(name+'.wav')),'rb') as audio:
            if (audio.getframerate(),audio.getnchannels(),audio.getsampwidth()) != (8000,1,2):
                raise ValueError('Announcement must use telephone PCM')
            pcm=audio.readframes(8000*30)
        for offset in range(0,len(pcm),320):
            await self.enqueue(pcm[offset:offset+320].ljust(320,b'\x00'))

    async def event(self,event):
        if event.kind == 'engine':
            if hasattr(self.studio,'engine'): self.studio.engine(event.data)
            if event.data['engine_status']=='transitioning' and not self.transition_played and not self.state.hangup:
                self.transition_played=True
                with suppress(OSError,ValueError):await self.asset('transition')
        elif event.kind == 'transcript':
            metadata={'provider':event.data['provider'],'turn_id':event.turn,
                      'delivery_status':'generated' if event.speaker=='agent' else 'partial' if event.data.get('incomplete') else 'captured'}
            if event.data.get('replace_seq') and hasattr(self.studio,'correct'):
                seq=event.data['replace_seq']; self.studio.correct(seq,event.text,metadata['provider'],event.turn)
            else: seq=self.studio.add(event.speaker,event.text,**metadata)
            turn=next(t for t in reversed(self.state.history) if t.provider==metadata['provider'] and t.turn==event.turn); turn.seq=seq
            if event.data.get('incomplete'): self.delivery(turn,'interrupted')
        elif event.kind == 'audio':
            self.audio_ready.setdefault((event.data.get('provider',''),event.turn),time.perf_counter())
            if event.rate < 8000 or event.rate > 48000 or len(event.audio)%2:
                raise ValueError('Invalid provider PCM')
            pcm,self.rate_state=audioop.ratecv(event.audio,2,1,event.rate,8000,self.rate_state)
            self.buffer.extend(pcm)
            while len(self.buffer)>=320:
                frame=bytes(self.buffer[:320]); del self.buffer[:320]
                await self.enqueue(frame,event.turn,event.data.get('provider',''))
        elif event.kind == 'turn_complete':
            if self.buffer:
                await self.enqueue(bytes(self.buffer).ljust(320,b'\x00'),event.turn,event.data.get('provider',''))
            self.buffer.clear(); self.rate_state=None
            await self.enqueue(None,event.turn,event.data.get('provider',''))
        elif event.kind == 'interrupted': self.clear_playback()
        elif event.kind == 'end_call':
            self.reason=self.state.hangup or event.data['reason']; self.end_requested.set()
        elif event.kind == 'unavailable':
            self.clear_playback()
            self.reason=event.text if event.text in {'connection_failed','invalid_credentials','quota_exhausted','rate_limited','timeout','service_unavailable'} else 'providers_unavailable'
            self.call_status='error'; self.state.hangup=self.reason
            with suppress(OSError,ValueError):await self.asset('unavailable')
            self.end_requested.set(); self.farewell_complete.set()

    async def receive_phone(self):
        while True:
            header=await self.reader.readexactly(3)
            kind,length=struct.unpack('!BH',header)
            if length>16000: raise ValueError('Oversized AudioSocket packet')
            payload=await self.reader.readexactly(length)
            if kind in (0x00,0xff): return
            if kind==0x03 and payload in (b'1',b'2') and not self.keypad.full(): self.keypad.put_nowait(payload)
            if kind!=0x10 or self.end_requested.is_set() or not self.accept_audio: continue
            if len(payload)%2: raise ValueError('Invalid PCM frame')
            if payload and audioop.rms(payload,2)>self.settings.vad_rms:
                self.silence.activity(time.monotonic())
            for offset in range(0,len(payload),320): self.router.receive_audio(payload[offset:offset+320])

    async def send_phone(self):
        while True:
            generation,frame,turn_id,provider=await self.playback.get()
            try:
                if generation!=self.play_generation: continue
                if frame is None:
                    for turn in self.state.history:
                        if turn.turn==turn_id and turn.provider==provider: self.delivery(turn,'transmitted')
                    if self.end_requested.is_set(): self.farewell_complete.set()
                    continue
                self.writer.write(struct.pack('!BH',0x10,320)+frame)
                await asyncio.wait_for(self.writer.drain(),2)
                if provider:
                    self.state.greeting_started=True
                    key=(provider,turn_id)
                    if key not in self.played_turns and key in self.audio_ready and self.router:
                        self.played_turns.add(key)
                        self.router.metrics.setdefault(provider+'_playback_queue_ms',[]).append((time.perf_counter()-self.audio_ready[key])*1000)
                self.silence.last_activity=time.monotonic()
                await asyncio.sleep(.02)
            finally: self.playback.task_done()

    async def finish_on_request(self):
        await self.end_requested.wait()
        try: await asyncio.wait_for(self.farewell_complete.wait(),min(self.settings.farewell_timeout,self.state.remaining))
        except asyncio.TimeoutError: pass
        await drain_and_terminate(self.playback,self.writer,timeout=min(self.settings.playback_drain_timeout,self.state.remaining),tail=min(.35,self.state.remaining),should_terminate=self.claim_termination)
        self.finished.set()

    def claim_termination(self):
        if self.termination_sent:return False
        self.termination_sent=True
        return True

    async def control(self):
        while True:
            await asyncio.sleep(1)
            if self.end_requested.is_set(): continue
            try: command=await self.studio.control()
            except Exception: command={}
            if command.get('engine_fault'):
                self.router.inject_failure(command['engine_fault'])
            action=self.silence.action(time.monotonic())
            if command.get('hangup_requested') or action=='hangup':
                self.reason='dashboard_requested' if command.get('hangup_requested') else 'silence_timeout'
                self.state.hangup=self.reason; self.end_requested.set()
                try:
                    await asyncio.wait_for(self.router.instruct('The call is ending. Give one short farewell and request end_call. Do not ask questions.'),2)
                except Exception: self.farewell_complete.set()
            elif action=='warn':
                with suppress(Exception):
                    await asyncio.wait_for(self.router.instruct('Ask once if the caller is still there. Do not end for this pause.'),2)

    async def deadline(self):
        await asyncio.sleep(self.state.remaining)
        self.reason='max_duration'; self.state.hangup=self.reason
        self.clear_playback()
        if self.claim_termination():
            self.writer.write(b'\x00\x00\x00')
            await asyncio.wait_for(self.writer.drain(),1)

    async def run_engine(self):
        if self.settings.require_pre_ai_consent or os.getenv('REQUIRE_PRE_AI_CONSENT','0')=='1':
            if os.getenv('AUDIOSOCKET_DTMF_VERIFIED','0')!='1':raise ValueError('AudioSocket DTMF is not verified')
            await self.asset('consent')
            try: choice=await asyncio.wait_for(self.keypad.get(),20)
            except asyncio.TimeoutError: choice=b'2'
            self.clear_playback()
            if choice!=b'1':
                self.state.consent='refused'; self.reason='consent_refused'; self.state.hangup=self.reason
                self.end_requested.set(); self.farewell_complete.set()
                await self.finished.wait(); return
            self.state.consent='granted'; self.state.greeting_started=True
        self.accept_audio=True
        await self.router.run()
        if self.state.hangup:
            self.end_requested.set(); self.farewell_complete.set()
        await self.finished.wait()

    async def run(self):
        tasks=[]
        try:
            header=await asyncio.wait_for(self.reader.readexactly(3),5)
            kind,length=struct.unpack('!BH',header)
            if kind!=1 or length!=16: raise ValueError('Invalid AudioSocket handshake')
            call_id=uuid.UUID(bytes=await asyncio.wait_for(self.reader.readexactly(16),5))
            self.studio=self.studio_factory(call_id); cfg=await self.studio.start(); meta=cfg.get('call',{})
            self.state=Conversation(self.studio.id,cfg['system_instruction'],cfg['greeting'],cfg['language'],
                objective=meta.get('objective',''),direction=meta.get('direction','unknown'),
                caller_number=meta.get('caller_number'),contact_name=meta.get('contact_name'),
                telephony_id=meta.get('telephony_id'),started_at=meta.get('started_at'))
            self.state.started-=meta.get('elapsed_seconds',0)
            settings=EngineSettings.model_validate(cfg.get('engine',{}))
            self.settings=settings
            self.state.maximum=settings.max_call_seconds
            self.silence=SilenceTracker(settings.silence_warning_seconds,settings.silence_hangup_seconds)
            factories=[('gemini',lambda:GeminiLive(settings,self.client_factory))]
            import hashlib
            from .secrets import read_key
            self.health.configure('gemini',hashlib.sha256((settings.gemini_model+read_key('gemini','https://generativelanguage.googleapis.com')).encode()).hexdigest())
            ids=['local'] if settings.mode=='local_only' else [settings.fallback_provider,settings.secondary_provider]
            for profile_id in dict.fromkeys(p for p in ids if p):
                profile=next(p for p in settings.llm_profiles if p.id==profile_id)
                name='local' if profile.kind=='local' else 'pipeline_'+profile.id
                self.health.configure(name,hashlib.sha256((profile.base_url+profile.model+read_key(profile.id,profile.base_url)).encode()).hexdigest())
                factories.append((name,lambda pid=profile_id:LocalPipeline(settings,self.speech,profile_id=pid)))
            self.router=EngineRouter(settings,self.state,factories,self.health,self.event)
            self.router.initial_failure=meta.get('engine_fault')
            tasks=[asyncio.create_task(fn()) for fn in (self.receive_phone,self.send_phone,self.finish_on_request,self.control,self.deadline,self.run_engine)]
            done,_=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            for task in done: task.result()
        except (asyncio.IncompleteReadError,ConnectionError): pass
        except Exception as exc:
            self.call_status='error'; self.reason='bridge_error'
            print('Call session failed:',type(exc).__name__,flush=True)
        finally:
            self.accept_audio=False
            for task in tasks: task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            if self.router:
                await self.router.close()
                with suppress(Exception): await self.router.publish('ended')
            if self.state:
                if self.settings.warm_local:
                    await self.speech.cancel_pending()
                else:
                    await self.speech.close()
            self.clear_playback(); self.writer.close()
            with suppress(ConnectionError): await self.writer.wait_closed()
            if self.studio: await self.studio.finish(self.call_status,self.reason,self.state.consent if self.state else 'unknown')
