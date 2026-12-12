#!/usr/bin/env python3
"""Reproductor de «Mi papá murió primero» en Python, en lugar de TouchDesigner.

Usa la MISMA máquina de estados y la misma configuración (touchdesigner/scripts/papa_machine,
papa_config, papa_media); este archivo solo pone la imagen, el audio y el puerto serial.

    python player/papa_player.py --teclado --camara prueba     # sin Arduino ni cámara
    python player/papa_player.py --port COM3 --pantalla 1 --completa     # instalación

Teclas con --teclado: u descuelga, c cuelga, 1 a 4 golpes, m y luego un dígito marca el
disco, Esc sale.
"""
import argparse
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'touchdesigner', 'scripts'))
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')

import pygame                    # noqa: E402

import papa_config               # noqa: E402
import papa_machine as pm        # noqa: E402
import papa_media                # noqa: E402
import papa_av as av             # noqa: E402
import papa_render as render     # noqa: E402

LAST_FRAME_MARGIN_S = 0.04


class Fader:
    """Fundido lineal de un valor entre 0 y 1."""

    def __init__(self):
        self.value = self.target = 0.0
        self._rate = 0.0

    def go(self, target, seconds):
        self.target = float(target)
        if seconds <= 0:
            self.value = self.target
        else:
            self._rate = abs(self.target - self.value) / float(seconds)

    def jump(self, value):
        self.value = self.target = float(value)

    def step(self, dt):
        if self.value != self.target:
            delta = self._rate * dt
            if abs(self.target - self.value) <= delta:
                self.value = self.target
            else:
                self.value += delta if self.target > self.value else -delta


class SerialLink:
    """El puerto del Arduino (o socket://… para el simulador). Nunca lanza excepciones: si el
    puerto no está, la máquina lo nota por la falta de HB y reintenta."""

    def __init__(self, port, log):
        import serial
        self.port = port
        self.log = log
        self._last_error = None
        self.ser = serial.serial_for_url(port, 115200, timeout=0, write_timeout=0.2, do_not_open=True)
        self.open()

    def open(self):
        if self.ser.is_open:
            return
        try:
            self.ser.open()
            self._last_error = None
        except Exception as exc:
            if str(exc) != self._last_error:          # no repetir el mismo error cada 2 s
                self._last_error = str(exc)
                self.log('no pude abrir el puerto %s: %s' % (self.port, exc))

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass

    def read(self):
        data = b''
        if not self.ser.is_open:
            return data
        try:
            # socket:// dice in_waiting = 1 aunque haya más, así que se lee hasta vaciar
            while len(data) < 4096 and self.ser.in_waiting:
                data += self.ser.read(self.ser.in_waiting)
        except Exception:
            self.close()                               # desenchufado
        return data

    def send(self, line):
        if self.ser.is_open:
            try:
                self.ser.write((line + '\n').encode('ascii'))
            except Exception:
                pass


