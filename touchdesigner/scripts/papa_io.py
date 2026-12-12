"""papa_io — adaptador de TouchDesigner. Es el ÚNICO archivo que toca operadores.

Text DAT:  papa_io
Convierte las órdenes de la máquina de estados (papa_machine) en cambios de
parámetros de la red de nodos, y los mensajes del Serial DAT en llamadas a la
máquina. Los nombres de operadores y parámetros que usa están en REQUIRED, y
`selfcheck()` comprueba que existan en tu versión de TouchDesigner.

Desde el Textport (Alt+T) puedes llamar, con  op('papa_io').module.<función>():
    selfcheck()        revisa que la red de nodos tenga todo lo necesario
    sim('UP')          inyecta un mensaje como si lo mandara el Arduino
    sim('HIT,2,500')   (también 'DOWN', 'DIAL,7', ...)
    fake_hb(True)      finge un HB por segundo, para probar sin Arduino ni simulador
    status()           imprime el estado
    send('THR,80')     manda un comando al Arduino
    restart()          reinicia la máquina (vuelve a IDLE)
"""
import os
import time
import traceback

# ---------------------------------------------------------------------------
# Acceso a los otros Text DAT. Se piden frescos cada vez para poder editarlos en marcha.
# ---------------------------------------------------------------------------
def _cfg():
    return op('papa_config').module


def _machine():
    return op('papa_machine').module


def _media():
    return op('papa_media').module


# ---------------------------------------------------------------------------
# Lo que la red de nodos debe tener (nombre, parámetros, qué tipo de operador es).
# Si en tu versión un parámetro se llama distinto, selfcheck() lo dice.
# ---------------------------------------------------------------------------
REQUIRED = [
    ('serial1',      ('active',),          'Serial DAT'),
    ('movie',        ('file', 'index'),    'Movie File In TOP (Play Mode = Specify Index, Index Unit = Seconds)'),
    ('audio_in',     ('file', 'play'),     'Audio File In CHOP'),
    ('cam_in',       ('active',),          'Video Device In TOP'),
    ('feedback',     (),                   'Feedback TOP'),
    ('inject_cross', ('cross',),           'Cross TOP'),
    ('mosh_cross',   ('cross',),           'Cross TOP'),
    ('show_level',   ('opacity',),         'Level TOP'),
    ('hint_level',   ('opacity',),         'Level TOP'),
    ('final_level',  ('opacity',),         'Level TOP'),
    ('hint_text',    ('text',),            'Text TOP'),
    ('final_text',   ('text',),            'Text TOP'),
    ('status',       (),                   'Table DAT'),
    ('log',          (),                   'Table DAT'),
    ('out',          (),                   'Null TOP (640x480)'),
]
OPTIONAL = [
    ('audio_in', ('cuepulse',), 'reinicia el audio desde el principio en cada corto'),
    ('feedback', ('resetpulse',), 'limpia el búfer de feedback al volver a IDLE'),
]

_warned = set()


def _warn(message):
    if message not in _warned:
        _warned.add(message)
        print('[papa] AVISO: ' + message)


def _set(name, par, value):
    o = op(name)
    if o is None:
        _warn('no existe el operador «%s»' % name)
        return False
    try:
        setattr(o.par, par, value)
        return True
    except Exception as exc:  # parámetro inexistente en esta versión, valor inválido...
        _warn('no pude poner %s.%s = %r (%s)' % (name, par, value, exc))
        return False


def _pulse(name, par):
    o = op(name)
    if o is None:
        return False
    try:
        getattr(o.par, par).pulse()
        return True
    except Exception as exc:
        _warn('no pude pulsar %s.%s (%s)' % (name, par, exc))
        return False


# ---------------------------------------------------------------------------
# Fundidos lineales
# ---------------------------------------------------------------------------
class Fader:
    def __init__(self, value=0.0):
        self.value = float(value)
        self.target = float(value)
        self._rate = 0.0

    def go(self, target, seconds):
        self.target = float(target)
        if seconds <= 0:
            self.value = self.target
            self._rate = 0.0
        else:
            self._rate = abs(self.target - self.value) / float(seconds)

    def jump(self, value):
        self.value = self.target = float(value)
        self._rate = 0.0

    def step(self, dt):
        if self.value != self.target:
            delta = self._rate * dt
            if abs(self.target - self.value) <= delta:
                self.value = self.target
            else:
                self.value += delta if self.target > self.value else -delta
        return self.value


