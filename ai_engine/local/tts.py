import importlib
from pathlib import Path
import sys


class IndicTiny:
    def __init__(self, folder, flow_decoder=None):
        import numpy as np
        import onnxruntime as ort
        self.np = np
        path = Path(folder)
        if not path.is_dir() or not (path/'config.json').is_file():
            raise FileNotFoundError('Indic Tiny TTS assets missing')
        sys.path.insert(0, str(path))
        cls = importlib.import_module('indic_tiny_tts').TinyTTSOnnx
        self.model = cls.from_pretrained(str(path), threads=1)
        self.model.n_timesteps = 4
        if flow_decoder:
            if not Path(flow_decoder).is_file():
                raise FileNotFoundError('Optimized flow decoder missing')
            options = ort.SessionOptions()
            options.intra_op_num_threads = options.inter_op_num_threads = 1
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            self.model.sessions['flow_decoder'] = ort.InferenceSession(
                flow_decoder, sess_options=options, providers=['CPUExecutionProvider'])
        self.rate = int(self.model.sample_rate)
        self.voices = list(self.model.voices)

    def synthesize(self, text, voice='male'):
        if voice not in self.voices:
            raise ValueError('Voice not available in installed model')
        audio = self.model.synthesize(text, voice=voice, speed=1.0, seed=42)
        return (self.np.clip(audio, -1, 1) * 32767).astype('<i2').tobytes(), self.rate
