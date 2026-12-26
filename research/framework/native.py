"""Atelier ABI 1. Playback and device APIs are deliberately absent.

Use one Engine per worker. Calls release the GIL during synthesis. Objects
are owned by their creating thread, so accidental concurrent use is rejected.
Only initialization, reset and the model's own deterministic state are shared
between renders. No process or file I/O per note.
"""
from __future__ import annotations

import ctypes as ct
from dataclasses import dataclass
import math
import operator
from pathlib import Path
import threading
import weakref

import numpy as np

ABI = 1
MAX_FRAMES = 1 << 20
MAX_EVENTS = 4096
BACKENDS = {'auto': 0, 'sse2': 1, 'avx2': 2}
CONTROLS = {name: i + 1 for i, name in enumerate(('gain', 'brightness', 'resonance', 'room', 'dynamics', 'plate'))}
NOTE_ON, NOTE_OFF, CONTROL, PARAMETER = 1, 2, 3, 4
_U32, _F, _HANDLE = ct.c_uint32, ct.c_float, ct.c_void_p


def _integer(x):
    i = operator.index(x)
    if not 0 <= i <= 0xffff_ffff:
        raise ValueError(f'Outside uint32 range: {i}')
    return i


@dataclass(frozen=True, slots=True)
class Event:
    """A frame within the next render. Preserve order for coincident events."""
    frame: int
    kind: int
    number: int
    value: float = 0.

    @classmethod
    def on(cls, frame, key, velocity):
        return cls(frame, NOTE_ON, key, velocity)

    @classmethod
    def off(cls, frame, key):
        return cls(frame, NOTE_OFF, key)

    @classmethod
    def cc(cls, frame, number, value):
        return cls(frame, CONTROL, number, value)

    @classmethod
    def parameter(cls, frame, name, value):
        return cls(frame, PARAMETER, CONTROLS[name], value)


class _Event(ct.Structure):
    _fields_ = [('offset', _U32), ('type', _U32), ('id', _U32), ('value', _F)]


class _Config(ct.Structure):
    _fields_ = [('size', _U32), ('abi', _U32), ('rate', _U32), ('backend', _U32)]


class _Info(ct.Structure):
    _fields_ = [('size', _U32), ('minimum', _F), ('maximum', _F), ('initial', _F)]


class _State(ct.Structure):
    _fields_ = [('size', _U32), ('sample_rate', _U32), ('backend', _U32),
                ('held_keys', _U32), ('latched_keys', _U32), ('sustain', _F), ('rail', _F),
                ('sostenuto', _F), ('soft', _F), ('reserved', _U32),
                ('frames', ct.c_uint64), ('events', ct.c_uint64)]


class Library:
    def __init__(self, path):
        self.path = Path(path).resolve(strict=True)
        self._lib = ct.CDLL(str(self.path))
        if tuple(map(ct.sizeof, (_Event, _Config, _Info, _State))) != (16, 16, 16, 56):
            raise RuntimeError('Incompatible structure layout')

        def bind(name, result, *params):
            f = getattr(self._lib, 'atelier_' + name)
            f.argtypes = params
            f.restype = result
            setattr(self, name, f)
            return f

        status = ct.c_int32
        if bind('abi_version', _U32)() != ABI:
            raise RuntimeError('Incompatible Atelier ABI')
        self.version_text = bind('version', ct.c_char_p)().decode('ascii')
        bind('error', ct.c_char_p, status)
        bind('backend_available', status, _U32)
        bind('describe_parameter', status, _U32, ct.POINTER(_Info))
        bind('create', status, ct.POINTER(_Config), ct.POINTER(_HANDLE))
        bind('destroy', None, _HANDLE)
        bind('set_sample_rate', status, _HANDLE, _U32)
        bind('reset', status, _HANDLE)
        bind('get_state', status, _HANDLE, ct.POINTER(_State))
        bind('get_parameter', status, _HANDLE, _U32, ct.POINTER(_F))
        bind('set_parameter', status, _HANDLE, _U32, _F)
        bind('note_on', status, _HANDLE, _U32, _U32)
        bind('note_off', status, _HANDLE, _U32)
        bind('control', status, _HANDLE, _U32, _U32)
        bind('process', status, _HANDLE, ct.POINTER(_F), _U32, ct.POINTER(_Event), _U32)
        self.controls = {}
        for name, ident in CONTROLS.items():
            info = _Info(ct.sizeof(_Info))
            self.check(self.describe_parameter(ident, ct.byref(info)))
            self.controls[name] = (info.minimum, info.maximum, info.initial)

    def check(self, status):
        if status:
            message = self.error(status).decode('ascii')
            if status == 8:
                raise MemoryError(message)
            if status in (2, 9):
                raise RuntimeError(message)
            raise ValueError(message)

    def backends(self):
        return [name for name, i in BACKENDS.items() if self.backend_available(i)]


