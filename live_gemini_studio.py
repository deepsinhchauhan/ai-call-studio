import os
import asyncio
import struct
import audioop
import time
import uuid

from bridge_hooks import StudioCall
from bridge_control import SilenceTracker, drain_and_terminate
from google import genai
from google.genai import types

HOST = "127.0.0.1"
PORT = 9019
MODEL = "gemini-3.8-live"

client = None

def live_client():
    global client
    if client is None:
        client = genai.Client(api_key=os.environ['GEMINI_API_KEY'],http_options={'api_version':'v1beta'})
    return client

config = {
    "response_modalities": ["AUDIO"],
    "input_audio_transcription": {},
    "output_audio_transcription": {},
    "system_instruction": (
        "You are a friendly AI telephone assistant. "
        "Introduce yourself as an AI assistant. "
        "Speak natural conversational Hindi, English "
        "or Hinglish according to the caller. "
        "Keep replies short, usually one or two sentences. "
        "Do not give lengthy explanations unless requested. "
        "Ask for clarification if speech is unclear."
    )
}

active_call = False

async def handle_call(reader, writer):

    global active_call

    if active_call:
        writer.close()
        await writer.wait_closed()
        return

    active_call = True
    studio = None
    call_status = "ended"
    playback = asyncio.Queue()
    output_buffer = bytearray()
    input_state = None
    output_state = None
    end_requested = asyncio.Event()
    farewell_complete = asyncio.Event()
    farewell_audio = False
    closing = False
    hangup_reason = 'remote_hangup'
    consent_status = 'unknown'
    silence = None

    try:
        silence = SilenceTracker(float(os.getenv('SILENCE_WARNING_SECONDS','0')),
                                 float(os.getenv('SILENCE_HANGUP_SECONDS','0')))
        header = await asyncio.wait_for(reader.readexactly(3),timeout=5)
        kind, length = struct.unpack("!BH", header)
        if kind != 0x01 or length != 16:
            raise ValueError("Invalid AudioSocket handshake")
        payload = await asyncio.wait_for(reader.readexactly(length),timeout=5)

        print("\nCall connected:", uuid.UUID(bytes=payload))

        studio = StudioCall(uuid.UUID(bytes=payload))
        settings = await studio.start()
        call_config = dict(config)
        call_config["tools"] = [{"function_declarations": [{
            "name": "end_call",
            "description": "Request hangup when the objective is complete, the caller wants to end, or consent is refused.",
            "parameters": {"type": "OBJECT", "properties": {
                "reason": {"type": "STRING", "enum": ["objective_complete","caller_requested","consent_refused"]}
            }, "required": ["reason"]}
        }]}]
        call_config["system_instruction"] = (
            "You are an AI telephone assistant, not a human. "
            "Disclose AI transcription and summarization at the beginning. "
            "Ask permission to continue; if declined, do not ask for more information. "
            "Do not request passwords, OTPs or payment credentials. "
            "Do not claim unlimited call duration. "
            + settings["system_instruction"]
            + " Preferred language: " + settings["language"]
            + " When the objective is complete and no further help is needed, "
              "or the caller asks to end or declines consent, call end_call. "
              "After its response, speak one brief farewell in the caller's language "
              "and stop. Do not ask further questions or repeat consent. "
              "Do not end calls for ordinary pauses or incomplete objectives."
        )
        print("Studio call:", studio.id, flush=True)
        start = time.perf_counter()

        async with live_client().aio.live.connect(
            model=MODEL,
            config=call_config
        ) as session:

            print(
                f"Gemini connected in "
                f"{(time.perf_counter()-start)*1000:.0f} ms",
                flush=True
            )

            async def receive_phone():

                nonlocal input_state

                while True:

                    header = await reader.readexactly(3)
                    kind, length = struct.unpack("!BH", header)
                    payload = await reader.readexactly(length)

                    if kind in (0x00, 0xff):
                        return

                    if kind != 0x10 or end_requested.is_set():
                        continue
                    if audioop.rms(payload,2) > int(os.getenv('SILENCE_RMS_THRESHOLD','250')):
                        silence.activity(time.monotonic())

                    pcm, input_state = audioop.ratecv(
                        payload,
                        2, 1, 8000, 16000,
                        input_state
                    )

                    await session.send_realtime_input(
                        audio=types.Blob(
                            data=pcm,
                            mime_type="audio/pcm;rate=16000"
                        )
                    )

            async def receive_gemini():

                nonlocal output_state, farewell_audio, hangup_reason, consent_status, closing

                while True:

                    async for response in session.receive():

                        if closing:
                            continue
                        if response.tool_call:
                            replies = []
                            for fc in response.tool_call.function_calls or []:
                                if fc.name == "end_call":
                                    already_requested=end_requested.is_set()
                                    if not already_requested:
                                        reason=(fc.args or {}).get('reason','objective_complete')
                                        hangup_reason=reason if reason in {'objective_complete','caller_requested','consent_refused'} else 'objective_complete'
                                        if hangup_reason=='consent_refused': consent_status='refused'
                                        end_requested.set()
                                    result = {"result": "Hangup is already in progress. Do not speak again." if already_requested else "Speak a brief farewell now, then stop."}
                                else:
                                    result = {"error": "Unknown tool"}
                                replies.append(types.FunctionResponse(
                                    id=fc.id, name=fc.name, response=result))
                            if replies:
                                await session.send_tool_response(
                                    function_responses=replies)

                        content = response.server_content

                        if not content:
                            continue

                        if content.input_transcription:
                            studio.add("caller", content.input_transcription.text)
                        if content.output_transcription:
                            studio.add("agent", content.output_transcription.text)

                        if content.interrupted and not end_requested.is_set():

                            output_buffer.clear()

                            while not playback.empty():
                                playback.get_nowait()
                                playback.task_done()

                            output_state = None

                            print(
                                "\nCaller interrupted AI",
                                flush=True
                            )

                            continue

                        if content.input_transcription:
                            print(
                                "CALLER:",
                                content.input_transcription.text,
                                flush=True
                            )

                        if content.output_transcription:
                            print(
                                "AI:",
                                content.output_transcription.text,
                                flush=True
                            )

                        if content.model_turn:

                            for part in content.model_turn.parts:

                                if not part.inline_data:
                                    continue

                                data = part.inline_data.data

                                if not data:
                                    continue

                                pcm, output_state = audioop.ratecv(
                                    data,
                                    2, 1, 24000, 8000,
                                    output_state
                                )

                                if end_requested.is_set() and pcm:
                                    farewell_audio = True
                                output_buffer.extend(pcm)

                                while len(output_buffer) >= 320:

                                    frame = bytes(
                                        output_buffer[:320]
                                    )

                                    del output_buffer[:320]

                                    playback.put_nowait(frame)

                        if content.turn_complete:

                            if output_buffer:
                                playback.put_nowait(
                                    bytes(output_buffer).ljust(
                                        320, b"\x00"
                                    )
                                )

                            output_buffer.clear()
                            output_state = None
                            if end_requested.is_set() and farewell_audio:
                                farewell_complete.set()
                                closing=True

            async def send_phone():

                while True:

                    frame = await playback.get()

                    try:
                        writer.write(struct.pack("!BH", 0x10, len(frame)) + frame)
                        await writer.drain()
                        # AI playback is activity, so silence never measures time spent listening to it.
                        # Preserve the warning state until caller speech resumes.
                        silence.last_activity=time.monotonic()
                        await asyncio.sleep(0.02)
                    finally:
                        playback.task_done()

            async def finish_on_request():
                nonlocal closing
                await end_requested.wait()
                try:
                    await asyncio.wait_for(farewell_complete.wait(), timeout=15)
                except asyncio.TimeoutError:
                    print("Farewell timeout; ending call", flush=True)
                closing = True
                if output_buffer:
                    playback.put_nowait(bytes(output_buffer).ljust(320, b"\x00"))
                    output_buffer.clear()
                await drain_and_terminate(playback,writer)
                print("AI requested hangup", flush=True)

            async def monitor_control():
                nonlocal hangup_reason
                while True:
                    await asyncio.sleep(1)
                    if end_requested.is_set():
                        continue
                    try:
                        control=await studio.control()
                    except Exception:
                        control={}
                    action=silence.action(time.monotonic())
                    if control.get('hangup_requested') or action=='hangup':
                        hangup_reason='dashboard_requested' if control.get('hangup_requested') else 'silence_timeout'
                        end_requested.set()
                        await session.send_realtime_input(text='The call is ending. Speak one brief farewell now and stop. Do not ask another question.')
                    elif action=='warn':
                        await session.send_realtime_input(text='The caller has been quiet. Ask once if they are still there. Do not end the call yet.')

            await session.send_realtime_input(
                text=("Disclose that you are an AI assistant and that the call is transcribed and summarized. Ask permission to continue. " + settings["greeting"])
            )

            tasks = [
                asyncio.create_task(receive_phone()),
                asyncio.create_task(receive_gemini()),
                asyncio.create_task(send_phone()),
                asyncio.create_task(finish_on_request()),
                asyncio.create_task(monitor_control())
            ]

            try:
                done, pending = await asyncio.wait(
                    tasks,
                    return_when=asyncio.FIRST_COMPLETED
                )

                for task in done:
                    task.result()

            finally:
                for task in tasks:
                    task.cancel()

                await asyncio.gather(
                    *tasks,
                    return_exceptions=True
                )

    except asyncio.IncompleteReadError:
        pass
    except ConnectionError:
        call_status = 'error'
        hangup_reason = 'connection_failed'

    except Exception as e:
        call_status = "error"
        hangup_reason = 'bridge_error'
        print("Call error:", type(e).__name__, str(e))

    finally:
        writer.close()

        try:
            await writer.wait_closed()
        except ConnectionError:
            pass

        try:
            if studio is not None:
                await studio.finish(call_status,hangup_reason,consent_status)
        finally:
            active_call = False
        print("Call ended", flush=True)

async def main():

    server = await asyncio.start_server(
        handle_call, HOST, PORT
    )

    print("Gemini AI telephone assistant ready")
    print(f"Listening on {HOST}:{PORT}")

    async with server:
        await server.serve_forever()

if __name__ == '__main__':
    asyncio.run(main())
