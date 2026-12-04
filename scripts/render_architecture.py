"""Generate the README's self-contained SVG architecture illustrations.

Run from the repository root: python scripts/render_architecture.py
Only documentation assets are written; no services or dependencies are needed.
"""
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / 'docs' / 'diagrams'


def canvas(title, description, height):
    return [f'''<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{height}" viewBox="0 0 1000 {height}" role="img" aria-labelledby="title description">
<title id="title">{escape(title)}</title>
<desc id="description">{escape(description)}</desc>
<defs><marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M1 1 L8 5 L1 9" fill="none" stroke="#92a1af" stroke-width="1.5"/></marker></defs>
<style>text{{font-family:Arial,Helvetica,sans-serif;fill:#f0f4f8;text-anchor:middle}}.muted{{fill:#b8c3ce}}.label{{font-size:13px;font-weight:700;letter-spacing:1.3px}}.primary{{fill:#86dfc8}}.pipeline{{fill:#d1c3ee}}.line{{fill:none;stroke:#92a1af;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}}</style>
<rect width="1000" height="{height}" rx="20" fill="#12171d"/>
''']


def panel(parts, x, y, width, height, accent=False):
    border = '#807194' if accent == 'pipeline' else '#557e78' if accent else '#37434f'
    parts.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="14" fill="#1b222b" stroke="{border}"/>')


def text(parts, x, y, value, size=20, weight=400, css=''):
    parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" class="{css}">{escape(value)}</text>')


def arrow(parts, x1, y1, x2, y2):
    parts.append(f'<path class="line" d="M{x1} {y1} L{x2} {y2}" marker-end="url(#arrow)"/>')


def write(name, parts):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / name).write_bytes(('\n'.join(parts) + '\n</svg>\n').encode('utf-8'))


def current():
    parts = canvas('AI Call Studio: implemented call architecture', 'One registered AudioSocket session connects to CallSession and EngineRouter. Auto mode prefers Gemini Live, then local Indic speech recognition and synthesis around a configured LLM provider such as Groq. Both paths report to FastAPI, MySQL and the dashboard. Post-call summaries use a separate policy; a self-hosted LLM is an optional reasoning profile.', 1048)
    text(parts, 500, 52, 'Current call architecture', 30, 700)
    text(parts, 500, 84, 'Gemini Live primary · configurable LLM-provider fallback', 18, css='muted')
    panel(parts, 32, 118, 936, 94)
    text(parts, 500, 156, 'Incoming / Outgoing Cellular Call', 23, 600)
    text(parts, 500, 187, 'Voice SIP Agent → Asterisk → AudioSocket', 20, css='muted')
    arrow(parts, 500, 223, 500, 241)
    panel(parts, 32, 254, 936, 102)
    text(parts, 500, 294, 'CallSession + EngineRouter', 25, 700)
    text(parts, 500, 328, 'Health checks · retries · failover · shared call context', 19, css='muted')
    parts.append('<path class="line" d="M500 368 V390 M260 390 H740"/>')
    arrow(parts, 260, 390, 260, 408)
    arrow(parts, 740, 390, 740, 408)
    panel(parts, 32, 420, 456, 228, accent=True)
    text(parts, 260, 454, 'PRIMARY IN AUTO MODE', css='label primary')
    text(parts, 260, 495, 'Gemini 3.8 Live', 27, 700)
    text(parts, 260, 532, 'Native speech-to-speech', 20, css='muted')
    text(parts, 260, 567, 'Audio · transcription · call tools', 18, css='muted')
    text(parts, 260, 614, 'Selected Live model and Gemini credential', 16, css='muted')
    panel(parts, 512, 420, 456, 228, accent='pipeline')
    text(parts, 740, 454, 'LLM PROVIDER PIPELINE', css='label pipeline')
    text(parts, 740, 495, 'Local speech + LLM API', 26, 700)
    text(parts, 740, 532, 'Indic Lekhan STT → selected LLM', 20, css='muted')
    text(parts, 740, 567, 'Groq / compatible API → Indic Tiny TTS', 18, css='muted')
    text(parts, 740, 614, 'First fallback + optional second profile', 16, css='muted')
    parts.append('<path class="line" d="M260 660 V684 H740 V660"/>')
    arrow(parts, 500, 684, 500, 706)
    panel(parts, 32, 718, 936, 124)
    text(parts, 500, 760, 'Unified AI Call Studio', 27, 700)
    text(parts, 500, 796, 'FastAPI · MySQL · dashboard', 20, css='muted')
    text(parts, 500, 825, 'Call IDs · transcripts · provider history · metrics · controls', 18, css='muted')
    arrow(parts, 500, 854, 500, 880)
    panel(parts, 32, 892, 936, 100)
    text(parts, 500, 933, 'Separate post-call summary routing', 23, 600)
    text(parts, 500, 968, 'Selected Gemini summary model → configured LLM fallback', 19, css='muted')
    text(parts, 500, 1023, 'Local-only mode uses a self-hosted LLM; speech assets, models and keys are configured per installation.', 15, css='muted')
    write('current-architecture.svg', parts)