class Engine:
    def __init__(self, library, rate=48000, backend='auto'):
        self.lib = library if isinstance(library, Library) else Library(library)
        self._thread = threading.current_thread()
        self._handle = _HANDLE()
        config = _Config(ct.sizeof(_Config), ABI, _integer(rate), BACKENDS[backend])
        self.lib.check(self.lib.create(ct.byref(config), ct.byref(self._handle)))
        self._destroy = weakref.finalize(self, self.lib.destroy, self._handle)

    def __enter__(self):
        self._owned()
        return self

    def __exit__(self, *args):
        self.close()

    def _owned(self):
        if self._thread is not threading.current_thread():
            raise RuntimeError('Use a separate Atelier engine for each worker')
        if not self._destroy.alive:
            raise RuntimeError('This engine is closed')
        return self._handle

    def close(self):
        if self._destroy.alive:
            self._owned()
            self._destroy()

    def state(self):
        s = _State(ct.sizeof(_State))
        self.lib.check(self.lib.get_state(self._owned(), ct.byref(s)))
        data = {k: getattr(s, k) for k, _ in s._fields_ if k not in ('size', 'reserved')}
        data['backend'] = next(k for k, v in BACKENDS.items() if v == data['backend'])
        return data

    def parameters(self):
        result = {}
        v = _F()
        for k, ident in CONTROLS.items():
            self.lib.check(self.lib.get_parameter(self._owned(), ident, ct.byref(v)))
            result[k] = v.value
        return result

    def set_parameters(self, **values):
        checked = []
        for k, x in values.items():
            low, high, _ = self.lib.controls[k]
            v = _F(float(x)).value
            if not low <= v <= high:
                raise ValueError(f'{k} outside [{low}, {high}]')
            checked.append((CONTROLS[k], v))
        for ident, v in checked:
            self.lib.check(self.lib.set_parameter(self._owned(), ident, v))

    def reset(self):
        self.lib.check(self.lib.reset(self._owned()))

    def set_sample_rate(self, rate):
        self.lib.check(self.lib.set_sample_rate(self._owned(), _integer(rate)))

    def process_into(self, out, events=()):
        """Write a caller-owned float32 [frames, 2] C-order array in place."""
        if (not isinstance(out, np.ndarray) or out.ndim != 2 or out.shape[1] != 2
                or out.dtype != np.float32 or not out.flags.carray):
            raise ValueError('Expected a contiguous, writable, aligned float32 stereo array')
        if len(out) > MAX_FRAMES or len(events) > MAX_EVENTS:
            raise ValueError('Split the buffer or event list')
        packed = (_Event * len(events))()
        for i, event in enumerate(events):
            value = float(event.value)
            if event.kind != PARAMETER and not value.is_integer():
                raise ValueError('MIDI events require integer values')
            packed[i] = _Event(_integer(event.frame), _integer(event.kind), _integer(event.number), value)
        self.lib.check(self.lib.process(self._owned(), out.ctypes.data_as(ct.POINTER(_F)),
                                        len(out), packed, len(packed)))

    def render(self, frames, events=()):
        """Continue the current state. For long streams call process_into in chunks."""
        frames = _integer(frames)
        if frames > MAX_FRAMES:
            raise ValueError('Use multiple calls for a longer render')
        out = np.empty((frames, 2), dtype=np.float32)
        self.process_into(out, events)
        return out

    def tone(self, key, velocity, seconds=3.):
        """An isolated held tone with the same duration contract as the CLI."""
        if not .05 <= seconds <= 60 or not 1 <= _integer(velocity) <= 127 or not 21 <= _integer(key) <= 108:
            raise ValueError('Expected MIDI 21..108, velocity 1..127 and 0.05..60 seconds')
        frames = math.ceil(seconds * self.state()['sample_rate'])
        self.reset()
        out = np.empty((frames, 2), dtype=np.float32)
        for pos in range(0, frames, MAX_FRAMES):
            self.process_into(out[pos:pos+MAX_FRAMES], [Event.on(0, key, velocity)] if not pos else ())
        return out
