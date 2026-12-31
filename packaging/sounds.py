"""Makes the built-in sounds: python packaging/sounds.py

The result is kept in src/pingboard/sounds, so this is needed only to change them.
"""

import math
import struct
import wave
from pathlib import Path

RATE = 22050
OUT = Path(__file__).resolve().parent.parent / "src/pingboard/sounds"

# name: (overtones, notes); a note is (start, length, from Hz, to Hz)
SOUNDS = {
    "alarm": ((1, 0.35, 0.2), [(0, .14, 880, 880), (.17, .14, 660, 660),
                               (.34, .14, 880, 880), (.51, .18, 660, 660)]),
    "drop": ((1, 0.2), [(0, .5, 720, 200)]),
    "buzz": ((1, 0, 0.6, 0, 0.4, 0, 0.3), [(0, .16, 150, 150), (.22, .26, 150, 150)]),
    "chime": ((1, 0, 0.25), [(0, .5, 659, 659), (.14, .6, 988, 988)]),
    "rise": ((1, 0.2), [(0, .4, 320, 900)]),
    "ping": ((1, 0, 0, 0.15), [(0, .6, 1319, 1319)]),
}


def render(overtones, notes):
    data = [0.0] * int(RATE * (max(start + length for start, length, _, _ in notes) + 0.02))
    for start, length, low, high in notes:
        count, phase, first = int(length * RATE), 0.0, int(start * RATE)
        for i in range(count):
            part = i / count
            phase += 2 * math.pi * (low + (high - low) * part) / RATE
            # A short attack and a smooth end, so that nothing clicks.
            loud = min(1, i / (0.005 * RATE)) * (1 - part) ** 1.5
            data[first + i] += loud * sum(a * math.sin(phase * n) for n, a in enumerate(overtones, 1))
    peak = max(map(abs, data))
    return b"".join(struct.pack("<h", int(x / peak * 0.6 * 32767)) for x in data)


for name, sound in SOUNDS.items():
    with wave.open(str(OUT / f"{name}.wav"), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", ""))
        file.writeframes(render(*sound))
