"""Make scorebug/assets/horn.wav, a short air horn built from plain tones.

    .venv/Scripts/python.exe tools/make_horn.py
"""
import array
import math
import wave
from pathlib import Path

RATE, SECONDS, LOUDNESS = 22050, 2.2, 0.30
NOTES = (185.0, 233.1, 277.2, 370.0)        # a chord, slightly out of tune with itself


def sample(t: float) -> float:
    value = 0.0
    for i, note in enumerate(NOTES):
        note *= 1 + 0.0025 * math.sin(2 * math.pi * 5.1 * t + i) - 0.05 * math.exp(-t * 18)
        value += sum(math.sin(2 * math.pi * note * k * t + i) / k ** 1.15 for k in range(1, 9))
    fade = min(1.0, t / 0.04) * min(1.0, (SECONDS - t) / 0.35)
    return math.tanh(value / 3.2) * fade * LOUDNESS


out = Path(__file__).resolve().parents[1] / "scorebug" / "assets" / "horn.wav"
data = array.array("h", (round(32767 * sample(n / RATE)) for n in range(int(RATE * SECONDS))))
with wave.open(str(out), "wb") as f:
    f.setnchannels(1)
    f.setsampwidth(2)
    f.setframerate(RATE)
    f.writeframes(data.tobytes())
print(out.name, out.stat().st_size, "bytes")
