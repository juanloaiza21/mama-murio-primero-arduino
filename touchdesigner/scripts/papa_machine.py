"""papa_machine — máquina de estados de «Mi papá murió primero». Python PURO.

Text DAT:  papa_machine
No importa nada de TouchDesigner: todo lo que toca la imagen, el audio o el
puerto serial pasa por el objeto `io` (ver la clase NullIO). Por eso se prueba
en el PC con un reloj falso (touchdesigner/tests/).

Estados:
    IDLE     teléfono colgado, pantalla en negro.
    PLAYING  suena un corto.
    WAITING  el corto terminó: imagen detenida y letrero GOLPEA LA TV.
    FINAL    inscripción final en pantalla.
"""
import random
import time

IDLE, PLAYING, WAITING, FINAL = 'IDLE', 'PLAYING', 'WAITING', 'FINAL'

# Un «corto» es cualquier objeto con .path, .name y .duration (segundos o None);
# papa_media.Short es el que se usa en TouchDesigner.


# ---------------------------------------------------------------------------
# GANCHO DEL DISCO — vacío por ahora.
# El efecto del disco todavía no está definido. Cada dígito marcado llega aquí
# (después de registrarse en el log). Se puede reemplazar sin tocar la máquina.
# ---------------------------------------------------------------------------
def on_dial(digit):
    """digit: entero 0 a 9."""
    pass


class LineAssembler:
    """Convierte lo que entrega el Serial DAT en líneas completas.

    messages_are_lines=True : cada mensaje ya trae líneas completas, con o sin salto
                              al final (formato «One Per Line» del DAT).
    messages_are_lines=False: el texto puede llegar partido; el último fragmento sin
                              salto de línea se guarda hasta que llegue el resto.
    """

    def __init__(self, messages_are_lines=True):
        self.messages_are_lines = messages_are_lines
        self._pending = ''

    def feed(self, text):
        if isinstance(text, (bytes, bytearray)):
            text = bytes(text).decode('ascii', errors='replace')
        text = (self._pending + (text or '')).replace('\r', '\n')
        pieces = text.split('\n')
        self._pending = ''
        if not self.messages_are_lines:
            self._pending = pieces.pop()        # lo que quedó sin terminar
        return [p.strip() for p in pieces if p.strip()]


class NullIO:
    """Lo que la máquina necesita del mundo exterior. En TouchDesigner lo implementa
    papa_io.TDIO; en las pruebas, un registrador."""

    def log(self, message): pass
    def list_shorts(self): return []            # lista de cortos (.path .name .duration)
    def show_idle(self): pass                   # todo apagado: negro, sin audio, sin cámara
    def play_short(self, short): pass           # empieza el corto (imagen y audio) desde cero
    def freeze_short(self): pass                # la imagen se queda en el último fotograma
    def stop_audio(self): pass
    def show_hint(self, visible): pass          # letrero GOLPEA LA TV
    def set_camera(self, on): pass              # entra / sale la cámara con datamoshing
    def show_final(self, visible): pass         # inscripción final
    def serial_send(self, line): pass           # una línea hacia el Arduino (sin \n)
    def serial_open(self): pass
    def serial_close(self): pass
    def set_connected(self, connected): pass    # indicador para el operador
    def publish_status(self, status): pass      # dict con el estado, para el panel


