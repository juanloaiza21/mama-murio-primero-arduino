"""Arma la red de nodos de GUIA_RED_NODOS.md dentro de TouchDesigner, y deja un informe.

NO se ejecuta con python normal: se ejecuta DENTRO de TouchDesigner (Textport, Alt+T):

    REPO = r'C:\\ruta\\al\\repositorio'; LOG = r'C:\\ruta\\informe.txt'
    exec(open(REPO + r'\\touchdesigner\\tools\\build_network.py', encoding='utf-8').read())

Crea /project1/papa con todos los operadores de la guía, los conecta, pega los scripts de
touchdesigner/scripts/ en sus DATs, vuelca los nombres REALES de los parámetros de los
operadores delicados y ejecuta selfcheck(). Todo lo que no coincide con la guía queda marcado
con ✘ en el informe LOG. No guarda el proyecto.
"""
import contextlib
import io
import os
import traceback

_lines = []


def say(msg):
    _lines.append(str(msg))
    print(msg)


def make(parent_, typename, name):
    try:
        o = parent_.create(eval(typename), name)
        return o
    except Exception as exc:
        say('✘ no pude crear %s (%s): %s' % (name, typename, exc))
        return None


def setp(o, par, value):
    """Pone un parámetro; si no existe o el valor no vale, lo dice y muestra los parecidos."""
    if o is None:
        return False
    try:
        p = getattr(o.par, par)
        if p is None:
            raise AttributeError(par)
        p.val = value
        return True
    except Exception as exc:
        near = [q.name for q in o.pars() if par[:3].lower() in q.name.lower()]
        say('✘ %s.%s = %r no se pudo (%s). Parecidos: %s' % (o.name, par, value, exc, near))
        return False


def wire(dst, src, index=0):
    try:
        dst.inputConnectors[index].connect(src)
    except Exception as exc:
        say('✘ no pude conectar %s -> %s[%d]: %s' % (getattr(src, 'name', src), getattr(dst, 'name', dst), index, exc))


def dump(o, only=None):
    """Lista los parámetros reales de un operador (y los valores de los menús)."""
    if o is None:
        return
    say('--- parámetros de %s (%s) ---' % (o.name, o.OPType))
    for p in o.pars():
        if only and not any(k in p.name.lower() for k in only):
            continue
        extra = ''
        if getattr(p, 'isMenu', False):
            extra = ' menú=%s' % list(p.menuNames)
        say('  %s  [%s]%s' % (p.name, p.label, extra))


