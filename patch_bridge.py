"""Create a new bridge, without touching the original file. Exact-source guards."""
import sys
from pathlib import Path
root=Path(__file__).resolve().parent
source=Path(sys.argv[1]).read_text()
def replace(old,new):
    global source
    if source.count(old)!=1:raise SystemExit('Original bridge differs; stopped without writing. Missing/ambiguous: '+repr(old[:100]))
    source=source.replace(old,new,1)
replace('from google import genai','from bridge_hooks import StudioCall\nfrom google import genai')
replace('    active_call = True\n','    active_call = True\n    studio = None\n    call_status = "ended"\n')
replace('        start = time.perf_counter()','''        studio = StudioCall(uuid.UUID(bytes=payload))
        settings = await studio.start()
        call_config = dict(config)
        call_config["system_instruction"] = (
            "You are an AI telephone assistant, not a human. "
            "Disclose AI transcription and summarization at the beginning. "
            "Ask permission to continue; if declined, do not ask for more information. "
            "Do not request passwords, OTPs or payment credentials. "
            "Do not claim unlimited call duration. "
            + settings["system_instruction"]
            + " Preferred language: " + settings["language"]
        )
        print("Studio call:", studio.id, flush=True)
        start = time.perf_counter()''')
replace('            config=config','            config=call_config')
replace('                        if content.interrupted:', '''                        if content.input_transcription:
                            studio.add("caller", content.input_transcription.text)
                        if content.output_transcription:
                            studio.add("agent", content.output_transcription.text)

                        if content.interrupted:''')
replace('''                text=(
                    "Greet the caller briefly in Hindi "
                    "and introduce yourself as an AI assistant."
                )''','''                text=("Disclose that you are an AI assistant and that the call is transcribed and summarized. Ask permission to continue. " + settings["greeting"])''')
replace('        print("Call error:", type(e).__name__, str(e))','        call_status = "error"\n        print("Call error:", type(e).__name__, str(e))')
replace('        active_call = False\n        print("Call ended", flush=True)','''        try:
            if studio is not None:
                await studio.finish(call_status)
        finally:
            active_call = False
        print("Call ended", flush=True)''')
compile(source,'live_gemini_studio.py','exec')
(root/'live_gemini_studio.py').write_text(source)
print('New bridge created:',root/'live_gemini_studio.py')
