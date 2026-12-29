"""保存した R28 の差分を当時の音源に戻し、補間順だけ切り替える。"""

import json
import os
import subprocess
import sys
from pathlib import Path

if not __debug__:
    raise RuntimeError("Replay needs the numerical assertions enabled")

ROOT = Path(__file__).resolve().parents[4]
REV = "ec88353844f3063b7b2d1fa9f6b842ad509b0b3e"


def prepare(folder):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf8")

    (folder / "src").mkdir(parents=True)
    for name in git("ls-tree", "--name-only", REV + ":src").splitlines():
        if name.endswith((".inc", ".h")) or name in (
            "strings.cpp",
            "passive.cpp",
            "piano.cpp",
            "radiation.cpp",
        ):
            (folder / "src" / name).write_text(git("show", REV + ":src/" + name), encoding="utf8")
    cmake = git("show", REV + ":CMakeLists.txt").split("add_library(repertoire")[0]
    (folder / "CMakeLists.txt").write_text(
        cmake
        + """
add_executable(legacy main.cpp)
target_link_libraries(legacy PRIVATE model)
""",
        encoding="utf8",
    )
    data = json.loads((ROOT / "research/measurements/rd07/command-law.json").read_text(encoding="utf8"))
    patch = data["freeze"]["patches"]["work2"].splitlines()[3:]
    original = "\n".join(s[1:] for s in patch if s.startswith(" "))
    patched = "\n".join(s[1:] for s in patch if s.startswith((" ", "+")))
    strings = folder / "src/strings.cpp"
    src = strings.read_text(encoding="utf8")
    assert src.count(original) == 1
    patched = patched.replace("    // Gravitational", "    if (after) return table;\n    // Gravitational")
    src = "extern bool after;\n" + src.replace(original, patched)
    anchor = "        vh = speed *"
    assert src.count(anchor) == 1
    # 同じ演算式を小数補間後の速度1点に適用。
    apply = patched[patched.index("    const float head") : patched.index("    for (int v = 1;")]
    apply += patched[patched.index("        const float ratio") : patched.index("    return table;")]
    apply = (
        apply.replace("key -", "midi -")
        .replace("table[v]", "speed")
        .replace("if (ratio >= 1)\n            break;", "if (ratio < 1) {")
    )
    assert "break;" not in apply
    strings.write_text(
        src.replace(anchor, "        if(after) {\n" + apply + "        }\n" + anchor), encoding="utf8"
    )
    main = git("show", REV + ":tests/dynamics.cpp").split("struct Step")[0]
    main = main.replace("1u, 6u", "1u, 1u").replace("v <= levels", "v <= 42")
    main = main.replace(
        "for (int v = 1;",
        "if(key!=84&&key!=86&&key!=87&&key!=88&&key!=90)continue;\n                for (int v = 1;",
    )
    (folder / "main.cpp").write_text(
        main
        + """
}
bool after;
int main() {
    std::cout<<"mode,k,v,dyn,body,attack\\n"<<std::setprecision(13);
    for(int m:{8,7}) for(int d:{60,100,140}){
        after=m==7;
        Grid db{},attack{};
        measure(48000,127,d,100,db,attack);
        for(int k:{84,86,87,88,90}) for(int v=1;v<=42;v++)
            std::cout<<m<<','<<k<<','<<v<<','<<d<<','<<db[k-21][v]<<','<<attack[k-21][v]<<'\\n';
    }
}
""",
        encoding="utf8",
    )


if __name__ == "__main__":
    if not sys.argv[1].isalnum():
        raise ValueError(sys.argv[1])
    work = ROOT / "artifacts/rd07/repeat28" / sys.argv[1]
    folder = work / "old"
    prepare(folder)
    env = dict(os.environ, TEMP=str(work), TMP=str(work))
    b = folder / "b"
    subprocess.run(
        ["cmake", "-S", folder, "-B", b, "-G", "Visual Studio 18 2026", "-A", "x64"],
        env=env,
        check=True,
        cwd=work,
    )
    subprocess.run(
        ["cmake", "--build", b, "--config", "Release", "--parallel", "2", "--target", "legacy"],
        env=env,
        check=True,
        cwd=work,
    )
    with (work / "old.csv").open("xb") as out:
        subprocess.run([b / "Release/legacy.exe"], stdout=out, env=env, check=True, cwd=work)
