"""papa_media — lista los cortos de media/shorts y lee su duración. Python puro.

Text DAT:  papa_media
La duración se lee del propio archivo MP4/MOV (átomo mvhd), sin ffprobe ni
TouchDesigner, así que si se reemplazan los cortos no hay que regenerar nada.
"""
import os
import struct
from collections import namedtuple

Short = namedtuple('Short', 'path name duration')   # duration en segundos, o None


def mp4_duration(path):
    """Duración en segundos de un MP4/MOV, o None si no se puede leer."""
    try:
        with open(path, 'rb') as f:
            size = os.fstat(f.fileno()).st_size
            return _find_mvhd(f, 0, size)
    except (OSError, struct.error):
        return None


def _find_mvhd(f, start, end):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        header = f.read(8)
        if len(header) < 8:
            return None
        box_size, box_type = struct.unpack('>I4s', header)
        header_len = 8
        if box_size == 1:                       # tamaño de 64 bits
            box_size = struct.unpack('>Q', f.read(8))[0]
            header_len = 16
        elif box_size == 0:                     # hasta el final del archivo
            box_size = end - pos
        if box_size < header_len:
            return None
        if box_type == b'moov':
            found = _find_mvhd(f, pos + header_len, min(pos + box_size, end))
            if found is not None:
                return found
        elif box_type == b'mvhd':
            f.seek(pos + header_len)
            version = f.read(1)[0]
            f.read(3)                           # flags
            if version == 1:
                f.read(16)                      # creación y modificación (8 + 8)
                timescale, duration = struct.unpack('>IQ', f.read(12))
            else:
                f.read(8)                       # creación y modificación (4 + 4)
                timescale, duration = struct.unpack('>II', f.read(8))
            return duration / float(timescale) if timescale else None
        pos += box_size
    return None


def list_shorts(folder, extensions=('.mp4', '.mov', '.m4v'), _cache={}):
    """Cortos de `folder`, ordenados por nombre. Guarda en caché la duración por
    (ruta, fecha de modificación) para no releer los archivos en cada golpe."""
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    shorts = []
    for name in names:
        if not name.lower().endswith(tuple(extensions)):
            continue
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        try:
            key = (path, os.path.getmtime(path))
        except OSError:
            continue
        if key not in _cache:
            _cache[key] = mp4_duration(path)
        shorts.append(Short(path, name, _cache[key]))
    return shorts
