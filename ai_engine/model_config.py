"""Resolve audited model locations without modifying production environment files."""
import json
import os
from pathlib import Path

MANIFEST=Path(__file__).resolve().parent.parent/'models/manifest.json'


def model_environment():
    values={}
    if MANIFEST.exists():
        manifest=json.loads(MANIFEST.read_text(encoding='utf-8'))
        files=[Path(row['path']) for row in manifest['files']]
        stt=next((p.parent for p in files if p.name=='encoder.int8.onnx'),None)
        tts=next((p.parent for p in files if p.name=='config.json'),None)
        flow=next((p for p in files if p.name=='flow_decoder_int8.onnx'),None)
        for key,path in [('LOCAL_PYTHON',Path(manifest['speech_python'])),('LOCAL_STT_PATH',stt),
                         ('LOCAL_TTS_PATH',tts),('LOCAL_FLOW_DECODER_PATH',flow)]:
            if path and path.exists(): values[key]=str(path)
    return {**values,**os.environ}
