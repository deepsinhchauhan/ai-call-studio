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
        self.id=str(uuid.uuid4()) if legacy else str(original_uuid)
        self.direction={'550e8400-e29b-41d4-a716-446655440000':'incoming','550e8400-e29b-41d4-a716-446655440001':'outgoing'}.get(str(original_uuid),'unknown')
        self.started=time.monotonic(); self.seq=0; self.queue=asyncio.Queue(); self.task=None; self.failed=False
    async def start(self):
        cfg=await request('',{'id':self.id,'direction':self.direction,'controls':True})
        self.task=asyncio.create_task(self.upload())
        return cfg
    def add(self,speaker,text):
        if not text:return
        self.seq+=1
        self.queue.put_nowait({'seq':self.seq,'speaker':speaker,'message':text,'elapsed_ms':int((time.monotonic()-self.started)*1000)})
    async def upload(self):
        while True:
            first=await self.queue.get()
            if first is None:return
            batch=[first]; end=False
            await asyncio.sleep(.15)
            while not self.queue.empty() and len(batch)<100:
                e=self.queue.get_nowait()
                if e is None:end=True;break
                batch.append(e)
            for attempt in range(3):
                try:
                    await request('/'+self.id+'/events',{'events':batch});break
                except Exception as e:
                    if attempt==2:
                        self.failed=True
                        print('Transcript delivery failed:',type(e).__name__,flush=True)
                    else:await asyncio.sleep(.5*(attempt+1))
            if end:return
    async def control(self):
        return await request('/'+self.id+'/control',None)
    async def finish(self,status,hangup_reason='remote_hangup',consent_status='unknown'):
        if self.task is not None:
            self.queue.put_nowait(None)
            try:
                await asyncio.wait_for(self.task,timeout=20)
            except Exception:
                self.failed=True
        try:
            await request('/'+self.id+'/finish',{'status':'error' if self.failed else status,'hangup_reason':hangup_reason,'consent_status':consent_status})
        except Exception as e:
            print('Call finalization failed:',type(e).__name__,flush=True)
