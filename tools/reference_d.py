"""Prepare local evaluation recordings. Never linked or packaged with the instrument."""
import argparse
import csv
import hashlib
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import struct
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
import zlib

import numpy as np
from scipy.io import wavfile

from acoustics import estimate_partials

ROOT = Path(__file__).resolve().parents[1] / "build-grand" / "ref"
PLATH = "https://zenodo.org/records/3271370/files/Data.zip"
PCD = "https://www.audiolabs-erlangen.de/resources/MIR/PCD/PCD_2.0.1.zip"
JH = "https://ivoria-piano.app/assets/steinway.sf2"
PCD_IDS = (5, 7, 18, 22, 27, 32, 45, 66, 73, 78)


def download(url, size, start=0, total=None):
    headers = {}
    if total:
        headers["Range"] = f"bytes={start}-{start + size - 1}"
    with urlopen(Request(url, headers=headers), timeout=90) as response:
        if total and (response.status != 206 or response.headers.get("Content-Range")
                      != f"bytes {start}-{start + size - 1}/{total}"):
            raise ValueError(f"missing or incorrect byte range from {url}")
        data = response.read(size + 1)
    if len(data) != size:
        raise ValueError(f"unexpected response size from {url}")
    return data


def save(path, data):
    if path.exists() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(data)
    Path(temp.name).replace(path)


def cached(path, fetch, load, checksum):
    if not path.exists() and not fetch:
        raise FileNotFoundError(f"{path} not cached, see docs/reference-d.md before using --fetch")
    data = path.read_bytes() if path.exists() else load()
    if hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError(f"source changed or cached file damaged: {path}")
    save(path, data)
    return data


def verify_set(paths, expected):
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.read_bytes())
    if digest.hexdigest() != expected:
        raise ValueError("unexpected source digest, discard these measurements")


class ArchiveTail(io.BytesIO):
    """Expose the hashed central directory at its original offset, including ZIP64."""
    def __init__(self, data, length):
        super().__init__(data)
        self.offset = length - len(data)

    def seek(self, offset, whence=0):
        return super().seek(offset - self.offset if whence == 0 else offset, whence) + self.offset

    def tell(self):
        return super().tell() + self.offset


def member(url, length, entry, path, fetch, cache_raw=False):
    # Read one pinned member. Never extract archive paths or execute downloaded files.
    if not path.exists() and not fetch:
        raise FileNotFoundError(f"missing {path}, see docs/reference-d.md")
    if path.exists() and not cache_raw:
        decoded = path.read_bytes()
    else:
        size = 30 + len(entry.filename) + entry.compress_size + (0 if cache_raw else 128)
        raw = path.read_bytes() if path.exists() else download(url, size, entry.header_offset, length)
        name_len, extra = struct.unpack_from("<HH", raw, 26)
        if raw[:4] != b"PK\x03\x04" or raw[30:30+name_len] != entry.filename.encode():
            raise ValueError(f"wrong ZIP member {entry.filename}")
        start = 30 + name_len + extra
        decoded = raw[start:start+entry.compress_size]
        if entry.compress_type == ZIP_DEFLATED:
            decoder = zlib.decompressobj(-15)
            decoded = decoder.decompress(decoded, entry.file_size + 1)
            if not decoder.eof:
                raise ValueError(f"invalid compressed stream {entry.filename}")
        elif entry.compress_type != ZIP_STORED:
            raise ValueError(f"unsupported compression {entry.filename}")
    if len(decoded) != entry.file_size or zlib.crc32(decoded) != entry.CRC:
        raise ValueError(f"bad ZIP checksum {entry.filename}")
    save(path, raw if cache_raw else decoded)
    return decoded


def note(directory, key, layer, rate, audio):
    data = io.BytesIO()
    wavfile.write(data, rate, audio)
    path = ROOT / directory / f"{key}-{layer}.wav"
    save(path, data.getvalue())
    nominal = 440 * 2 ** ((key - 69) / 12)
    # Run the existing pitch estimator, record even low-confidence cases.
    samples = audio.astype(float)
    onset = np.argmax(np.abs(samples).max(axis=1) >= 0.12 * np.abs(samples).max())
    pitch, _, count = estimate_partials(samples[onset:], rate, nominal)
    return {"key": key, "layer": layer, "partials": count, "f1_hz": pitch,
            "cents_440": 1200 * np.log2(pitch / nominal) if pitch else None,
            "sha256": hashlib.sha256(data.getvalue()).hexdigest()}


