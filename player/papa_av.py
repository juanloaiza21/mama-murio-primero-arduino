"""papa_av — entradas y salidas de video, audio y cámara del reproductor."""
import shutil
import subprocess
import threading
import time

import cv2
import numpy as np

import papa_render as render

SAMPLE_RATE = 44100


# ---------------------------------------------------------------------------- video
class Clip:
    """Un corto leído con OpenCV. La imagen la manda el reloj: frame_at(segundos) avanza
    hasta ese punto y, pasado el final, se queda en el último fotograma."""

    def __init__(self, path):
        self.capture = cv2.VideoCapture(path)
        if not self.capture.isOpened():
            raise IOError('no se pudo abrir el video %s' % path)
        self.fps = self.capture.get(cv2.CAP_PROP_FPS) or 25.0
        self._index = -1
        self._frame = render.black()

    def frame_at(self, seconds):
        target = max(0, int(seconds * self.fps + 1e-6))
        while self._index < target:
            if not self.capture.grab():
                break
            self._index += 1
            # se decodifica el fotograma pedido; y los últimos antes, por si el archivo acaba
            if self._index >= target - 2:
                ok, image = self.capture.retrieve()
                if ok:
                    self._frame = render.fit_fill(image)
        return self._frame

    def close(self):
        self.capture.release()


# ---------------------------------------------------------------------------- audio
def to_stereo(mono, both=False):
    """mono int16 -> estéreo. El auricular solo recibe el canal IZQUIERDO (plano E04 nota 4):
    por omisión el derecho va en silencio."""
    stereo = np.zeros((len(mono), 2), np.int16)
    stereo[:, 0] = mono
    if both:
        stereo[:, 1] = mono
    return stereo


def decode_mono(path, rate=SAMPLE_RATE, ffmpeg=None):
    """Audio de un archivo (mp4, wav…) como int16 mono; mezcla los canales si hay dos."""
    ffmpeg = ffmpeg or shutil.which('ffmpeg')
    if not ffmpeg:
        raise IOError('no encuentro ffmpeg (hace falta para el audio)')
    result = subprocess.run([ffmpeg, '-v', 'error', '-i', path, '-vn', '-ac', '1',
                             '-ar', str(rate), '-f', 's16le', 'pipe:1'], capture_output=True)
    if result.returncode != 0:
        raise IOError('ffmpeg no pudo leer %s: %s' % (path, result.stderr.decode('utf-8', 'replace')[-200:]))
    return np.frombuffer(result.stdout, np.int16)


class Audio:
    """Reproduce el audio de cada corto con pygame.mixer. Si no hay salida de audio, lo dice
    y la instalación sigue sin sonido."""

    def __init__(self, log, device=None, both=False):
        import pygame
        self._pygame = pygame
        self.log = log
        self.both = both
        self._cache = {}
        self.ready = False
        try:
            options = {'frequency': SAMPLE_RATE, 'size': -16, 'channels': 2, 'buffer': 512,
                       'allowedchanges': 0}
            if device:
                options['devicename'] = device
            pygame.mixer.init(**options)
            self.ready = True
        except pygame.error as exc:
            self.log('ERROR: sin salida de audio (%s)' % exc)

    def load(self, path):
        if not self.ready:
            return None
        if path not in self._cache:
            try:
                data = to_stereo(decode_mono(path), self.both)
                self._cache[path] = self._pygame.mixer.Sound(buffer=data.tobytes())
            except (IOError, OSError, self._pygame.error) as exc:
                self.log('ERROR de audio: %s' % exc)
                self._cache[path] = None
        return self._cache[path]

    def play(self, path):
        self.stop()
        sound = self.load(path)
        if sound is not None:
            sound.play()

    def stop(self):
        if self.ready:
            self._pygame.mixer.stop()


class NoAudio:
    def load(self, path): return None
    def play(self, path): pass
    def stop(self): pass


# ---------------------------------------------------------------------------- cámara
class NoCamera:
    def start(self): pass
    def stop(self): pass
    def read(self): return None


class TestCamera:
    """Imagen sintética (barras de color y un círculo que se mueve), para probar sin cámara."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.active = False
        colors = [(255, 255, 255), (0, 255, 255), (255, 255, 0), (0, 255, 0),
                  (255, 0, 255), (0, 0, 255), (255, 0, 0), (40, 40, 40)]
        self._bars = render.black()
        for i, color in enumerate(colors):
            self._bars[:, i * 80:(i + 1) * 80] = color

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def read(self):
        if not self.active:
            return None
        frame = self._bars.copy()
        x = int(80 + (self.clock() * 160) % 480)
        cv2.circle(frame, (x, 240), 70, (0, 128, 255), -1)
        return frame


class DeviceCamera:
    """Cámara o capturadora USB (la U3 del plano). Se abre en un hilo aparte porque abrir un
    dispositivo tarda uno o dos segundos y la imagen no debe detenerse."""

    def __init__(self, index, log):
        self.index = index
        self.log = log
        self._stop = None
        self._frame = None

    def start(self):
        if self._stop is not None:
            return
        self._stop = threading.Event()
        self._frame = None
        threading.Thread(target=self._run, args=(self._stop,), daemon=True).start()

    def _run(self, stop):
        backend = cv2.CAP_DSHOW if hasattr(cv2, 'CAP_DSHOW') else cv2.CAP_ANY
        capture = cv2.VideoCapture(self.index, backend)
        if not capture.isOpened():
            self.log('ERROR: no pude abrir la cámara %d' % self.index)
        while not stop.is_set() and capture.isOpened():
            ok, image = capture.read()
            if ok and not stop.is_set():
                self._frame = render.fit_fill(image)
            elif not ok:
                time.sleep(0.05)
        capture.release()

    def stop(self):
        if self._stop is not None:
            self._stop.set()
            self._stop = None
        self._frame = None

    def read(self):
        return self._frame


def open_camera(spec, log, clock=time.monotonic):
    """spec: 'no', 'prueba' o el número del dispositivo."""
    if spec == 'no':
        return NoCamera()
    if spec == 'prueba':
        return TestCamera(clock)
    return DeviceCamera(int(spec), log)