# ---------------------------------------------------------------------------
# Implementación de NullIO sobre los operadores
# ---------------------------------------------------------------------------
class TDIO(_machine().NullIO):
    def __init__(self, clock):
        self.clock = clock
        self._clip = None                    # {'t0': ..., 'dur': ...} mientras avanza el video
        self._last_update = clock()
        self._faders = {'show': Fader(), 'hint': Fader(), 'final': Fader(), 'mosh': Fader()}
        self._inject_frames = 0
        self._written = {}

    # -- registro ---------------------------------------------------------------
    def log(self, message):
        stamp = time.strftime('%H:%M:%S')
        print('[papa %s] %s' % (stamp, message))
        table = op('log')
        if table is not None:
            try:
                table.appendRow([stamp, message])
                while table.numRows > _cfg().LOG_ROWS:
                    table.deleteRow(0)
            except Exception:
                pass

    def publish_status(self, status):
        table = op('status')
        if table is None:
            return
        try:
            table.clear()
            for key, value in status.items():
                table.appendRow([key, value])
        except Exception:
            pass

    # -- cortos ------------------------------------------------------------------
    def list_shorts(self):
        folder = _cfg().SHORTS_DIR
        if not os.path.isabs(folder):
            folder = os.path.join(project.folder, folder)
        return _media().list_shorts(folder, _cfg().SHORTS_EXTENSIONS)

    def play_short(self, short):
        c = _cfg()
        path = short.path.replace('\\', '/')
        duration = short.duration if short.duration and short.duration > 0 else c.DEFAULT_SHORT_SECONDS
        _set('movie', 'file', path)
        _set('movie', 'index', 0)
        self._written.pop(('movie', 'index'), None)
        self._clip = {'t0': self.clock(), 'dur': float(duration)}
        # audio: el mismo archivo (o su .wav si AUDIO_EXTENSION lo pide), desde el principio
        audio = os.path.splitext(path)[0] + c.AUDIO_EXTENSION if c.AUDIO_EXTENSION else path
        _set('audio_in', 'file', audio)
        _pulse('audio_in', 'cuepulse')
        _set('audio_in', 'play', 1)
        self._faders['show'].go(1.0, c.SHOW_FADE_S)

    def freeze_short(self):
        """La imagen se queda en el último fotograma; el audio ya terminó."""
        if self._clip is not None:
            self._write('movie', 'index', max(0.0, self._clip['dur'] - 0.04))
        self._clip = None
        _set('audio_in', 'play', 0)

    def stop_audio(self):
        _set('audio_in', 'play', 0)

    # -- letreros y cámara ----------------------------------------------------------
    def show_hint(self, visible):
        self._faders['hint'].go(1.0 if visible else 0.0, _cfg().HINT_FADE_S)

    def show_final(self, visible):
        self._faders['final'].go(1.0 if visible else 0.0, _cfg().FINAL_FADE_S)

    def set_camera(self, on):
        c = _cfg()
        _set('cam_in', 'active', 1 if on else 0)
        self._faders['mosh'].go(1.0 if on else 0.0, c.MOSH_FADE_S)
        if on:
            self._inject_frames = int(c.INJECT_PULSE_FRAMES)   # el «I-frame» de la cámara

    def show_idle(self):
        """Todo apagado y a negro, al instante."""
        self._clip = None
        self._inject_frames = 0
        for fader in self._faders.values():
            fader.jump(0.0)
        self._apply()
        _set('audio_in', 'play', 0)
        _set('cam_in', 'active', 0)
        _pulse('feedback', 'resetpulse')

    # -- serial ---------------------------------------------------------------------
    def serial_send(self, line):
        s = op('serial1')
        if s is None:
            _warn('no existe el operador «serial1»')
            return
        try:
            # Sin `terminator`, send() añade un byte nulo al final: el firmware lo guarda como
            # comienzo de la línea siguiente y desde ahí ignora todos los comandos.
            s.send(line, terminator='\n')
        except Exception as exc:
            _warn('no pude enviar %r por el puerto serial (%s)' % (line, exc))

    def serial_open(self):
        _set('serial1', 'active', 1)

    def serial_close(self):
        _set('serial1', 'active', 0)

    def set_connected(self, connected):
        pass   # el estado «conectado» sale en la tabla `status` (la publica la máquina)

    # -- por fotograma --------------------------------------------------------------
    def update(self):
        now = self.clock()
        dt = max(0.0, now - self._last_update)
        self._last_update = now
        if self._clip is not None:
            elapsed = now - self._clip['t0']
            self._write('movie', 'index', max(0.0, min(elapsed, self._clip['dur'] - 0.04)))
        for fader in self._faders.values():
            fader.step(dt)
        self._apply()

    def _write(self, name, par, value):
        if self._written.get((name, par)) != value:
            if _set(name, par, value):
                self._written[(name, par)] = value

    def _apply(self):
        c = _cfg()
        f = self._faders
        self._write('show_level', 'opacity', f['show'].value)
        self._write('hint_level', 'opacity', f['hint'].value)
        self._write('final_level', 'opacity', f['final'].value)
        self._write('mosh_cross', 'cross', f['mosh'].value * c.MOSH_AMOUNT)
        if self._inject_frames > 0:
            self._write('inject_cross', 'cross', 1.0)
            self._inject_frames -= 1
        else:
            self._write('inject_cross', 'cross', c.INJECT_AMOUNT)


