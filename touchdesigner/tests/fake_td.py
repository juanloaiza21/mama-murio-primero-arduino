"""TouchDesigner de mentira, lo justo para ejecutar los scripts de los Text DAT en el PC.

NO sustituye a TouchDesigner: solo permite cazar errores de MI código (nombres mal
escritos, lógica del adaptador). Que los parámetros de la guía existan de verdad en
tu versión lo comprueba papa_io.selfcheck() dentro de TouchDesigner.

Como en TouchDesigner, asignar a un parámetro que no existe lanza un error.
"""
import os
import types

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts')


class FakePar:
    def __init__(self, name, value=0):
        self.name = name
        self.val = value
        self.pulses = 0

    def pulse(self):
        self.pulses += 1

    def eval(self):
        return self.val


class FakeParCollection:
    def __init__(self, names):
        object.__setattr__(self, '_p', {n: FakePar(n) for n in names})
        object.__setattr__(self, 'writes', [])

    def __getattr__(self, name):
        try:
            return self._p[name]
        except KeyError:
            raise AttributeError("Unknown parameter '%s'" % name)

    def __setattr__(self, name, value):
        if name not in self._p:
            raise AttributeError("Unknown parameter '%s'" % name)
        self._p[name].val = value
        self.writes.append((name, value))


class FakeOp:
    def __init__(self, td, name, params=(), width=None, height=None, loader=None):
        self.td, self.name = td, name
        self.par = FakeParCollection(params)
        self.sent = []
        self.rows = []
        self.width, self.height = width, height
        self._loader = loader
        self._module = None

    # DAT de tabla
    @property
    def numRows(self):
        return len(self.rows)

    def appendRow(self, row):
        self.rows.append(list(row))

    def deleteRow(self, i):
        del self.rows[i]

    def clear(self):
        self.rows = []

    def table(self):
        return {r[0]: r[1] for r in self.rows}

    # Serial DAT. Como en TouchDesigner: sin `terminator`, se añade un byte nulo.
    def send(self, *messages, terminator='\0'):
        for message in messages:
            self.sent.append(message + terminator)

    # Text DAT con código Python
    @property
    def module(self):
        if self._module is None:
            self._module = self._loader()
        return self._module


class FakeTD:
    def __init__(self, project_folder):
        self.ops = {}
        self.project = types.SimpleNamespace(folder=project_folder)

    def op(self, name):
        return self.ops.get(name)

    def add(self, name, params=(), **kw):
        self.ops[name] = FakeOp(self, name, params, **kw)
        return self.ops[name]

    def add_script(self, name, filename=None):
        """Registra un Text DAT cuyo contenido es scripts/<filename>.py."""
        filename = filename or name
        path = os.path.join(SCRIPTS, filename + '.py')

        def load():
            module = types.ModuleType(name)
            module.op = self.op
            module.project = self.project
            module.debug = print
            with open(path, encoding='utf-8') as f:
                exec(compile(f.read(), path, 'exec'), module.__dict__)
            return module

        self.ops[name] = FakeOp(self, name, loader=load)
        return self.ops[name]


def build_network(project_folder, scripts=True, **skip):
    """La red de la guía: mismos nombres de operador y de parámetro que usa papa_io."""
    td = FakeTD(project_folder)
    if scripts:
        for name in ('papa_config', 'papa_machine', 'papa_media', 'papa_io',
                     'serial_callbacks', 'main_execute'):
            td.add_script(name)
    ops = {
        'serial1': ('active', 'port'),
        'movie': ('file', 'index'),
        'audio_in': ('file', 'play', 'cuepulse'),
        'cam_in': ('active',),
        'feedback': ('resetpulse',),
        'inject_cross': ('cross',),
        'mosh_cross': ('cross',),
        'show_level': ('opacity',),
        'hint_level': ('opacity',),
        'final_level': ('opacity',),
        'hint_text': ('text',),
        'final_text': ('text',),
        'status': (),
        'log': (),
    }
    for name, params in ops.items():
        if name not in skip:
            td.add(name, params)
    td.add('out', (), width=640, height=480)
    return td
