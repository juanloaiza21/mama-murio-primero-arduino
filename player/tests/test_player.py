"""El reproductor en Python: la máquina de estados real + la imagen, con reloj falso y sin
abrir ventanas. Los cortos de prueba se crean aquí mismo (no hace falta ffmpeg)."""
import os
import random
import sys
from pathlib import Path

import pytest

np = pytest.importorskip('numpy')
cv2 = pytest.importorskip('cv2')
pytest.importorskip('pygame')

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'player'))
sys.path.insert(0, str(ROOT / 'touchdesigner' / 'scripts'))

import papa_av as av          # noqa: E402
import papa_config            # noqa: E402
import papa_machine as pm     # noqa: E402
import papa_media             # noqa: E402
import papa_player            # noqa: E402
import papa_render as render  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class FakeAudio:
    def __init__(self):
        self.calls = []

    def load(self, path):
        pass

    def play(self, path):
        self.calls.append(('play', os.path.basename(path)))

    def stop(self):
        self.calls.append(('stop',))


def write_clip(path, seconds, color, fps=25):
    """Un cuadrado blanco que cruza un fondo con textura (para que haya flujo óptico)."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'mp4v'), fps, (640, 480))
    assert writer.isOpened()
    noise = np.random.RandomState(1).randint(0, 40, (480, 640, 1), np.uint8)
    for i in range(int(seconds * fps)):
        frame = np.full((480, 640, 3), color, np.uint8) + noise
        x = 40 + (i * 6) % 480
        frame[180:300, x:x + 120] = 255
        writer.write(frame)
    writer.release()


@pytest.fixture(scope='module')
def shorts(tmp_path_factory):
    folder = tmp_path_factory.mktemp('shorts')
    write_clip(folder / 'corto_01.mp4', 3, (90, 30, 30))
    write_clip(folder / 'corto_02.mp4', 4, (30, 90, 30))
    write_clip(folder / 'corto_03.mp4', 3, (30, 30, 90))
    return str(folder)


class Rig:
    def __init__(self, shorts):
        self.clock = Clock()
        self.audio = FakeAudio()
        self.camera = av.TestCamera(self.clock)
        self.io = papa_player.PlayerIO(papa_config, shorts, self.audio, self.camera,
                                       clock=self.clock, quiet=True)
        self.machine = pm.Machine(papa_config, self.io, clock=self.clock, rng=random.Random(3))
        self.machine.start()
        self.frame = self.io.render()
        self._next_hb = self.clock.t

    def run(self, seconds):
        end = self.clock.t + seconds
        while self.clock.t < end - 1e-9:
            self.clock.t += 1.0 / papa_config.PLAYER_FPS
            if self.clock.t >= self._next_hb:
                self.machine.on_line('HB')
                self._next_hb = self.clock.t + 1.0
            self.machine.tick()
            self.frame = self.io.render()

    def send(self, line, then=0.5):
        self.machine.on_line(line)
        self.run(then)


@pytest.fixture
def rig(shorts):
    r = Rig(shorts)
    yield r
    r.io.show_idle()


def test_clip_durations_are_read_from_the_mp4(shorts):
    durations = [s.duration for s in papa_media.list_shorts(shorts)]
    assert durations == pytest.approx([3, 4, 3], abs=0.1)


def test_idle_is_black_and_silent(rig):
    rig.run(1)
    assert rig.frame.max() == 0
    assert rig.frame.shape == (480, 640, 3)


def test_up_shows_a_moving_clip_with_its_audio(rig):
    rig.send('UP')
    assert rig.frame.mean() > 20
    assert rig.audio.calls[-1] == ('play', rig.machine.current_short.name)
    first = rig.frame.copy()
    rig.run(0.5)
    assert np.abs(rig.frame.astype(int) - first.astype(int)).max() > 100   # el cuadrado se movió


def test_clip_end_freezes_the_image_and_shows_the_hint(rig):
    rig.send('UP')
    rig.run(4.5)
    assert rig.machine.state == pm.WAITING
    assert rig.audio.calls[-1] == ('stop',)
    assert rig.io.faders['hint'].value == 1.0
    frozen = rig.frame.copy()
    rig.run(1)
    assert np.array_equal(frozen, rig.frame)
    # el letrero deja píxeles casi blancos en la franja central, donde está el texto
    assert (rig.frame[220:260] > 240).all(axis=2).sum() > 500


def test_second_hit_brings_the_camera_in(rig):
    rig.send('UP')
    rig.send('HIT,1,500')
    assert not rig.camera.active
    rig.send('HIT,2,500', then=2)
    assert rig.camera.active
    assert rig.io.datamosh.buffer is not None
    # sin cámara, este mismo instante del corto sería otra imagen
    difference = np.abs(rig.frame.astype(int) - rig.io.movie.astype(int)).mean()
    assert difference > 20


def test_fourth_hit_shows_the_inscription_then_goes_black(rig):
    rig.send('UP')
    for n in (1, 2, 3):
        rig.send('HIT,%d,500' % n)
    rig.send('HIT,4,500', then=2)
    assert rig.machine.state == pm.FINAL
    assert rig.io.faders['final'].value == 1.0
    assert rig.audio.calls[-1] == ('stop',)
    assert len(rig.io.final.lines) > 1                    # la frase se parte en varias líneas
    rig.run(papa_config.FINAL_HOLD_S)
    assert rig.machine.state == pm.IDLE
    assert rig.frame.max() == 0
    assert not rig.camera.active


def test_hanging_up_resets_everything(rig):
    rig.send('UP')
    rig.send('HIT,1,500')
    rig.send('HIT,2,500')
    rig.send('DOWN', then=0.2)
    assert rig.frame.max() == 0
    assert rig.io.datamosh.buffer is None and rig.io.clip is None
    assert not rig.camera.active


def test_earpiece_gets_only_the_left_channel():
    mono = np.array([1000, -1000, 32767], np.int16)
    stereo = av.to_stereo(mono)
    assert stereo[:, 0].tolist() == mono.tolist() and stereo[:, 1].tolist() == [0, 0, 0]
    assert av.to_stereo(mono, both=True)[:, 1].tolist() == mono.tolist()


def test_datamosh_waits_for_the_camera_and_then_copies_it():
    mosh = render.Datamosh()
    mosh.pulse(2)
    movie = render.black()
    assert mosh.step(movie, None, 0.03, 1.0, 30) is None      # la cámara aún no da imagen
    camera = np.full((480, 640, 3), 200, np.uint8)
    assert np.array_equal(mosh.step(movie, camera, 0.03, 1.0, 30), camera)


def test_fit_fill_crops_to_4_3():
    wide = np.zeros((720, 1280, 3), np.uint8)
    assert render.fit_fill(wide).shape == (480, 640, 3)


def test_keyboard_mimics_the_arduino():
    pygame = papa_player.pygame
    keys = papa_player.Keyboard(random.Random(0))
    assert keys.line(pygame.K_u) == 'UP' and keys.line(pygame.K_c) == 'DOWN'
    assert keys.line(pygame.K_3).startswith('HIT,3,')
    assert keys.line(pygame.K_m) is None and keys.line(pygame.K_7) == 'DIAL,7'
