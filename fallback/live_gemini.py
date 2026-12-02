import os
import asyncio
import struct
import audioop
import time
import uuid

from google import genai
from google.genai import types

HOST = "127.0.0.1"
PORT = 9019
MODEL = "gemini-3.8-live"

client = genai.Client(
    api_key=os.environ["GEMINI_API_KEY"],
    http_options={"api_version": "v1beta"}
)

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
    playback = asyncio.Queue()
    output_buffer = bytearray()
    input_state = None
    output_state = None

    try:
        header = await reader.readexactly(3)
        kind, length = struct.unpack("!BH", header)
        payload = await reader.readexactly(length)

        if kind != 0x01 or length != 16:
            raise ValueError("Invalid AudioSocket handshake")

        print("\nCall connected:", uuid.UUID(bytes=payload))

        start = time.perf_counter()

        async with client.aio.live.connect(
            model=MODEL,
            config=config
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

                    if kind != 0x10:
                        continue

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

                nonlocal output_state

                while True:

                    async for response in session.receive():

                        content = response.server_content

                        if not content:
                            continue

                        if content.interrupted:

                            output_buffer.clear()

                            while not playback.empty():
                                playback.get_nowait()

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

            async def send_phone():

                while True:

                    frame = await playback.get()

                    writer.write(
                        struct.pack("!BH", 0x10, len(frame))
                        + frame
                    )

                    await writer.drain()
                    await asyncio.sleep(0.02)

            await session.send_realtime_input(
                text=(
                    "Greet the caller briefly in Hindi "
                    "and introduce yourself as an AI assistant."
                )
            )

            tasks = [
                asyncio.create_task(receive_phone()),
                asyncio.create_task(receive_gemini()),
                asyncio.create_task(send_phone())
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

    except (asyncio.IncompleteReadError, ConnectionError):
        pass

    except Exception as e:
        print("Call error:", type(e).__name__, str(e))

    finally:
        writer.close()

        try:
            await writer.wait_closed()
        except ConnectionError:
            pass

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

asyncio.run(main())