try:
    say('TouchDesigner %s build %s' % (app.version, app.build))
    root = op('/project1')
    old = root.op('papa')
    if old is not None:
        old.destroy()
    papa = make(root, 'baseCOMP', 'papa')

    # -- scripts ---------------------------------------------------------------------
    scripts = os.path.join(REPO, 'touchdesigner', 'scripts')
    for fname, dname, typ in [('papa_config.py', 'papa_config', 'textDAT'),
                              ('papa_machine.py', 'papa_machine', 'textDAT'),
                              ('papa_media.py', 'papa_media', 'textDAT'),
                              ('papa_io.py', 'papa_io', 'textDAT'),
                              ('serial_callbacks.py', 'serial_callbacks', 'textDAT'),
                              ('main_execute.py', 'main_execute', 'executeDAT')]:
        d = make(papa, typ, dname)
        if d is not None:
            text = open(os.path.join(scripts, fname), encoding='utf-8').read()
            if dname == 'papa_config':
                # el .toe no está en el repositorio: la carpeta de cortos va absoluta
                text = text.replace("SHORTS_DIR = 'media/shorts'",
                                    "SHORTS_DIR = %r" % os.path.join(REPO, 'media', 'shorts').replace('\\', '/'))
            d.text = text
    setp(papa.op('main_execute'), 'framestart', True)

    # -- serial ----------------------------------------------------------------------
    s = make(papa, 'serialDAT', 'serial1')
    dump(s)
    setp(s, 'baudrate', 115200)
    setp(s, 'callbacks', 'serial_callbacks')

    # -- video -----------------------------------------------------------------------
    mv = make(papa, 'moviefileinTOP', 'movie')
    dump(mv, ['play', 'index', 'unit', 'file', 'cue', 'loop', 'extend'])
    for par, val in (('playmode', 'specify'), ('unit', 'seconds')):
        try:
            p = getattr(mv.par, par)
            names = list(p.menuNames)
            say('movie.%s menú: %s' % (par, names))
            hit = [n for n in names if val in n.lower()]
            if hit:
                p.val = hit[0]
                say('  movie.%s = %s ✔' % (par, hit[0]))
            else:
                say('  ✘ ninguna opción de movie.%s contiene %r' % (par, val))
        except Exception as exc:
            say('✘ movie.%s: %s' % (par, exc))
    setp(mv, 'play', 0)

    cam = make(papa, 'videodeviceinTOP', 'cam_in')
    dump(cam, ['active', 'device', 'resolution'])
    setp(cam, 'active', 0)
    fit = make(papa, 'fitTOP', 'cam_fit')
    wire(fit, cam)
    dump(fit, ['res', 'fit', 'output'])

    flow = make(papa, 'opticalflowTOP', 'flow')
    wire(flow, mv)
    fb = make(papa, 'feedbackTOP', 'feedback')
    wire(fb, fit)
    dump(fb)
    disp = make(papa, 'displaceTOP', 'disp')
    wire(disp, fb, 0)
    wire(disp, flow, 1)
    dump(disp)
    inj = make(papa, 'crossTOP', 'inject_cross')
    wire(inj, disp, 0)
    wire(inj, fit, 1)
    buf = make(papa, 'nullTOP', 'mosh_buf')
    wire(buf, inj)
    setp(fb, 'top', 'mosh_buf')
    mc = make(papa, 'crossTOP', 'mosh_cross')
    wire(mc, mv, 0)
    wire(mc, buf, 1)
    dump(mc, ['cross'])

    # -- letreros --------------------------------------------------------------------
    ht = make(papa, 'textTOP', 'hint_text')
    ft = make(papa, 'textTOP', 'final_text')
    dump(ft, ['wrap', 'text', 'font', 'align', 'bg', 'res'])
    for t in (ht, ft):
        setp(t, 'resolutionw', 640)
        setp(t, 'resolutionh', 480)
    hl = make(papa, 'levelTOP', 'hint_level')
    wire(hl, ht)
    fl = make(papa, 'levelTOP', 'final_level')
    wire(fl, ft)
    dump(hl, ['opacity'])

    # -- composición -----------------------------------------------------------------
    sl = make(papa, 'levelTOP', 'show_level')
    wire(sl, mc)
    bg = make(papa, 'constantTOP', 'bg_black')
    setp(bg, 'resolutionw', 640)
    setp(bg, 'resolutionh', 480)
    for par in ('outputresolution',):
        try:
            getattr(bg.par, par).val = 'custom'
        except Exception as exc:
            say('✘ bg_black.%s: %s (menú: %s)' % (par, exc, [q.name for q in bg.pars() if 'res' in q.name]))
    oh = make(papa, 'overTOP', 'over_hint')
    wire(oh, hl, 0)
    wire(oh, sl, 1)
    of = make(papa, 'overTOP', 'over_final')
    wire(of, fl, 0)
    wire(of, oh, 1)
    ob = make(papa, 'overTOP', 'over_bg')
    wire(ob, of, 0)
    wire(ob, bg, 1)
    out = make(papa, 'nullTOP', 'out')
    wire(out, ob)

    win = make(papa, 'windowCOMP', 'tv_window')
    dump(win, ['winop', 'win', 'borders', 'monitor'])
    setp(win, 'winop', 'out')
    setp(win, 'winw', 640)
    setp(win, 'winh', 480)

    # -- audio -----------------------------------------------------------------------
    ai = make(papa, 'audiofileinCHOP', 'audio_in')
    dump(ai)
    ao = make(papa, 'audiodeviceoutCHOP', 'audio_out')
    wire(ao, ai)
    dump(ao, ['device', 'volume', 'left', 'right', 'channel'])

    # -- tablas ----------------------------------------------------------------------
    make(papa, 'tableDAT', 'status')
    make(papa, 'tableDAT', 'log')

    # -- selfcheck -------------------------------------------------------------------
    say('')
    buf_out = io.StringIO()
    with contextlib.redirect_stdout(buf_out):
        try:
            papa.op('papa_io').module.selfcheck()
        except Exception:
            print(traceback.format_exc())
    say(buf_out.getvalue())
except Exception:
    say('✘ ERROR en build_network:\n' + traceback.format_exc())

try:
    with open(LOG, 'w', encoding='utf-8') as f:
        f.write('\n'.join(_lines))
except Exception as exc:
    print('no pude escribir el informe: %s' % exc)