class PlayerIO(pm.NullIO):
    """Lo que la máquina pide (NullIO), hecho con OpenCV y pygame."""

    def __init__(self, cfg, shorts_dir, audio, camera, clock=time.monotonic, link=None,
                 quiet=False):
        self.cfg = cfg
        self.shorts_dir = shorts_dir
        self.audio = audio
        self.camera = camera
        self.clock = clock
        self.link = link
        self.quiet = quiet
        self.lines = []                              # registro, para las pruebas
        self.t0 = clock()
        self.clip = None
        self._clip_start = self._clip_duration = 0.0
        self.movie = render.black()
        self.camera_on = False
        self.datamosh = render.Datamosh()
        self.faders = {'show': Fader(), 'hint': Fader(), 'final': Fader(), 'mosh': Fader()}
        self.hint = render.TextOverlay(cfg.HINT_TEXT, 56)
        self.final = render.TextOverlay(cfg.FINAL_TEXT, 46)
        self._last_frame_time = clock()

    # -- lo que pide la máquina --------------------------------------------
    def log(self, message):
        line = '[%7.2fs] %s' % (self.clock() - self.t0, message)
        self.lines.append(line)
        del self.lines[:-1000]
        if not self.quiet:
            print(line, flush=True)

    def list_shorts(self):
        return papa_media.list_shorts(self.shorts_dir, self.cfg.SHORTS_EXTENSIONS)

    def _audio_path(self, path):
        extension = self.cfg.AUDIO_EXTENSION
        return os.path.splitext(path)[0] + extension if extension else path

    def preload_audio(self):
        for short in self.list_shorts():
            self.audio.load(self._audio_path(short.path))

    def _close_clip(self):
        if self.clip is not None:
            self.clip.close()
            self.clip = None

    def play_short(self, short):
        self._close_clip()
        try:
            self.clip = av.Clip(short.path)
        except IOError as exc:
            self.log('ERROR: %s' % exc)
            self.movie = render.black()
        self._clip_duration = (short.duration if short.duration and short.duration > 0
                               else self.cfg.DEFAULT_SHORT_SECONDS)
        self.audio.play(self._audio_path(short.path))
        self._clip_start = self.clock()
        self.faders['show'].go(1.0, self.cfg.SHOW_FADE_S)

    def freeze_short(self):
        if self.clip is not None:
            self.movie = self.clip.frame_at(max(0.0, self._clip_duration - LAST_FRAME_MARGIN_S))
            self._close_clip()
        self.audio.stop()

    def stop_audio(self):
        self.audio.stop()

    def show_hint(self, visible):
        self.faders['hint'].go(1.0 if visible else 0.0, self.cfg.HINT_FADE_S)

    def show_final(self, visible):
        self.faders['final'].go(1.0 if visible else 0.0, self.cfg.FINAL_FADE_S)

    def set_camera(self, on):
        self.camera_on = on
        if on:
            self.camera.start()
            self.datamosh.pulse(self.cfg.INJECT_PULSE_FRAMES)
        else:
            self.camera.stop()
        self.faders['mosh'].go(1.0 if on else 0.0, self.cfg.MOSH_FADE_S)

    def show_idle(self):
        self._close_clip()
        self.movie = render.black()
        self.audio.stop()
        self.camera.stop()
        self.camera_on = False
        self.datamosh.reset()
        for fader in self.faders.values():
            fader.jump(0.0)

    def serial_send(self, line):
        if self.link is not None:
            self.link.send(line)

    def serial_open(self):
        if self.link is not None:
            self.link.open()

    def serial_close(self):
        if self.link is not None:
            self.link.close()

    # -- un fotograma --------------------------------------------------------
    def render(self):
        now = self.clock()
        dt = max(0.0, now - self._last_frame_time)
        self._last_frame_time = now
        for fader in self.faders.values():
            fader.step(dt)
        if self.clip is not None:
            elapsed = min(now - self._clip_start, self._clip_duration - LAST_FRAME_MARGIN_S)
            self.movie = self.clip.frame_at(max(0.0, elapsed))
        mosh = None
        if self.camera_on:
            mosh = self.datamosh.step(self.movie, self.camera.read(), self.cfg.INJECT_AMOUNT,
                                      self.cfg.PLAYER_FLOW_GAIN, self.cfg.PLAYER_FPS)
        return render.compose(
            self.movie, mosh, self.faders['mosh'].value * self.cfg.MOSH_AMOUNT,
            self.faders['show'].value,
            [(self.hint, self.faders['hint'].value), (self.final, self.faders['final'].value)])


# ---------------------------------------------------------------------------- programa
KEY_LINES = {pygame.K_u: 'UP', pygame.K_c: 'DOWN'}


