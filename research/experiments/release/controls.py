from study import m, out, current, root, old, sources, json, np, sosfiltfilt, butter, db

rows = json.loads((out / "rows.json").read_text())
dry = [
    a for a in rows if not a["ped"] and a["key"] < 89 and a["real"]["tail800_all"] - a["real"]["bg_all"] >= 10
]
hi = [a for a in rows if a["style"] == "NO" and a["key"] >= 72]
pairs = [
    (a, b)
    for a in hi
    for b in hi
    if a["key"] == b["key"] and a["ped"] == b["ped"] and a["dyn"] == "P" and b["dyn"] == "F"
]
results = {}
for src, path in zip(sources, (root, current, old)):

    def get(a):
        assert (
            a["key"] % 3 == 0
            and a["id"].startswith("MAPS_ISOL_")
            and m.maps.KEY.fullmatch(a["id"] + ".wav")[4] == str(a["key"])
        )
        notes, cc = m.parse((root / (a["id"] + ".mid")).read_bytes())
        assert {i[2] for i in notes} == {a["key"]}
        f, y = m.fs.read(path / (a["id"] + ".wav"), seconds=9)
        x = sosfiltfilt(butter(3, 20, fs=f, btype="high", output="sos"), y, axis=0)

        def window(t, d):
            j = round(f * (t + 0.001 * a[src]["offset"]))
            return x[j : j + round(d * f)]

        def spec(t):
            z = window(t, 0.2)
            u = np.linalg.norm(np.fft.rfft(z * np.hanning(len(z))[:, None], axis=0)[8:401], axis=1)
            return u / np.linalg.norm(u)

        return (
            db(m.power(window(notes[0][0] + 0.02, 0.14))),
            spec(notes[0][0] + 0.02),
            spec(notes[-1][1] + 0.7),
        )

    amps = {a["id"]: get(a)[0] for pair in pairs for a in pair}
    contrast = []
    for a, b in pairs:
        ref = amps[a["id"]] - amps[b["id"]]
        peak = a[src]["peak"] - b[src]["peak"]
        contrast.append([a["key"], peak, ref, peak + ref])
    x = np.array(contrast)
    print(src, "P-F relative peak, attack, absolute peak", len(x), np.median(x[:, 1:], 0), x[:, 0])
    specs = [get(a) for a in dry]
    scores = []
    for a, (_, start, end) in zip(dry, specs):

        def control(span):
            v = [
                start2 @ end
                for b, (_, start2, _) in zip(dry, specs)
                if a["style"] == b["style"] and 0 < abs(a["key"] - b["key"]) <= span
            ]
            return np.median(v) if v else None

        freq = (end.argmax() + 8) * 5
        f0 = 440 * 2 ** ((a["key"] - 69) / 12)
        h = round(freq / f0)
        scores.append(
            [
                a["id"],
                start @ end,
                control(88),
                control(12),
                int(freq),
                h if h and abs(freq - h * f0) <= max(4, 0.02 * freq) else 0,
            ]
        )
    v = np.array([k[1:] for k in scores], float)
    print(
        "same, other, local, wins, harmonic, fundamental",
        len(v),
        np.nanmedian(v[:, :3], 0),
        np.sum(v[:, 0] > v[:, 1]),
        np.sum(v[:, 0] > v[:, 2]),
        np.isfinite(v[:, 2]).sum(),
        sum(v[:, 4] > 0),
        sum(v[:, 4] == 1),
    )
    print(v[:, 3].astype(int))
    results[src] = dict(contrast=contrast, scores=scores)
(out / "controls.json").write_text(json.dumps(results), encoding="utf8")