# ---------------------------------------------------------------------------
# Controlador: máquina + io + ensamblador de líneas
# ---------------------------------------------------------------------------
class Controller:
    def __init__(self, clock=time.monotonic, rng=None):
        self.clock = clock
        self.io = TDIO(clock)
        m = _machine()
        self.machine = m.Machine(_cfg, self.io, clock=clock, rng=rng)
        self.assembler = m.LineAssembler(_cfg().SERIAL_MESSAGES_ARE_LINES)
        self.fake_hb = False
        self._next_fake_hb = clock()
        self._apply_static_settings()
        self.machine.start()

    def _apply_static_settings(self):
        c = _cfg()
        _set('hint_text', 'text', c.HINT_TEXT)
        _set('final_text', 'text', c.FINAL_TEXT)
        if c.SERIAL_PORT:
            _set('serial1', 'port', c.SERIAL_PORT)

    def feed(self, message):
        try:
            for line in self.assembler.feed(message):
                self.machine.on_line(line)
        except Exception:
            self._report('al procesar un mensaje serial')

    def tick(self):
        try:
            if self.fake_hb and self.clock() >= self._next_fake_hb:
                self._next_fake_hb = self.clock() + 1.0
                self.machine.on_line('HB')
            self.machine.tick()
            self.io.update()
        except Exception:
            self._report('en el ciclo por fotograma')

    def _report(self, where):
        text = traceback.format_exc()
        print('[papa] ERROR %s:\n%s' % (where, text))
        try:
            self.io.log('ERROR %s: %s' % (where, text.strip().splitlines()[-1]))
        except Exception:
            pass


_controller = None
_clock = time.monotonic


def get():
    global _controller
    if _controller is None:
        _controller = Controller(_clock)
    return _controller


# ---- puntos de entrada para los callbacks -------------------------------------------
def on_serial(message):
    """Llamado por serial_callbacks.onReceive con el texto recibido."""
    get().feed(message)


def tick():
    """Llamado por main_execute.onFrameStart, una vez por fotograma."""
    get().tick()


def stop_audio_on_exit():
    """Al cerrar TouchDesigner: que no quede sonando nada."""
    if _controller is not None:
        _controller.io.stop_audio()


# ---- utilidades para el operador (Textport) -------------------------------------------
def restart():
    global _controller
    if _controller is not None:
        _controller.io.show_idle()
    _controller = None
    get()


def sim(*lines):
    """Inyecta mensajes como si los hubiera enviado el Arduino."""
    for line in lines:
        get().feed(line)


def fake_hb(on=True):
    get().fake_hb = bool(on)


def send(line):
    get().io.serial_send(line)


def status():
    for key, value in get().machine.status().items():
        print('%14s : %s' % (key, value))


def selfcheck():
    """Comprueba que la red de nodos tiene lo que este software necesita."""
    ok = True
    print('=== papa selfcheck ===')
    for dat in ('papa_config', 'papa_machine', 'papa_media', 'papa_io'):
        if op(dat) is None:
            print('  ✘ falta el Text DAT «%s»' % dat)
            ok = False
    for name, params, what in REQUIRED:
        o = op(name)
        if o is None:
            print('  ✘ falta «%s»  (%s)' % (name, what))
            ok = False
            continue
        missing = [p for p in params if not hasattr(o.par, p)]
        if missing:
            print('  ✘ «%s» no tiene el parámetro %s  (%s)' % (name, ', '.join(missing), what))
            ok = False
        else:
            print('  ✔ %s' % name)
    for name, params, why in OPTIONAL:
        o = op(name)
        if o is not None:
            for p in params:
                if not hasattr(o.par, p):
                    print('  · «%s» no tiene %s (opcional: %s)' % (name, p, why))
    o = op('out')
    c = _cfg()
    if o is not None and hasattr(o, 'width'):
        if (o.width, o.height) != (c.OUTPUT_WIDTH, c.OUTPUT_HEIGHT):
            print('  ✘ «out» es %dx%d y debe ser %dx%d' % (o.width, o.height, c.OUTPUT_WIDTH, c.OUTPUT_HEIGHT))
            ok = False
    shorts = TDIO(time.monotonic).list_shorts()
    if not shorts:
        print('  ✘ no hay cortos en %s' % c.SHORTS_DIR)
        ok = False
    else:
        print('  ✔ %d cortos en %s' % (len(shorts), c.SHORTS_DIR))
        for s in shorts:
            print('      %-24s %s' % (s.name, '%.1f s' % s.duration if s.duration else 'duración desconocida'))
    print('=== %s ===' % ('TODO LISTO' if ok else 'HAY PROBLEMAS: revisa la guía'))
    return ok