def plath(fetch):
    length, size = 4611115433, 500000
    tail = cached(ROOT / "cd.bin", fetch, lambda: download(PLATH, size, length-size, length),
                  "24610283e9fbb5bab8dc89d23ef32e980e71cbd71f05950c6214a8d9b5560144")

    def take(key):
        entry = archive.getinfo(f"D1_PROD08_{key-20:02}_0000_M0000.csv")
        raw = member(PLATH, length, entry, ROOT / "source" / f"{key}.bin", fetch, cache_raw=True)
        if not raw.startswith(b"Time [s];F [N];a [m/s^2];bin_l [Pa];bin_r [Pa]\n"):
            raise ValueError(f"unexpected pressure columns for key {key}")
        rec = np.loadtxt(io.BytesIO(raw), delimiter=";", skiprows=1)
        if (rec.shape != (262144, 5) or not np.isfinite(rec).all()
                or not np.allclose(np.diff(rec[:, 0]), 1/50000, atol=1e-10, rtol=0)):
            raise ValueError(f"invalid trace for key {key}")
        row = note("plath", key, "f", 50000, (rec[:, 3:5] / 16).astype(np.float32))
        row["force_peak_N"] = rec[:, 1].max()
        row["pressure_peak_Pa"] = np.abs(rec[:, 3:5]).max()
        return row

    keys = range(21, 109)
    with ZipFile(ArchiveTail(tail, length)) as archive, ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(take, keys))
    verify_set([ROOT / "source" / f"{key}.bin" for key in keys],
               "db4b768fabd65a780c4e9a1b7d27df9e63b9e7630d092705a9032940b1d54d47")
    return rows


def pcd(fetch):
    length, size = 1214990699, 2000000
    tail = cached(ROOT / "pcd-end.bin", fetch, lambda: download(PCD, size, length-size, length),
                  "c43fb0cc7beb1ff0fc61db6ae209fb9b1614e68496145e7ec4d901d1ee9106ed")
    rows, paths = [], []
    with ZipFile(ArchiveTail(tail, length)) as archive:
        meta = archive.read("PCD_2.0.1/metadata.csv").decode()
        entries = {int(r["pcd_id"]): r for r in csv.DictReader(io.StringIO(meta), delimiter=";")}
        for index in PCD_IDS:
            name = entries[index]["excerpt_name"]
            if entries[index]["room"] != "R4":
                raise ValueError(f"wrong room for PCD {index}")
            row = {"pcd_id": index, "excerpt": name, "room": "R4"}
            for ext, suffix in (("wav", ".wav"), ("csv", "_sync.csv"), ("mid", "_sync.mid")):
                entry = archive.getinfo(f"PCD_2.0.1/excerpts/{name}/{name}_P{suffix}")
                path = ROOT / "pcd" / f"{index}.{ext}"
                paths.append(path)
                data = member(PCD, length, entry, path, fetch)
                row[ext + "_sha256"] = hashlib.sha256(data).hexdigest()
            rows.append(row)
    verify_set(paths, "34cbf5431060d9a86ac0ac33e5ffb0e328d4495406774cbf1f0d8f777e20fd5e")
    return rows


def jh(fetch):
    # Specific, fully hashed container only. Interleave L/R PCM without transposition.
    data = cached(ROOT / "steinway.sf2", fetch, lambda: download(JH, 44501906),
                  "71412e4db7434bd6e21a83a56892f452231342b2edb5a902a445cb54daecca4c")
    start = data.index(b"smpl") + 8
    table = list(struct.iter_unpack("<20sIIIIIBbHH", data[data.rindex(b"shdr")+8:]))
    rows = []
    for i in range(0, 192, 2):
        key = 12 + i % 96
        if key < 21:
            continue
        layer = table[i][0].split()[1].decode()
        channels = [np.frombuffer(data, "<i2", r[2]-r[1], start + r[1]*2) for r in table[i:i+2]]
        rows.append(note("jh", key, layer, 44100, np.stack(channels, axis=1)))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collection", choices=("plath", "pcd", "jh"))
    parser.add_argument("--fetch", action="store_true", help="download missing sources for research only")
    args = parser.parse_args()
    rows = {"plath": plath, "pcd": pcd, "jh": jh}[args.collection](args.fetch)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
    destination = ROOT / (args.collection + ".csv")
    save(destination, buf.getvalue().encode())
    print(f"{len(rows)} items, manifest: {destination}")


if __name__ == "__main__":
    main()
