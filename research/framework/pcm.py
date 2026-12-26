"""Exact compatibility with applications/renderer/render.cpp on the same build.

Only use this path for the historical 48 kHz/24-bit analyses. Native floats
remain available for numerical comparison. No gain matching is performed.
"""
from functools import lru_cache
from hashlib import sha256
import struct

import numpy as np

RATE = 48000
_CHUNK = 288000  # 3 s of stereo material
_SEED = 13579


@lru_cache(maxsize=6)
def _dither(samples, seed):
    """Two successive uniforms per sample. Double a block with an affine jump."""
    if not 0 < samples <= _CHUNK:
        raise ValueError('Invalid dither block')
    a, c = 1664525, 1013904223
    state = np.empty(samples * 2, dtype=np.uint32)
    state[0] = (a * seed + c) & 0xffffffff
    i = 1
    while i < state.size:
        j = min(i, state.size - i)
        part = state[i:i+j]
        np.multiply(state[:j], np.uint32(a), out=part)
        np.add(part, np.uint32(c), out=part)
        # Composition of T^i with itself gives T^(2i), modulo 2^32.
        a, c = (a * a) & 0xffffffff, (a * c + c) & 0xffffffff
        i *= 2
    end = int(state[-1])
    values = (state >> 8).astype(np.float32) * np.float32(1 / 16777216)
    noise = values[::2] - values[1::2]
    noise.flags.writeable = False
    return noise, end


def quantize(signal):
    """Signed integer values of the CLI's interleaved 24-bit PCM, shape (n, 2)."""
    if signal.ndim != 2 or signal.shape[1] != 2 or signal.dtype != np.float32:
        raise ValueError('Expected a float32 stereo buffer')
    if not np.isfinite(signal).all() or np.max(np.abs(signal), initial=0) > 1:
        raise ValueError('Invalid native output')
    x = signal.ravel(order='C')
    q = np.empty(len(x), dtype='<i4')
    seed = _SEED
    for i in range(0, x.size, _CHUNK):
        block = x[i:i+_CHUNK]
        d, seed = _dither(block.size, seed)
        q[i:i+_CHUNK] = np.rint(block * np.float32(8388607) + d).astype('<i4')
    # The original writer stores the low three bytes of the rounded integer.
    return ((q << 8) >> 8).reshape(signal.shape)


def digest(pcm):
    """Hash exactly the RIFF bytes that the CLI would write, without a file."""
    if pcm.dtype != np.dtype('<i4') or pcm.ndim != 2 or pcm.shape[1] != 2:
        raise ValueError('Expected signed little-endian stereo integers')
    n = len(pcm) * 6
    header = struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', n+36, b'WAVE', b'fmt ', 16,
                         1, 2, RATE, RATE*6, 6, 24, b'data', n)
    h = sha256(header)
    for i in range(0, len(pcm), _CHUNK//2):
        block = np.ascontiguousarray(pcm[i:i+_CHUNK//2])
        h.update(np.ascontiguousarray(block.view(np.uint8).reshape(-1, 4)[:, :3]))
    return h.hexdigest()


def legacy(signal):
    """Return the synthetic file digest and float64 as read from a 24-bit WAV."""
    pcm = quantize(signal)
    return digest(pcm), pcm.astype(np.float64) / 8388608
