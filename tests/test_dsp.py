import numpy as np
import pytest

from soundboard.audio import dsp


def sig(n=48000, v=0.5):
    return np.full((n, 2), v, dtype=np.float32)


def test_to_stereo():
    assert dsp.to_stereo(np.zeros(10)).shape == (10, 2)
    assert dsp.to_stereo(np.zeros((10, 1))).shape == (10, 2)
    assert dsp.to_stereo(np.zeros((10, 6))).shape == (10, 2)
    assert dsp.to_stereo(np.zeros((10, 2))).dtype == np.float32


def test_trim_bounds_and_order():
    d = np.arange(48000 * 2, dtype=np.float32).reshape(-1, 2)  # 1 s stereo
    t = dsp.trim(d, 0.25, 0.5)
    assert len(t) == 12000 and t[0, 0] == d[12000, 0]
    assert len(dsp.trim(d, 0.5, 0.25)) == 12000
    assert len(dsp.trim(d, 0.9, 5.0)) == 4800
    assert len(dsp.trim(d, 3, 4)) == 0
    t[0, 0] = -1
    assert d[12000, 0] != -1  # copy, not view


def test_fades():
    d = sig()
    dsp.fade_in(d, 100)
    assert d[0, 0] == 0.0
    assert d[4800, 0] == pytest.approx(0.5)
    assert 0 < d[2400, 0] < 0.5
    d = sig()
    dsp.fade_out(d, 100)
    assert d[-1, 0] == 0.0
    assert d[-4801, 0] == pytest.approx(0.5)
    short = sig(10)
    dsp.fade_in(short, 1000)  # longer than signal: clamps
    assert short[0, 0] == 0.0


def test_normalize():
    d = sig(100, 0.1)
    d[5, 1] = -0.25
    dsp.normalize(d, -1.0)
    assert np.max(np.abs(d)) == pytest.approx(10 ** (-1 / 20), rel=1e-5)
    z = np.zeros((10, 2), np.float32)
    dsp.normalize(z)
    assert not z.any()


def test_peaks():
    d = np.zeros((1000, 2), np.float32)
    d[100] = 0.8
    d[900] = -0.6
    mins, maxs = dsp.peaks(d, 10)
    assert len(mins) == len(maxs) == 10
    assert maxs[1] == pytest.approx(0.8)
    assert mins[9] == pytest.approx(-0.6)
    m2, x2 = dsp.peaks(np.zeros((0, 2), np.float32), 5)
    assert not m2.any() and not x2.any()
    m3, x3 = dsp.peaks(d[:3], 10)  # more bins than samples
    assert len(m3) == 10


def test_soft_clip():
    x = np.array([[0.0, 0.5], [0.8, -0.79], [1.5, -3.0], [10.0, -10.0]], np.float32)
    dsp.soft_clip(x)
    assert x[0].tolist() == [0.0, 0.5]
    assert x[1, 0] == pytest.approx(0.8) and x[1, 1] == pytest.approx(-0.79)
    assert np.all(np.abs(x) <= 1.0)
    assert 0.8 < x[2, 0] <= 1.0 and -1.0 <= x[2, 1] < -0.8
    assert x[3, 0] >= x[2, 0]


def test_tone():
    t = dsp.make_tone(seconds=0.5)
    assert t.shape == (24000, 2)
    assert np.max(np.abs(t)) <= 0.41
