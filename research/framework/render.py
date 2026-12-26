"""Reusable worker-local renderer for legacy measurements and native experiments."""
from __future__ import annotations

import math
from pathlib import Path
import threading

import numpy as np

from . import pcm
from .native import Engine, Event, Library, MAX_EVENTS, MAX_FRAMES


def options_to_parameters(options):
    if len(options) % 2:
        raise ValueError('Expected pairs of option and percentage')
    result = {}
    for opt, number in zip(options[::2], options[1::2], strict=True):
        if opt not in ('--dynamics', '--room', '--plate') or opt[2:] in result:
            raise ValueError(f'Unsupported or repeated CLI option: {opt}')
        if not str(number).isascii() or not str(number).isdecimal():
            raise ValueError('Expected an integer percentage')
        result[opt[2:]] = int(number) / 100
    return result


def frame_at(seconds, rate=pcm.RATE):
    if not 0 <= seconds <= 3600:
        raise ValueError('Invalid event time')
    part, integer = math.modf(seconds * rate)
    return int(integer) + int(part >= .5)


def schedule(engine, frames, events, *, chunk=MAX_FRAMES):
    """Long render with absolute event times. No release or fade is implicit."""
    if frames < 0 or not 1 <= chunk <= MAX_FRAMES:
        raise ValueError('Invalid render length or block size')
    previous = 0
    for event in events:
        if not previous <= event.frame < frames:
            raise ValueError('Events must be ordered and within the render')
        previous = event.frame
    signal = np.empty((frames, 2), dtype=np.float32)
    i = 0
    pos = 0
    while pos < frames:
        stop = min(pos + chunk, frames)
        if i + MAX_EVENTS < len(events):
            stop = min(stop, events[i + MAX_EVENTS].frame)
        if stop <= pos:
            raise ValueError('Too many simultaneous events')
        batch = []
        while i < len(events) and events[i].frame < stop:
            ev = events[i]
            batch.append(Event(ev.frame - pos, ev.kind, ev.number, ev.value))
            i += 1
        engine.process_into(signal[pos:stop], batch)
        pos = stop
    return signal


class Batch:
    """The historical CLI profile includes a common rate, tail, dither and PCM.

    Each new job starts from reset after parameter selection. A single loaded
    module serves the entire pool. Instances are released when the worker
    exits. Use Engine directly for float synthesis at any supported rate.
    """
    def __init__(self, path, options=(), *, backend='auto', controls=None):
        self.library = Library(path)
        self.options = tuple(options)
        self.parameters = options_to_parameters(options)
        if controls:
            if self.parameters.keys() & controls.keys():
                raise ValueError('Specify each control once')
            self.parameters.update(controls)
        self.backend = backend
        self._local = threading.local()
        with Engine(self.library, pcm.RATE, backend) as probe:
            probe.set_parameters(**self.parameters)
            self.descriptor = dict(api=self.library.abi_version(), version=self.library.version_text,
                                   backend=probe.state()['backend'], parameters=probe.parameters(),
                                   rate=pcm.RATE, encoding='cli-pcm24-v1')

    def check(self, library_path, options):
        if Path(library_path).resolve() != self.library.path or tuple(options) != self.options:
            raise ValueError('Supplied engine or options differ from the active renderer')

    def instance(self):
        if not hasattr(self._local, 'engine'):
            p = Engine(self.library, pcm.RATE, self.backend)
            p.set_parameters(**self.parameters)
            self._local.engine = p
        return self._local.engine

    def tone(self, key, velocity, seconds=3.):
        return pcm.legacy(self.instance().tone(key, velocity, seconds))

    def performance(self, duration, events):
        """Match the product's four-second tail and last-quarter-second fade."""
        if not 0 < duration <= 3600:
            raise ValueError('Invalid performance duration')
        n = math.ceil((duration + 4.) * pcm.RATE)
        model = self.instance()
        model.reset()
        raw = schedule(model, n, events)
        fade = pcm.RATE // 4
        raw[-fade:] *= (np.arange(fade - 1, -1, -1, dtype=np.float32) / np.float32(fade))[:, None]
        return pcm.legacy(raw)
