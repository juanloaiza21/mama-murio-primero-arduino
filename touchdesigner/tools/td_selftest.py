"""Prueba automática DENTRO de TouchDesigner, sin tocar la interfaz.

Se ejecuta con exec() desde un DAT de arranque (ver tools/run_td_selftest.ps1). Espera que
existan REPO (raíz del repositorio) y OUT (carpeta de salida). Hace, en orden:

  1. build_network.py: arma la red y vuelca los parámetros reales (OUT/build.txt).
  2. Recorre una sesión simulada (READY, UP, golpes, inscripción, DOWN, fin de corto) con
     papa_io.sim(), y en cada paso guarda una imagen de `out` (OUT/NN_nombre.png) y anota
     el estado de los operadores (OUT/session.txt).
  3. Cierra TouchDesigner.

No prueba: el Serial DAT con un puerto real, el audio audible, la cámara real ni el televisor.
"""
import os
import traceback

_log = []


def note(msg):
    _log.append(str(msg))
    print(msg)


def flush():
    with open(os.path.join(OUT, 'session.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(_log))


try:
    LOG = os.path.join(OUT, 'build.txt')
    exec(open(os.path.join(REPO, 'touchdesigner', 'tools', 'build_network.py'), encoding='utf-8').read())
except Exception:
    note('✘ build_network falló:\n' + traceback.format_exc())

papa = op('/project1/papa')
_state = {'i': 0}


def snap(name):
    o = papa.op('out')
    try:
        o.save(os.path.join(OUT, '%02d_%s.png' % (_state['i'], name)).replace('\\', '/'))
        _state['i'] += 1
    except Exception as exc:
        note('✘ no pude guardar %s: %s' % (name, exc))


def report(title):
    m = papa.op('papa_io').module
    note('')
    note('##### ' + title)
    try:
        st = m.get().machine.status()
        note('estado máquina: ' + ', '.join('%s=%s' % kv for kv in st.items()))
    except Exception as exc:
        note('✘ status: %s' % exc)
    for name, pars in (('movie', ('file', 'index')), ('audio_in', ('file', 'play')), ('cam_in', ('active',)),
                       ('show_level', ('opacity',)), ('hint_level', ('opacity',)),
                       ('final_level', ('opacity',)), ('mosh_cross', ('cross',)), ('inject_cross', ('cross',))):
        o = papa.op(name)
        if o is None:
            continue
        vals = []
        for p in pars:
            try:
                vals.append('%s=%r' % (p, getattr(o.par, p).eval()))
            except Exception as exc:
                vals.append('%s=?(%s)' % (p, exc))
        note('  %-13s %s' % (name, '  '.join(vals)))
    for name in ('movie', 'out', 'cam_in', 'cam_fit', 'flow', 'disp', 'mosh_buf', 'final_text'):
        o = papa.op(name)
        if o is not None:
            try:
                note('  %-10s %dx%d  errores: %s' % (name, o.width, o.height, o.errors() or '-'))
            except Exception as exc:
                note('  %s ?: %s' % (name, exc))
    ai = papa.op('audio_in')
    if ai is not None:
        try:
            note('  audio_in   canales=%d muestras=%d frecuencia=%s nombres=%s errores: %s' % (
                ai.numChans, ai.numSamples, ai.rate, [c.name for c in ai.chans()], ai.errors() or '-'))
        except Exception as exc:
            note('  audio_in ?: %s' % exc)
    ao = papa.op('audio_out')
    if ao is not None:
        try:
            note('  audio_out  errores: %s' % (ao.errors() or '-'))
        except Exception:
            pass
    flush()


def sim(*lines):
    papa.op('papa_io').module.sim(*lines)


# (frames de espera ANTES del paso, función)
def s_up():
    papa.op('papa_io').module.fake_hb(True)
    sim('READY', 'UP')


STEPS = [
    (5, lambda: note('--- serial1 ---') or note('puertos disponibles: %s' % [
        n for n in getattr(papa.op('serial1').par.port, 'menuNames', [])])),
    (5, s_up),
    (120, lambda: (report('tras UP (corto 1 debe verse y estar activo)'), snap('up'))),
    (180, lambda: (report('3 s después (index debe haber avanzado)'), snap('up_later'))),
    (5, lambda: sim('HIT,2,500')),
    (90, lambda: (report('golpe 1 (otro corto)'), snap('hit1'))),
    (5, lambda: sim('HIT,3,500')),
    (120, lambda: (report('golpe 2 (entra la cámara con datamoshing)'), snap('hit2_camera'))),
    (5, lambda: sim('HIT,1,500')),
    (60, lambda: (report('golpe 3'), snap('hit3'))),
    (5, lambda: sim('HIT,4,500')),
    (150, lambda: (report('golpe 4 (inscripción final, audio cortado)'), snap('final'))),
    (5, lambda: sim('DOWN')),
    (30, lambda: (report('tras DOWN (todo a negro)'), snap('down'))),
    (5, lambda: sim('UP')),
    (780, lambda: (report('13 s tras UP: el corto debe haber terminado y mostrarse GOLPEA LA TV'), snap('hint'))),
    (5, lambda: sim('DOWN')),
    (30, lambda: (report('final'), flush(), project.quit(force=True))),
]


def run_step(k):
    if k >= len(STEPS):
        return
    delay, fn = STEPS[k]
    def go():
        try:
            fn()
        except Exception:
            note('✘ paso %d falló:\n%s' % (k, traceback.format_exc()))
            flush()
        run_step(k + 1)
    run('args[0]()', go, delayFrames=delay)


note('=== sesión simulada dentro de TouchDesigner ===')
flush()
run_step(0)
