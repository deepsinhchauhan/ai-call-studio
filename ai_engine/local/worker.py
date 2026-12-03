"""Private stdio speech worker, launched in the existing speech virtualenv.

No listener, downloads, shell execution or credentials in protocol responses.
"""
import base64
from contextlib import redirect_stdout
import json
import os
import sys

os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', OMP_NUM_THREADS='1',
                  OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', NUMEXPR_NUM_THREADS='1')


def main():
    from .stt import IndicLekhan
    from .tts import IndicTiny
    stt = tts = None
    for line in sys.stdin:
        try:
            if len(line) > 800000:
                raise ValueError('Request too large')
            request = json.loads(line)
            with redirect_stdout(sys.stderr):
                if request['op'] == 'load':
                    stt = stt or IndicLekhan(os.environ['LOCAL_STT_PATH'])
                    tts = tts or IndicTiny(os.environ['LOCAL_TTS_PATH'], os.getenv('LOCAL_FLOW_DECODER_PATH'))
                    result = {'ready': True, 'rate': tts.rate, 'voices': tts.voices}
                elif request['op'] == 'stt' and stt:
                    pcm = base64.b64decode(request['audio'], validate=True)
                    if len(pcm) > 240000:
                        raise ValueError('Utterance too long')
                    result = {'text': stt.transcribe(pcm)}
                elif request['op'] == 'tts' and tts:
                    text = request['text']
                    if not isinstance(text, str) or not 0 < len(text) <= 600:
                        raise ValueError('Invalid phrase')
                    pcm, rate = tts.synthesize(text, request.get('voice', 'male'))
                    if len(pcm) > rate * 2 * 45:
                        raise ValueError('Generated audio too long')
                    result = {'audio': base64.b64encode(pcm).decode(), 'rate': rate}
                else:
                    raise ValueError('Unsupported speech operation')
            print(json.dumps(result, ensure_ascii=False), flush=True)
        except Exception as exc:
            print(json.dumps({'error': type(exc).__name__}), flush=True)


if __name__ == '__main__':
    main()