class Machine:
    def __init__(self, cfg, io, clock=time.monotonic, rng=None, dial_hook=None):
        """cfg: módulo/objeto con los números de papa_config, o una función que lo
        devuelva (así se leen frescos cada vez y se pueden editar en marcha)."""
        self._cfg = cfg if callable(cfg) else (lambda: cfg)
        self.io = io
        self.clock = clock
        self.rng = rng or random.Random()
        self.dial_hook = dial_hook or on_dial

        self.state = IDLE
        self.hits = 0
        self.camera_on = False
        self.connected = False
        self.last_short = None          # ruta del último corto (no se repite dos veces seguidas)
        self.current_short = None
        self.last_raw = None
        self.arduino_cfg = None

        self._last_hb = None
        self._short_ends_at = None
        self._wait_since = None
        self._final_until = None
        self._next_retry = None
        self._reopen_at = None
        self._last_status = float('-inf')
        self._last_snapshot = None

    @property
    def c(self):
        return self._cfg()

    # ------------------------------------------------------------------ arranque
    def start(self):
        now = self.clock()
        self._next_retry = now + self.c.RECONNECT_S
        self.io.set_connected(False)
        self.io.show_idle()
        self._publish(force=True)

    # ------------------------------------------------------------------ entrada serial
    def on_line(self, text):
        line = text.strip()
        if not line:
            return
        parts = line.split(',')
        kind = parts[0].strip().upper()
        try:
            if kind == 'HB':
                self._alive()
            elif kind == 'READY':
                self._alive()
                self.io.log('Arduino listo (READY)')
                if self.state != IDLE:
                    self._to_idle('el Arduino se reinició')
            elif kind == 'UP':
                self._on_up()
            elif kind == 'DOWN':
                self._on_down()
            elif kind == 'HIT':
                sensor, force = int(parts[1]), int(parts[2])
                if not (1 <= sensor <= 4 and 0 <= force <= 1023):
                    raise ValueError('fuera de rango')
                self._on_hit(sensor, force)
            elif kind == 'DIAL':
                digit = int(parts[1])
                if not 0 <= digit <= 9:
                    raise ValueError('fuera de rango')
                self._on_dial(digit)
            elif kind == 'RAW':
                values = [int(v) for v in parts[1:]]
                if len(values) != 4:
                    raise ValueError('RAW necesita 4 valores')
                self.last_raw = values
            elif kind == 'CFG':
                self.arduino_cfg = [int(v) for v in parts[1:4]]
                self.io.log('Arduino CFG thr=%s lock=%s win=%s' % tuple(self.arduino_cfg))
            elif kind in ('OK', 'ERR'):
                self.io.log('Arduino: ' + line)
            else:
                self.io.log('mensaje desconocido del Arduino: %r' % line)
        except (ValueError, IndexError):
            self.io.log('mensaje inválido del Arduino: %r' % line)
        self._publish()

    # ------------------------------------------------------------------ tiempo
    def tick(self):
        now = self.clock()

        # Conexión
        if self.connected:
            if now - self._last_hb > self.c.HB_TIMEOUT_S:
                self._lost(now)
        else:
            self._retry(now)

        # Temporizadores de la experiencia
        if self.state == PLAYING:
            if now >= self._short_ends_at:
                self._short_finished(now)
        elif self.state == WAITING:
            if now - self._wait_since >= self.c.IDLE_TIMEOUT_S:
                self._to_idle('%s s sin golpes' % self.c.IDLE_TIMEOUT_S)
        elif self.state == FINAL:
            if now >= self._final_until:
                self._to_idle('terminó la inscripción final')

        self._publish()

    # ------------------------------------------------------------------ conexión
    def _alive(self):
        self._last_hb = self.clock()
        if not self.connected:
            self.connected = True
            self._reopen_at = None
            self._next_retry = None
            self.io.set_connected(True)
            self.io.log('Arduino CONECTADO')
            self.io.serial_send('GET')          # solo para dejar su configuración en el log

    def _lost(self, now):
        self.connected = False
        self.io.set_connected(False)
        self.io.log('Arduino DESCONECTADO: %s s sin HB' % self.c.HB_TIMEOUT_S)
        self._to_idle('Arduino desconectado')
        self._next_retry = now + self.c.RECONNECT_S
        self._reopen_at = None

    def _retry(self, now):
        """Cada RECONNECT_S: cerrar el puerto y, un instante después, abrirlo otra vez.
        (Hace falta en dos pasos para que el Serial DAT lo note.)"""
        if self._reopen_at is not None:
            if now >= self._reopen_at:
                self._reopen_at = None
                self.io.serial_open()
        elif self._next_retry is not None and now >= self._next_retry:
            self.io.log('reintentando abrir el puerto serial')
            self.io.serial_close()
            self._reopen_at = now + min(0.2, self.c.RECONNECT_S / 2.0)
            # Se agenda sobre el calendario (no desde «ahora») para que no se acumule
            # un fotograma de retraso en cada ciclo.
            self._next_retry += self.c.RECONNECT_S
            if self._next_retry <= now:
                self._next_retry = now + self.c.RECONNECT_S

    # ------------------------------------------------------------------ eventos
    def _on_up(self):
        if self.state != IDLE:
            self.io.log('UP ignorado: ya hay una sesión en curso')
            return
        self.io.log('teléfono descolgado: empieza la sesión')
        self.hits = 0
        self.camera_on = False
        self._start_short()

    def _on_down(self):
        if self.state == IDLE:
            self.io.log('DOWN (ya estaba en IDLE)')
        else:
            self._to_idle('el visitante colgó')

    def _on_hit(self, sensor, force):
        if self.state not in (PLAYING, WAITING):
            self.io.log('golpe ignorado en %s (sensor %d, fuerza %d)' % (self.state, sensor, force))
            return
        self.hits += 1
        c = self.c
        self.io.log('golpe %d (sensor %d, fuerza %d)' % (self.hits, sensor, force))
        if self.hits >= c.HITS_TO_CAMERA + c.HITS_TO_FINAL:
            self._go_final()
            return
        if self.hits >= c.HITS_TO_CAMERA and not self.camera_on:
            self.camera_on = True
            self.io.log('entra la cámara con datamoshing')
            self.io.set_camera(True)
        self._start_short()                     # cada golpe cambia a otro corto

    def _on_dial(self, digit):
        self.io.log('DIAL %d' % digit)
        self.dial_hook(digit)

    # ------------------------------------------------------------------ transiciones
    def _pick_short(self):
        shorts = list(self.io.list_shorts())
        if not shorts:
            return None
        pool = [s for s in shorts if s.path != self.last_short] or shorts
        return self.rng.choice(pool)

    def _start_short(self):
        now = self.clock()
        short = self._pick_short()
        self.state = PLAYING
        self._wait_since = None
        self.io.show_hint(False)
        if short is None:
            self.io.log('ERROR: no hay cortos en %s' % self.c.SHORTS_DIR)
            self.current_short = None
            self._short_ends_at = now           # termina al instante: se pasa a esperar golpes
            self.io.freeze_short()
            return
        duration = short.duration if short.duration and short.duration > 0 else self.c.DEFAULT_SHORT_SECONDS
        if not short.duration:
            self.io.log('aviso: no se pudo leer la duración de %s; se usan %s s'
                        % (short.name, self.c.DEFAULT_SHORT_SECONDS))
        self.last_short = short.path
        self.current_short = short
        self._short_ends_at = now + duration
        self.io.log('corto: %s (%.1f s)' % (short.name, duration))
        self.io.play_short(short)

    def _short_finished(self, now):
        self.state = WAITING
        self._wait_since = now
        self.io.log('el corto terminó: se espera un golpe')
        self.io.freeze_short()
        self.io.show_hint(True)

    def _go_final(self):
        now = self.clock()
        if not self.camera_on:
            self.camera_on = True
            self.io.set_camera(True)
        self.state = FINAL
        self._final_until = now + self.c.FINAL_HOLD_S
        self._wait_since = None
        self.io.log('inscripción final (%s s)' % self.c.FINAL_HOLD_S)
        self.io.show_hint(False)
        self.io.show_final(True)
        if self.c.FINAL_MUTE_AUDIO:
            self.io.stop_audio()

    def _to_idle(self, reason):
        if self.state != IDLE or self.camera_on:
            self.io.log('reinicio a IDLE: %s' % reason)
        self.state = IDLE
        self.hits = 0
        self.camera_on = False
        self.current_short = None
        self._short_ends_at = self._wait_since = self._final_until = None
        self.io.show_idle()

    # ------------------------------------------------------------------ estado para el panel
    def status(self):
        now = self.clock()
        left = None
        if self.state == PLAYING and self._short_ends_at is not None:
            left = max(0.0, self._short_ends_at - now)
        elif self.state == WAITING and self._wait_since is not None:
            left = max(0.0, self.c.IDLE_TIMEOUT_S - (now - self._wait_since))
        elif self.state == FINAL and self._final_until is not None:
            left = max(0.0, self._final_until - now)
        return {
            'state': self.state,
            'hits': self.hits,
            'camera': int(self.camera_on),
            'arduino': 'conectado' if self.connected else 'DESCONECTADO',
            'short': self.current_short.name if self.current_short else '',
            'seconds_left': '' if left is None else '%.1f' % left,
            'raw': '' if not self.last_raw else ','.join(str(v) for v in self.last_raw),
        }

    def _publish(self, force=False):
        """Publica el estado para el panel: al instante si cambió algo importante, y si
        no, cada STATUS_PERIOD_S (para que avance la cuenta atrás)."""
        now = self.clock()
        snapshot = (self.state, self.hits, self.camera_on, self.connected, self.current_short)
        if force or snapshot != self._last_snapshot or now - self._last_status >= self.c.STATUS_PERIOD_S:
            self._last_status = now
            self._last_snapshot = snapshot
            self.io.publish_status(self.status())
