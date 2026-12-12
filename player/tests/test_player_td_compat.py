"""El reproductor y TouchDesigner deben seguir siendo intercambiables: misma máquina, misma
configuración, mismos cortos y los dos adaptadores cubriendo las mismas órdenes."""
import sys
from pathlib import Path

import pytest

pytest.importorskip('numpy')
pytest.importorskip('cv2')
pytest.importorskip('pygame')

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'player'))
sys.path.insert(0, str(ROOT / 'touchdesigner' / 'scripts'))
sys.path.insert(0, str(ROOT / 'touchdesigner' / 'tests'))

import papa_config            # noqa: E402
import papa_machine as pm     # noqa: E402
import papa_player            # noqa: E402
from fake_td import build_network  # noqa: E402

MACHINE_ORDERS = sorted(n for n in vars(pm.NullIO) if not n.startswith('_'))
# Órdenes que solo informan a un panel; cada salida decide si las usa.
OPTIONAL = {'set_connected', 'publish_status'}


def test_both_adapters_implement_every_order_of_the_machine(tmp_path):
    td_io = build_network(str(tmp_path)).op('papa_io').module.TDIO
    for name in MACHINE_ORDERS:
        if name in OPTIONAL:
            continue
        assert name in vars(td_io), 'TouchDesigner no implementa %s' % name
        assert name in vars(papa_player.PlayerIO), 'el reproductor no implementa %s' % name


def test_both_use_the_same_scripts():
    scripts = ROOT / 'touchdesigner' / 'scripts'
    for module in (papa_player.pm, papa_player.papa_config, papa_player.papa_media):
        assert Path(module.__file__).resolve().parent == scripts
    assert papa_player.papa_config is papa_config


def test_player_settings_do_not_leak_into_touchdesigner():
    source = (ROOT / 'touchdesigner' / 'scripts' / 'papa_io.py').read_text(encoding='utf-8')
    assert 'PLAYER_' not in source
