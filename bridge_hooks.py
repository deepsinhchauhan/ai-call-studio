"""Non-blocking event upload for the existing AudioSocket bridge."""
import asyncio, os, json, time, urllib.request, uuid

BASE='http://127.0.0.1:8765/internal/calls'

def _request(path, body):
    req=urllib.request.Request(BASE+path, data=None if body is None else json.dumps(body,ensure_ascii=False).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+os.environ['ENGINE_TOKEN']},method='GET' if body is None else 'POST')
    with urllib.request.urlopen(req,timeout=4) as response: return json.load(response)

async def request(path,body):
    return await asyncio.to_thread(_request,path,body)

class StudioCall:
    def __init__(self, original_uuid):
        legacy=str(original_uuid) in {'550e8400-e29b-41d4-a716-446655440000','550e8400-e29b-41d4-a716-446655440001'}
        if legacy:
            raise ValueError('AudioSocket requires a registered per-call UUID from metadata AGI')
        self.id=str(uuid.UUID(str(original_uuid)))
        self.direction='unknown'
        self.registered=False
        self.started=time.monotonic(); self.seq=0; self.queue=asyncio.Queue(maxsize=2000); self.task=None; self.failed=False
    async def start(self):
        cfg=await request('',{'id':self.id,'direction':self.direction,'controls':True})
        self.registered=True
        self.seq=cfg.get('call',{}).get('last_seq',0)
        self.started-=cfg.get('call',{}).get('elapsed_seconds',0)
        self.task=asyncio.create_task(self.upload())
        return cfg
    def enqueue(self,item):
        try:self.queue.put_nowait(item)
        except asyncio.QueueFull:self.failed=True
    def add(self,speaker,text,**metadata):
        if not text:return
        self.seq+=1
        self.enqueue({'seq':self.seq,'speaker':speaker,'message':text,'elapsed_ms':int((time.monotonic()-self.started)*1000),**metadata})
        return self.seq
    def engine(self,payload):self.enqueue({'_route':'engine','body':payload})
    def delivery(self,seq,status):self.enqueue({'_route':'delivery','body':{'seq':seq,'status':status}})
    def correct(self,seq,message,provider,turn_id):
        self.enqueue({'_route':'correction','body':{'seq':seq,'message':message,'provider':provider,'turn_id':turn_id}})
    async def upload(self):
        pending=None
        while True:
            first=pending if pending is not None else await self.queue.get()
            pending=None
            if first is None:return
            batch=[first]; end=False
            route=first.get('_route','events')
            if route=='events':
                await asyncio.sleep(.15)
                while not self.queue.empty() and len(batch)<100:
                    e=self.queue.get_nowait()
                    if e is None:end=True;break
                    if '_route' in e:pending=e;break
                    batch.append(e)
            for attempt in range(3):
                try:
                    await request('/'+self.id+'/'+route,{'events':batch} if route=='events' else first['body']);break
                except Exception as e:
                    if attempt==2:
                        self.failed=True
                        print('Transcript delivery failed:',type(e).__name__,flush=True)
                    else:await asyncio.sleep(.5*(attempt+1))
            if end:return
    async def control(self):
        return await request('/'+self.id+'/control',None)
    async def finish(self,status,hangup_reason='remote_hangup',consent_status='unknown'):
        # A rejected/uncertain handshake must not finalize somebody else's call.
        if not self.registered:return
        if self.task is not None:
            try:
                await asyncio.wait_for(self.queue.put(None),timeout=1)
                await asyncio.wait_for(self.task,timeout=20)
            except Exception:
                self.failed=True
                self.task.cancel()
                await asyncio.gather(self.task,return_exceptions=True)
        try:
            await request('/'+self.id+'/finish',{'status':'error' if self.failed else status,'hangup_reason':hangup_reason,'consent_status':consent_status,'transcript_delivery_failed':self.failed})
        except Exception as e:
            print('Call finalization failed:',type(e).__name__,flush=True)
