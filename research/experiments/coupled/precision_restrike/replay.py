"""Check the archived R38i observations, including failures, without MSVC."""
from hashlib import sha256
from zipfile import ZipFile

from .verify import HERE, verify

SHA256 = "cec049cd6fa5af88d572fcf36b0af54e6b4dda7cfc4da1606e5f766137d70465"


def replay():
    archive = HERE / "measurements.zip"
    if sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Archive changed")
    with ZipFile(archive) as records:
        summary = verify(records)
        error = "contact force left the root on a hard restrike"
        for model, hits, excess in (("control", 2, None), ("D1", 4, 0), ("D3", 12, 0),
                                    ("F1", 4, 14), ("F3", 12, 8)):
            row = summary[model + "/sse"]
            assert row == summary[model + "/avx"]
            assert records.read(model + "/sse.csv") == records.read(model + "/avx.csv")
            assert row["exit"] == int(model != "control")
            assert row["hardPass"] == (model == "control")
            assert row["failures"] == ([] if model == "control" else [error])
            if model != "control":
                assert records.read(model + "/hammer.txt").decode().strip() == error
                assert row["fourth"]["overForceUnsaturated"] == ([1] if model == "F3" else [])
                assert len(row["cap"]["overForceUnsaturated"]) == excess
                assert not row["fourth"]["overPosition"] and not row["cap"]["overPosition"]
            assert row["capPass"] and len(row["cap"]["saturated"]) == hits
            for group in ("fourth", "cap"):
                assert not row[group]["saturationMismatch"]
    print("1300 observations reproduced, including the four legacy failures.")


if __name__ == "__main__":
    replay()
