"""Piezas de prueba compartidas: reloj falso, `io` que registra y configuración."""
import types

import papa_config
import papa_machine as pm
from papa_media import Short


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class RecordingIO(pm.NullIO):
    """Guarda cada llamada como (tiempo, nombre, argumentos)."""

    def __init__(self, clock, shorts=None):
        self.clock = clock
        self.calls = []
        self.logs = []
        self.shorts = shorts if shorts is not None else make_shorts(4)
        self.status = None

    def _rec(self, name, *args):
        self.calls.append((self.clock(), name) + args)

    def names(self):
        return [c[1] for c in self.calls]

    def times(self, name):
        return [c[0] for c in self.calls if c[1] == name]

    def count(self, name):
        return sum(1 for c in self.calls if c[1] == name)

    def last(self, name):
        for c in reversed(self.calls):
            if c[1] == name:
                return c[2:]
        return None

    def played(self):
        return [c[2].name for c in self.calls if c[1] == 'play_short']

    def clear(self):
        self.calls.clear()

    # --- interfaz NullIO
    def log(self, message): self.logs.append(message)
    def list_shorts(self): return list(self.shorts)
    def show_idle(self): self._rec('show_idle')
    def play_short(self, short): self._rec('play_short', short)
    def freeze_short(self): self._rec('freeze_short')
    def stop_audio(self): self._rec('stop_audio')
    def show_hint(self, visible): self._rec('show_hint', visible)
    def set_camera(self, on): self._rec('set_camera', on)
    def show_final(self, visible): self._rec('show_final', visible)
    def serial_send(self, line): self._rec('serial_send', line)
    def serial_open(self): self._rec('serial_open')
    def serial_close(self): self._rec('serial_close')
    def set_connected(self, connected): self._rec('set_connected', connected)
    def publish_status(self, status): self.status = status


def make_shorts(n, duration=6.0):
    return [Short('/media/shorts/corto_%02d.mp4' % i, 'corto_%02d.mp4' % i, duration + i)
            for i in range(1, n + 1)]


def make_cfg(**overrides):
    """Copia de papa_config con valores sobreescritos."""
    values = {k: getattr(papa_config, k) for k in dir(papa_config) if k.isupper()}
    values.update(overrides)
    return types.SimpleNamespace(**values)


class Rig:
    """Máquina + reloj + io, ya arrancada y con el Arduino conectado."""

    def __init__(self, shorts=None, seed=1, connect=True, **cfg):
        self.clock = Clock()
        self.io = RecordingIO(self.clock, shorts)
        self.cfg = make_cfg(**cfg)
        import random
        self.m = pm.Machine(self.cfg, self.io, clock=self.clock, rng=random.Random(seed))
        self.m.start()
        if connect:
            self.send('READY')
        self.io.clear()

    def send(self, line):
        self.m.on_line(line)

    def advance(self, seconds, step=0.1, hb=True):
        """Avanza el reloj llamando a tick(); manda HB cada segundo si hb=True."""
        end = self.clock.t + seconds
        next_hb = getattr(self, '_next_hb', self.clock.t + 1.0)
        while self.clock.t < end - 1e-9:
            self.clock.t = min(end, self.clock.t + step)
            if hb and self.clock.t >= next_hb - 1e-9:
                self.m.on_line('HB')
                next_hb += 1.0
            self.m.tick()
        self._next_hb = next_hb

    def hit(self, sensor=2, force=500):
        self.send('HIT,%d,%d' % (sensor, force))
