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
<style>text{{font-family:Arial,Helvetica,sans-serif;fill:#f0f4f8;text-anchor:middle}}.muted{{fill:#b8c3ce}}.label{{font-size:13px;font-weight:700;letter-spacing:1.3px}}.primary{{fill:#86dfc8}}.planned{{fill:#d1c3ee}}.line{{fill:none;stroke:#92a1af;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}}</style>
<rect width="1000" height="{height}" rx="20" fill="#12171d"/>
''']


def panel(parts, x, y, width, height, accent=False):
    parts.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="14" fill="#1b222b" stroke="{"#557e78" if accent else "#37434f"}"/>')


def text(parts, x, y, value, size=20, weight=400, css=''):
    parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" class="{css}">{escape(value)}</text>')


def arrow(parts, x1, y1, x2, y2):
    parts.append(f'<path class="line" d="M{x1} {y1} L{x2} {y2}" marker-end="url(#arrow)"/>')


def write(name, parts):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / name).write_text('\n'.join(parts) + '\n</svg>\n', encoding='utf-8')


def current():
    parts = canvas('AI Call Studio: current architecture', 'Current implemented call path: Voice SIP Agent, Asterisk and AudioSocket connect to the Gemini 3.8 Live bridge. Transcript events are delivered to the FastAPI and MySQL dashboard. Summary requests are separate.', 760)
    text(parts, 500, 52, 'Current call architecture', 30, 700)
    text(parts, 500, 84, 'The implemented Gemini-based call path', 18, css='muted')
    panel(parts, 32, 118, 936, 94)
    text(parts, 500, 156, 'Incoming / Outgoing Cellular Call', 23, 600)
    text(parts, 500, 187, 'Voice SIP Agent → Asterisk → AudioSocket', 20, css='muted')
    arrow(parts, 500, 223, 500, 251)
    panel(parts, 32, 264, 936, 196, accent=True)
    text(parts, 500, 303, 'Gemini 3.8 Live', 28, 700)
    text(parts, 500, 335, 'Native speech-to-speech through the audio bridge', 19, css='muted')
    for x, label in [(88, 'Audio input'), (390, 'Gemini Live API'), (692, 'Audio output')]:
        parts.append(f'<rect x="{x}" y="367" width="220" height="54" rx="8" fill="#151c24" stroke="#37434f"/>')
        text(parts, x + 110, 401, label, 20, 500)
    arrow(parts, 322, 394, 376, 394)
    arrow(parts, 624, 394, 678, 394)
    arrow(parts, 500, 472, 500, 513)
    panel(parts, 32, 526, 936, 132)
    text(parts, 500, 569, 'Unified AI Call Studio', 26, 700)
    text(parts, 500, 603, 'Transcripts · Call history · Summaries · Call controls', 20, css='muted')
    text(parts, 500, 634, 'FastAPI · MySQL · Correlated bridge events', 17, css='muted')
    text(parts, 500, 703, 'Separate summary requests: Gemini 3.8 Flash', 18, css='muted')
    text(parts, 500, 731, 'Engine routing and local failover: work in progress.', 16, css='muted')
    write('current-architecture.svg', parts)


def hybrid():
    parts = canvas('AI Call Studio: hybrid architecture work in progress', 'Work in progress, not yet available in the current release: an intelligent router would select Gemini 3.8 Live as the primary engine or a self-hosted local fallback using Indic Lekhan INT8 STT, a local conversational LLM and Indic Tiny TTS. Both paths feed a unified dashboard.', 1080)
    text(parts, 500, 52, 'Hybrid architecture — work in progress', 30, 700)
    text(parts, 500, 84, 'Currently working on engine routing and local failover.', 18, css='planned')
    panel(parts, 32, 118, 936, 94)
    text(parts, 500, 156, 'Incoming / Outgoing Cellular Call', 23, 600)
    text(parts, 500, 187, 'Voice SIP Agent → Asterisk → AudioSocket', 20, css='muted')
    arrow(parts, 500, 223, 500, 241)
    panel(parts, 32, 254, 936, 102)
    text(parts, 500, 294, 'Intelligent AI Engine Router', 24, 600)
    text(parts, 500, 327, 'Health monitoring · Automatic failover · Conversation state', 19, css='muted')
    parts.append('<path class="line" d="M500 367 V378 M260 378 H740"/>')
    arrow(parts, 260, 378, 260, 394)
    arrow(parts, 740, 378, 740, 394)
    for x, middle, label, title, subtitle, steps, footer in [
        (32, 260, 'PRIMARY ENGINE', 'Gemini 3.8 Live', 'Native speech-to-speech', ['Audio input', 'Gemini Live API', 'Audio output'], 'Existing engine'),
        (512, 740, 'LOCAL FALLBACK', 'Self-hosted AI', 'No external AI API required', ['Indic Lekhan INT8 STT', 'Local conversational LLM', 'Indic Tiny TTS'], 'Local inference · work in progress'),
    ]:
        panel(parts, x, 408, 456, 420, accent=x == 32)
        text(parts, middle, 442, label, css='label primary' if x == 32 else 'label planned')
        text(parts, middle, 483, title, 28, 700)
        text(parts, middle, 515, subtitle, 19, css='muted')
        parts.append(f'<path d="M{x + 20} 540 H{x + 436}" stroke="#37434f"/>')
        for y, step in zip([587, 664, 741], steps):
            text(parts, middle, y, step, 21, 600 if x == 512 or step == 'Gemini Live API' else 400)
        arrow(parts, middle, 604, middle, 631)
        arrow(parts, middle, 681, middle, 708)
        text(parts, middle, 797, footer, 16, css='muted')
    parts.append('<path class="line" d="M260 840 V854 H740 V840 M500 854 V866"/>')
    arrow(parts, 500, 866, 500, 878)
    panel(parts, 32, 892, 936, 108)
    text(parts, 500, 936, 'Unified AI Call Studio', 27, 700)
    text(parts, 500, 972, 'Transcripts · Call history · Summaries · Call controls', 20, css='muted')
    text(parts, 500, 1040, 'Not yet available in the current release.', 18, css='planned')
    write('hybrid-architecture.svg', parts)


if __name__ == '__main__':
    current()
    hybrid()
    print('Generated current and work-in-progress architecture SVGs.')
