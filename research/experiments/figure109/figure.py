"""Read Fig. 15 of Chabassier et al. (JASA 134, 663) without PDF rendering.

Pass the specific PDF as the sole argument. No files are written. NumPy and
ffmpeg are required. All results are image descriptors, not calibrated SPL.
"""

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess

import numpy as np


PDF = "fc842117a5720c97625129807c331a00dddb2b1f15c5124176d4c2c4717be722"
JPEG = "2606abf294f7ffb8a9e862dccfde15f93e8e4aab2785e3d2c224856cc58ede1d"


def read_image(path):
    data = path.read_bytes()
    if sha256(data).hexdigest() != PDF:
        raise ValueError("Unexpected PDF. The coordinates and object ID are edition-specific.")
    marker = b"/Width 2104/Length 400125/Height 625/Filter/DCTDecode>>stream\n"
    start = data.index(marker, data.index(b"299 0 obj\n")) + len(marker)
    jpeg = data[start:start + 400125]
    if sha256(jpeg).hexdigest() != JPEG:
        raise ValueError("Unexpected Fig. 15 stream")
    rgb = subprocess.check_output([
        "ffmpeg", "-loglevel", "error", "-f", "mjpeg", "-i", "pipe:0",
        "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ], input=jpeg)
    return np.frombuffer(rgb, dtype=np.uint8).reshape(625, 2104, 3).astype(float)


def invert(rgb, bar):
    # Exclude the gray frame. Median over the central 13 columns excludes ticks.
    # For duplicate colors take the midpoint of all tied nearest rows.
    result = []
    for line in rgb:
        d2 = ((line[:, None, :] - bar[None, :, :]) ** 2).sum(axis=2)
        hit = d2 == d2.min(axis=1, keepdims=True)
        index = (hit * np.arange(len(bar))).sum(axis=1) / hit.sum(axis=1)
        result.append(-(index + 2) * 150 / 525)
    return np.array(result)


def contrast(level):
    return (level[7] - level[4]) - (level[3] - level[0])


def show(name, a):
    print(f"{name:25s}", " ".join(f"{v:6.2f}" for v in a),
          f" K {contrast(a):6.2f}")


def read_panel(image, right):
    # Native JPEG pixels, zero based. Tick centers read from the top border,
    # bar Y positions for 0, -50, -100, -150 are top + (0,175,350,525).
    if right:
        ticks = [1144.5, 1243, 1342, 1441, 1539, 1638, 1737, 1836, 1934]
        seconds = np.arange(9) * .05 + .2
        top, bar_x, lo, hi, origin = 20, 2012, 1147, 1972, .2
    else:
        ticks = [250, 444.5, 639, 833]
        seconds = np.arange(4) * .1 + .4
        top, bar_x, lo, hi, origin = 17, 920, 111, 882, .33
    slope, intercept = np.polyfit(seconds, ticks, 1)
    duration = .05 if right else .048  # left covers only about 398 ms
    x = np.arange(lo, hi)
    t = (x - intercept) / slope
    print("\n", "measured" if right else "simulated",
          f"x = {intercept:.3f} + {slope:.3f} t; inner {t[0]:.5f}..{t[-1]:.5f} s",
          f"bins from {origin:.3f} s every {duration:.3f} s")

    def bins(a, start=origin, step=duration, trim=0., stat=np.median):
        edges = start + np.arange(9) * step
        return np.array([stat(a[(t >= l + trim) & (t < r - trim)])
                         for l, r in zip(edges[:-1], edges[1:])])

    # ~1550..1610 Hz as in the preliminary page rendering.
    y = np.arange(top + 103, top + 119)
    rgb = image[y, lo:hi]
    bar = np.median(image[top + 2:top + 524, bar_x-6:bar_x+7], axis=1)
    print("y", y[0], "..", y[-1], "blue >=254 (% columns per bin)",
          np.round(100 * bins(rgb[:, :, 2].max(axis=0) >= 254, stat=np.mean), 1))
    db = invert(rgb, bar)
    peak = db.max(axis=0)
    levels = bins(peak)
    show("peak", levels)
    for q in (95, 90, 80):
        show(f"p{q}", bins(np.percentile(db, q, axis=0)))
    # A page-level power proxy only. Rows need not represent independent bins.
    power = 10 ** (db / 10)
    show("sum(rows)", bins(10 * np.log10(power.sum(axis=0))))
    show("mean time sum(rows)", 10 * np.log10(bins(power.sum(axis=0), stat=np.mean)))
    show("omit brightest row", bins(10 * np.log10(power.sum(axis=0) - power.max(axis=0))))
    # Equal duration around each panel's own center. Not aligned to the strike.
    center_start = .22 if right else .35
    show("peak middle 8 x 45 ms", bins(peak, start=center_start, step=.045))
    show("sum middle 8 x 45 ms", bins(10 * np.log10(power.sum(axis=0)),
                                      start=center_start, step=.045))
    if not right:
        return
    wide = invert(image[top+95:top+132, lo:hi], bar)  # 1500..1640 Hz
    show("sum 1500..1640", bins(10 * np.log10((10 ** (wide/10)).sum(axis=0))))
    for row in (129, 130, 131, 132, 133, 134):
        show(f"fixed y={row}", bins(db[row-y[0]]))
    for rows in ([131, 132], [130, 133], [129, 134]):
        show(f"sum {rows}", bins(10 * np.log10(power[np.array(rows)-y[0]].sum(axis=0))))
    show("trim 10 ms per side", bins(peak, trim=.010))
    show("start .215, 50 ms bins", bins(peak, start=.215))
    show("blue-only peak", bins((rgb[:, :, 2].max(axis=0) - 255) * 37.5 / 255))
    # Deliberately coarse: invert once after RGB vertical smoothing.
    smooth = (rgb[:-2] + 2 * rgb[1:-1] + rgb[2:]) / 4
    show("blur 1:2:1 peak", bins(invert(smooth, bar).max(axis=0)))
    # Falsification: an unknown display ceiling can break a straight line in dB.
    # Extrapolate only as a counterexample, not an estimate of the true signal.
    centers = .225 + .05 * np.arange(8)
    line = np.polyfit(centers[4:], levels[4:], 1)
    raw = np.polyval(line, centers)
    capped = np.minimum(raw, np.mean(levels[:4]))
    show("capped linear example", capped)
    print(f"line slope {line[0]:.2f} dB/s, first latent {raw[0]:.2f} dB,",
          f"peak residual {np.max(np.abs(capped - levels)):.2f} dB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    image = read_image(parser.parse_args().pdf)
    for measured in (True, False):
        read_panel(image, measured)
