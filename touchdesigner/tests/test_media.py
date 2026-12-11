import os
import shutil
import struct
import subprocess

import pytest

import papa_media as media

HAS_FFMPEG = shutil.which("ffmpeg") is not None


def box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def mvhd_v0(timescale, duration):
    return box(b"mvhd", b"\x00\x00\x00\x00" + struct.pack(">IIII", 0, 0, timescale, duration) + b"\0" * 80)


def mvhd_v1(timescale, duration):
    return box(b"mvhd", b"\x01\x00\x00\x00" + struct.pack(">QQIQ", 0, 0, timescale, duration) + b"\0" * 80)


def write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    return str(p)


def test_version0_mvhd(tmp_path):
    f = write(tmp_path, "a.mp4", box(b"ftyp", b"isom0000") + box(b"moov", mvhd_v0(1000, 7500)))
    assert media.mp4_duration(f) == pytest.approx(7.5)


def test_version1_mvhd_64bit(tmp_path):
    f = write(tmp_path, "a.mp4", box(b"ftyp", b"isom0000") + box(b"moov", mvhd_v1(600, 6000)))
    assert media.mp4_duration(f) == pytest.approx(10.0)


def test_moov_after_a_big_mdat_is_found(tmp_path):
    f = write(tmp_path, "a.mp4",
              box(b"ftyp", b"isom0000") + box(b"mdat", b"\xAA" * 100000) + box(b"moov", mvhd_v0(1000, 3000)))
    assert media.mp4_duration(f) == pytest.approx(3.0)


def test_64bit_box_size_and_size_zero(tmp_path):
    big = struct.pack(">I4sQ", 1, b"free", 16 + 5) + b"12345"        # caja con tamaño de 64 bits
    f = write(tmp_path, "a.mp4", box(b"ftyp", b"isom0000") + big + box(b"moov", mvhd_v0(1000, 2000)))
    assert media.mp4_duration(f) == pytest.approx(2.0)
    last = struct.pack(">I4s", 0, b"moov") + mvhd_v0(1000, 4000)      # tamaño 0 = hasta el final
    f = write(tmp_path, "b.mp4", box(b"ftyp", b"isom0000") + last)
    assert media.mp4_duration(f) == pytest.approx(4.0)


@pytest.mark.parametrize("data", [b"", b"x", b"not an mp4 at all, just text" * 10,
                                  box(b"ftyp", b"isom") + box(b"moov", b""),
                                  box(b"moov", mvhd_v0(0, 1000)),                 # timescale 0
                                  struct.pack(">I4s", 9999, b"moov") + b"short"])  # caja truncada
def test_garbage_gives_none_not_an_exception(tmp_path, data):
    assert media.mp4_duration(write(tmp_path, "x.mp4", data)) is None


def test_missing_file_gives_none(tmp_path):
    assert media.mp4_duration(str(tmp_path / "no_existe.mp4")) is None


@pytest.mark.skipif(not HAS_FFMPEG, reason="falta ffmpeg")
def test_reads_real_ffmpeg_files(tmp_path):
    for dur in (1.0, 2.5):
        out = tmp_path / ("t%s.mp4" % dur)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc=size=640x480:rate=25:duration=%s" % dur, "-f", "lavfi", "-i",
                        "sine=frequency=300:duration=%s" % dur, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", str(out)], check=True)
        assert media.mp4_duration(str(out)) == pytest.approx(dur, abs=0.1)
    # sin faststart (moov al final)
    out = tmp_path / "slow.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc=size=320x240:rate=25:duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(out)], check=True)
    assert media.mp4_duration(str(out)) == pytest.approx(2.0, abs=0.1)


def test_list_shorts_filters_sorts_and_reads_durations(tmp_path):
    write(tmp_path, "b.mp4", box(b"moov", mvhd_v0(1000, 2000)))
    write(tmp_path, "a.MOV", box(b"moov", mvhd_v0(1000, 1000)))
    write(tmp_path, "notes.txt", b"hola")
    write(tmp_path, "broken.mp4", b"basura")
    (tmp_path / "subdir.mp4").mkdir()
    shorts = media.list_shorts(str(tmp_path))
    assert [s.name for s in shorts] == ["a.MOV", "b.mp4", "broken.mp4"]
    assert shorts[0].duration == pytest.approx(1.0) and shorts[1].duration == pytest.approx(2.0)
    assert shorts[2].duration is None
    assert all(os.path.isabs(s.path) or s.path.startswith(str(tmp_path)) for s in shorts)


def test_list_shorts_sees_files_added_later_and_missing_folder(tmp_path):
    assert media.list_shorts(str(tmp_path / "nope")) == []
    assert media.list_shorts(str(tmp_path)) == []
    write(tmp_path, "new.mp4", box(b"moov", mvhd_v0(1000, 5000)))
    assert [s.name for s in media.list_shorts(str(tmp_path))] == ["new.mp4"]


def test_replaced_file_gets_its_duration_reread(tmp_path):
    p = write(tmp_path, "x.mp4", box(b"moov", mvhd_v0(1000, 5000)))
    assert media.list_shorts(str(tmp_path))[0].duration == pytest.approx(5.0)
    write(tmp_path, "x.mp4", box(b"moov", mvhd_v0(1000, 9000)))
    os.utime(p, (os.path.getmtime(p) + 10, os.path.getmtime(p) + 10))
    assert media.list_shorts(str(tmp_path))[0].duration == pytest.approx(9.0)


@pytest.mark.skipif(not os.path.isdir(os.path.join(os.path.dirname(__file__), "..", "..", "media", "shorts"))
                    or not os.listdir(os.path.join(os.path.dirname(__file__), "..", "..", "media", "shorts")),
                    reason="genera los cortos con tools/make_test_shorts.sh")
def test_generated_test_shorts_in_the_repo():
    folder = os.path.join(os.path.dirname(__file__), "..", "..", "media", "shorts")
    shorts = media.list_shorts(folder)
    assert len(shorts) >= 2
    assert [round(s.duration) for s in shorts] == sorted(round(s.duration) for s in shorts)
    assert all(s.duration and s.duration >= 5 for s in shorts)
