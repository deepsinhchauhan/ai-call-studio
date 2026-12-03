import audioop
from pathlib import Path
import re


class IndicLekhan:
    rate = 16000

    def __init__(self, folder):
        import numpy as np
        import sherpa_onnx
        self.np = np
        path = Path(folder)
        names = ['tokens.txt', 'encoder.int8.onnx', 'decoder.int8.onnx', 'joiner-hi.int8.onnx']
        if not all((path / name).is_file() for name in names):
            raise FileNotFoundError('Indic Lekhan INT8 assets missing')
        self.rec = sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=str(path/'tokens.txt'), encoder=str(path/'encoder.int8.onnx'),
            decoder=str(path/'decoder.int8.onnx'), joiner=str(path/'joiner-hi.int8.onnx'),
            num_threads=1, sample_rate=self.rate, feature_dim=80, decoding_method='greedy_search')

    def transcribe(self, pcm):
        audio, _ = audioop.ratecv(pcm, 2, 1, 8000, self.rate, None)
        samples = self.np.frombuffer(audio, dtype='<i2').astype(self.np.float32)/32768
        stream = self.rec.create_stream()
        for i in range(0, len(samples), 1600):
            stream.accept_waveform(self.rate, samples[i:i+1600])
            while self.rec.is_ready(stream):
                self.rec.decode_stream(stream)
        # Reuse the audited short-padding optimization, never one second of padding.
        stream.accept_waveform(self.rate, self.np.zeros(5120, dtype=self.np.float32))
        stream.input_finished()
        while self.rec.is_ready(stream):
            self.rec.decode_stream(stream)
        return re.sub(r'^<?hi>\s*', '', self.rec.get_result(stream)).strip()
