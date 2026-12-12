"""papa_config — TODA la configuración de «Mi papá murió primero» en un solo lugar.

Text DAT:  papa_config
Se puede editar con la instalación en marcha: los valores se leen cada vez que
se necesitan (los de la máquina de estados, al instante).
"""

# ---------------------------------------------------------------------------
# Recorrido de la experiencia
# ---------------------------------------------------------------------------
HITS_TO_CAMERA = 2     # en este golpe entra la cámara con datamoshing
HITS_TO_FINAL = 2      # golpes DESPUÉS de la cámara hasta la inscripción final
                       # (con 2 y 2: la inscripción aparece en el golpe nº 4)
IDLE_TIMEOUT_S = 10    # segundos sin golpes (esperando golpes) antes de reiniciar a IDLE.
                       # No cuenta mientras corre un corto.
FINAL_HOLD_S = 10      # segundos que se mantiene la inscripción final antes de reiniciar

# ---------------------------------------------------------------------------
# Conexión con el Arduino
# ---------------------------------------------------------------------------
HB_TIMEOUT_S = 3       # sin HB durante este tiempo = Arduino desconectado
RECONNECT_S = 2        # cada cuántos segundos se reintenta abrir el puerto
                       # (La velocidad, 115200, se fija en el propio Serial DAT.)
SERIAL_PORT = None     # None = usar el que ya tiene el Serial DAT. Ejemplos:
                       #   '/tmp/ttyPAPA_TD'  (simulador con socat, Linux/macOS)
                       #   'COM10'            (simulador con com0com, Windows)
# True : cada mensaje del Serial DAT es una o varias líneas completas (formato
#        «One Per Line» del DAT). Lo normal.
# False: los mensajes pueden llegar partidos; se juntan hasta ver un salto de línea.
SERIAL_MESSAGES_ARE_LINES = True

# ---------------------------------------------------------------------------
# Medios
# ---------------------------------------------------------------------------
SHORTS_DIR = 'media/shorts'        # relativa a la carpeta del .toe (project.folder)
SHORTS_EXTENSIONS = ('.mp4', '.mov', '.m4v')
DEFAULT_SHORT_SECONDS = 20         # si no se puede leer la duración de un corto
# None = el audio sale del propio archivo de video. Si tu versión de TouchDesigner no
# lee el audio de un .mp4, extráelo con  tools/extract_audio.sh  y pon aquí '.wav':
# se usará corto_01.wav junto a corto_01.mp4.
AUDIO_EXTENSION = None
OUTPUT_WIDTH = 640                 # la salida va al televisor de tubo, 4:3.
OUTPUT_HEIGHT = 480                # Solo la verifica selfcheck(): la resolución se fija en el TOP `out`.

# ---------------------------------------------------------------------------
# Textos
# ---------------------------------------------------------------------------
HINT_TEXT = 'GOLPEA LA TV'
FINAL_TEXT = '¿Quién serías ahora si hubieras muerto hace 10 años?'

# ---------------------------------------------------------------------------
# Imagen y audio
# ---------------------------------------------------------------------------
FINAL_MUTE_AUDIO = True    # al aparecer la inscripción, el audio del corto se corta
                           # (la pregunta cae en silencio; confirmado 12/12/2026). False = sigue.
SHOW_FADE_S = 0.25         # fundido de entrada desde el negro al empezar un corto
HINT_FADE_S = 0.30         # fundido del letrero GOLPEA LA TV
FINAL_FADE_S = 1.50        # fundido de la inscripción final
MOSH_FADE_S = 1.00         # cuánto tarda en entrar el efecto de cámara con datamoshing

# Datamoshing (ver la guía): 1.0 = solo se ve la imagen arrastrada; menos deja pasar
# parte del video limpio.
MOSH_AMOUNT = 0.90
# Cuánto «refresca» la cámara el búfer de feedback en cada fotograma. Muy bajo = la
# imagen de cámara se queda arrastrada mucho tiempo; alto = se ve más limpia.
INJECT_AMOUNT = 0.03
# Fotogramas con inyección total de la cámara (el «I-frame») cuando entra la cámara.
# Cubre el arranque de la cámara, que tarda unos fotogramas en dar imagen.
INJECT_PULSE_FRAMES = 6

# Solo para el reproductor en Python (player/papa_player.py); TouchDesigner no los usa.
PLAYER_FPS = 30            # fotogramas por segundo de la salida
PLAYER_FLOW_GAIN = 1.0     # cuánto arrastra el movimiento del corto a la cámara (0 = nada)

# ---------------------------------------------------------------------------
# Registro
# ---------------------------------------------------------------------------
LOG_ROWS = 300             # filas que guarda la tabla `log`
STATUS_PERIOD_S = 0.25     # cada cuánto se refresca la tabla `status`