def hybrid():
    parts = canvas('AI Call Studio: implemented hybrid engine and fallback', 'Implemented routing selects Gemini Live or a local speech pipeline. The pipeline uses Indic Lekhan INT8 STT, a configured reasoning profile such as Groq or another OpenAI-compatible HTTPS API, and Indic Tiny TTS. A self-hosted loopback LLM is optional. Shared call state survives provider changes; summary policy runs separately after the call.', 1340)
    text(parts, 500, 52, 'Hybrid engine and fallback flow', 30, 700)
    text(parts, 500, 84, 'Implemented routing: native speech or local speech + selected reasoning provider', 18, css='muted')
    panel(parts, 32, 118, 936, 94)
    text(parts, 500, 156, 'Incoming / Outgoing Cellular Call', 23, 600)
    text(parts, 500, 187, 'Voice SIP Agent → Asterisk → AudioSocket', 20, css='muted')
    arrow(parts, 500, 223, 500, 241)
    panel(parts, 32, 254, 936, 102)
    text(parts, 500, 290, 'EngineRouter + shared conversation state', 24, 600)
    text(parts, 500, 321, 'Auto: Gemini → fallback → optional secondary → controlled hangup', 18, css='muted')
    text(parts, 500, 346, 'auto · gemini_only · pipeline_only · local_only', 16, css='pipeline')
    parts.append('<path class="line" d="M500 367 V378 M260 378 H740"/>')
    arrow(parts, 260, 378, 260, 394)
    arrow(parts, 740, 378, 740, 394)
    panel(parts, 32, 408, 456, 494, accent=True)
    text(parts, 260, 442, 'PRIMARY IN AUTO MODE', css='label primary')
    text(parts, 260, 484, 'Gemini 3.8 Live', 28, 700)
    text(parts, 260, 518, 'Native speech-to-speech', 19, css='muted')
    for y, title, subtitle in [(546, 'Telephone audio', 'Resampled realtime input'),
                               (660, 'Gemini Live API', 'Native transcription + call tools'),
                               (774, 'Assistant audio', 'Playback + delivery tracking')]:
        panel(parts, 62, y, 396, 76)
        text(parts, 260, y+31, title, 21, 600)
        text(parts, 260, y+59, subtitle, 17, css='muted')
    arrow(parts, 260, 632, 260, 648)
    arrow(parts, 260, 746, 260, 762)
    text(parts, 260, 879, 'Same caller · original instructions', 17, css='muted')
    panel(parts, 512, 408, 456, 494, accent='pipeline')
    text(parts, 740, 442, 'CONFIGURED SPEECH PIPELINE', css='label pipeline')
    text(parts, 740, 484, 'Local STT → LLM → local TTS', 24, 700)
    text(parts, 740, 518, 'Reasoning profile is selected in Agent settings', 17, css='muted')
    panel(parts, 542, 546, 396, 76)
    text(parts, 740, 577, 'Indic Lekhan INT8', 21, 600)
    text(parts, 740, 605, 'Local speech-to-text', 17, css='muted')
    arrow(parts, 740, 632, 740, 648)
    panel(parts, 542, 660, 396, 94, accent='pipeline')
    text(parts, 740, 690, 'Selected reasoning profile', 21, 600)
    text(parts, 740, 718, 'Groq / compatible HTTPS LLM API', 18, css='pipeline')
    text(parts, 740, 742, 'or a self-hosted loopback LLM', 16, css='muted')
    arrow(parts, 740, 764, 740, 780)
    panel(parts, 542, 792, 396, 64)
    text(parts, 740, 820, 'Indic Tiny TTS', 21, 600)
    text(parts, 740, 845, 'Local Hindi speech synthesis', 17, css='muted')
    text(parts, 740, 879, 'First fallback → optional second profile', 16, css='muted')
    parts.append('<path class="line" d="M260 914 V938 H740 V914"/>')
    arrow(parts, 500, 938, 500, 956)
    panel(parts, 32, 968, 936, 126)
    text(parts, 500, 1010, 'Unified AI Call Studio', 27, 700)
    text(parts, 500, 1046, 'Provider history · transcript delivery · latency metrics · call controls', 19, css='muted')
    text(parts, 500, 1076, 'Call UUID, instructions, consent and elapsed-time budget stay with the session.', 17, css='muted')
    panel(parts, 32, 1120, 936, 122)
    text(parts, 500, 1160, 'Separate post-call summary policy', 24, 600)
    text(parts, 500, 1195, 'Default Auto summary: Gemini → configured LLM profiles', 20, css='muted')
    text(parts, 500, 1225, 'Call pipeline · local-only · disabled are also supported', 17, css='muted')
    text(parts, 500, 1284, 'Groq / compatible API reasoning needs a configured model and key.', 17, css='pipeline')
    text(parts, 500, 1314, 'Self-hosted mode needs a running local LLM; model installation is deployment-specific.', 16, css='muted')
    write('hybrid-architecture.svg', parts)


if __name__ == '__main__':
    current()
    hybrid()
    print('Generated implemented architecture and LLM-provider pipeline SVGs.')
