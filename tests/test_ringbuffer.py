import numpy as np

from soundboard.audio.ringbuffer import RingBuffer


def frames(start, n):
    a = np.arange(start, start + n, dtype=np.float32)
    return np.stack([a, -a], axis=1)


def test_write_read_roundtrip_with_wrap():
    rb = RingBuffer(10)
    out = np.empty((4, 2), np.float32)
    rb.write(frames(0, 7))
    assert rb.read_into(out) == 4
    assert out[:, 0].tolist() == [0, 1, 2, 3]
    rb.write(frames(7, 6))  # wraps around the end
    assert rb.available == 9
    big = np.empty((9, 2), np.float32)
    assert rb.read_into(big) == 9
    assert big[:, 0].tolist() == list(range(4, 13))
    assert np.array_equal(big[:, 1], -big[:, 0])


def test_underflow_pads_with_zeros():
    rb = RingBuffer(8)
    rb.write(frames(1, 3))
    out = np.full((5, 2), 9.0, np.float32)
    assert rb.read_into(out) == 3
    assert out[:, 0].tolist() == [1, 2, 3, 0, 0]
    assert rb.underflows == 2
    assert rb.available == 0


def test_overflow_drops_oldest():
    rb = RingBuffer(5)
    rb.write(frames(0, 4))
    dropped = rb.write(frames(4, 3))
    assert dropped == 2
    assert rb.available == 5
    out = np.empty((5, 2), np.float32)
    rb.read_into(out)
    assert out[:, 0].tolist() == [2, 3, 4, 5, 6]


def test_write_larger_than_capacity_keeps_newest():
    rb = RingBuffer(4)
    rb.write(frames(0, 2))
    rb.write(frames(10, 6))
    out = np.empty((4, 2), np.float32)
    rb.read_into(out)
    assert out[:, 0].tolist() == [12, 13, 14, 15]


def test_trim_to_and_discard():
    rb = RingBuffer(20)
    rb.write(frames(0, 15))
    assert rb.trim_to(5) == 10
    out = np.empty((5, 2), np.float32)
    rb.read_into(out)
    assert out[:, 0].tolist() == [10, 11, 12, 13, 14]
    rb.write(frames(0, 3))
    assert rb.trim_to(10) == 0
    assert rb.discard(2) == 2
    assert rb.available == 1
    rb.clear()
    assert rb.available == 0