class Keyboard:
    """Teclas como si fueran mensajes del Arduino."""

    def __init__(self, rng):
        self.rng = rng
        self._dialing = False

    def line(self, key):
        digit = None
        if pygame.K_0 <= key <= pygame.K_9:
            digit = key - pygame.K_0
        if self._dialing and digit is not None:
            self._dialing = False
            return 'DIAL,%d' % digit
        if key == pygame.K_m:
            self._dialing = True
            return None
        if digit is not None and 1 <= digit <= 4:
            return 'HIT,%d,%d' % (digit, self.rng.randint(200, 900))
        return KEY_LINES.get(key)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--port', default=papa_config.SERIAL_PORT,
                    help='puerto del Arduino (COM3) o socket://127.0.0.1:7777 para el simulador')
    ap.add_argument('--teclado', action='store_true', help='sin Arduino: se maneja con el teclado')
    ap.add_argument('--shorts', default=os.path.join(ROOT, papa_config.SHORTS_DIR))
    ap.add_argument('--camara', default='0', help="número del dispositivo, 'prueba' o 'no' (por omisión 0)")
    ap.add_argument('--pantalla', type=int, default=0, help='monitor (0 = principal)')
    ap.add_argument('--completa', action='store_true', help='pantalla completa')
    ap.add_argument('--audio', help='nombre de la salida de audio (ver --listar-audio)')
    ap.add_argument('--listar-audio', action='store_true')
    ap.add_argument('--ambos-canales', action='store_true', help='audio también por el canal derecho')
    ap.add_argument('--sin-ventana', action='store_true', help='no abre ventana ni suena (pruebas)')
    ap.add_argument('--capturas', help='guarda una imagen en esta carpeta tras cada cambio de estado')
    ap.add_argument('--segundos', type=float, help='sale solo tras estos segundos')
    ap.add_argument('--seed', type=int)
    args = ap.parse_args(argv)
    if not args.listar_audio and not args.teclado and not args.port:
        ap.error('indica --port (Arduino o simulador) o --teclado')
    return args


def list_audio():
    from pygame._sdl2 import audio as sdl_audio
    pygame.mixer.init()
    for name in sdl_audio.get_audio_device_names(False):
        print(name)


def main(argv=None):
    args = parse_args(argv)
    if args.sin_ventana:
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
        os.environ['SDL_AUDIODRIVER'] = 'dummy'
    if args.listar_audio:
        list_audio()
        return 0

    pygame.display.init()
    flags = pygame.SCALED | pygame.FULLSCREEN if args.completa else 0
    screen = pygame.display.set_mode((render.WIDTH, render.HEIGHT), flags, display=args.pantalla)
    pygame.display.set_caption('Mi papá murió primero')
    if args.completa:
        pygame.mouse.set_visible(False)

    rng = random.Random(args.seed)
    messages = []
    log = lambda message: messages.append(message)    # hasta que exista PlayerIO
    audio = av.Audio(log, args.audio, args.ambos_canales)
    camera = av.open_camera(args.camara, log)
    link = None if args.teclado else SerialLink(args.port, log)
    io = PlayerIO(papa_config, args.shorts, audio, camera, link=link)
    for message in messages:
        io.log(message)
    audio.log = camera.log = io.log
    if link is not None:
        link.log = io.log
    io.preload_audio()

    machine = pm.Machine(papa_config, io, rng=random.Random(args.seed))
    assembler = pm.LineAssembler(False)
    keyboard = Keyboard(rng)
    machine.start()

    frames = pygame.time.Clock()
    started = time.monotonic()
    next_beat = started
    snapshot_key, snapshot_at, snapshots = None, None, 0
    running = True
    try:
        while running:
            now = time.monotonic()
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        running = False
                    elif args.teclado:
                        line = keyboard.line(event.key)
                        if line:
                            machine.on_line(line)
            if link is not None:
                for line in assembler.feed(link.read()):
                    machine.on_line(line)
            elif now >= next_beat:
                next_beat = now + 1.0
                machine.on_line('HB')                  # sin Arduino: latido fingido
            machine.tick()

            frame = io.render()
            surface = pygame.image.frombuffer(frame[:, :, ::-1].tobytes(), (render.WIDTH, render.HEIGHT), 'RGB')
            screen.blit(surface, (0, 0))
            pygame.display.flip()

            if args.capturas:
                key = (machine.state, machine.hits)
                if key != snapshot_key:
                    snapshot_key, snapshot_at = key, now + 1.7      # ya terminaron los fundidos
                if snapshot_at is not None and now >= snapshot_at:
                    snapshot_at = None
                    os.makedirs(args.capturas, exist_ok=True)
                    name = '%02d_%s_%d.png' % (snapshots, key[0], key[1])
                    pygame.image.save(surface, os.path.join(args.capturas, name))
                    snapshots += 1

            if args.segundos and now - started >= args.segundos:
                running = False
            frames.tick(papa_config.PLAYER_FPS)
    except KeyboardInterrupt:
        pass
    finally:
        io.show_idle()
        if link is not None:
            link.close()
        pygame.quit()
    return 0


if __name__ == '__main__':
    sys.exit(main())
