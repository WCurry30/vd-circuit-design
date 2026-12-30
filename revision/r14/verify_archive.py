"""Portable result check with the Python standard library. No credentials or inference."""

import csv, json, sqlite3, sys, tarfile, tempfile, subprocess, re
from pathlib import Path


def rows(p):
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def obj(p):
    return json.loads(p.read_text())


def compare(src, tmp):
    assert {f.name for f in src.iterdir()} == {f.name for f in tmp.iterdir()}
    for f in tmp.iterdir():
        prev = src / f.name
        if f.suffix != ".sqlite":
            assert f.read_bytes() == prev.read_bytes(), f
            continue
        a, b = [sqlite3.connect(p.as_uri() + "?mode=ro", uri=True) for p in (prev, f)]
        q = "select name,type from sqlite_master where type in ('table','view') order by name"
        assert list(a.execute(q)) == list(b.execute(q))
        for c in [a, b]:
            assert c.execute("pragma integrity_check").fetchone() == ("ok",)
        for name, typ in a.execute(q):
            assert name.isidentifier()
            order = "trial_id,response_id" if typ == "view" else "rowid"
            cmd = f'SELECT * FROM "{name}" ORDER BY {order}'
            assert list(a.execute(cmd)) == list(b.execute(cmd)), name
        a.close()
        b.close()


def verify(root, local):
    seen = set()
    with tarfile.open(local / "r14_archive.tar.gz") as arc:
        for m in arc:
            p = Path(m.name)
            assert not p.is_absolute() and ".." not in p.parts and p not in seen and (m.isfile() or m.isdir())
            seen.add(p)
            if m.isdir():
                continue
            data = arc.extractfile(m).read()
            assert not re.search(rb"\bsk-[A-Za-z0-9_-]{24,}|Bearer [A-Za-z0-9_-]{24,}", data), p
            dest = root / p
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            key = Path(*p.parts[1:]) if p.parts[0] in ("patch12", "patch13") else p
            if (
                len(key.parts) == 1
                or key.parts[0]
                in (
                    "combined",
                    "diagnostics",
                    "accounting",
                    "source",
                    "extra",
                    "unified",
                    "results",
                    "pool",
                    "examples",
                )
                or (key.parts[0] in ("checks", "qualify", "held_audit") and len(key.parts) == 2)
            ):
                new = local / p
                if "--stage" in sys.argv and not new.exists():
                    new.parent.mkdir(parents=True, exist_ok=True)
                    with new.open("xb") as f:
                        f.write(data)
                assert new.read_bytes() == data, p
    dedup = rows(root / "qualify/dedup.csv")
    assert len(dedup) == 485 and all(
        r["exact_text"] == r["check_overlap"] == r["exact_checks"] == "0" for r in dedup
    )
    assert sum(int(r["same_topology"]) for r in dedup) == 5
    controls = rows(root / "qualify/controls.csv")
    assert len(controls) == 30
    for r in controls:
        d = root / "qualify" / r["task"] / r["control"]
        assert r["ok"] == "True" and obj(d / "score.json")["passed"] == (r["control"] == "positive")
        j = obj(d / "evaluation/joint_evaluation.json")
        assert all(j["structure"].values()) == (r["control"] != "wiring_error")
    ev = rows(root / "checks/replay.csv")
    assert len(ev) == 717 and sum(int(r["duplicate"]) for r in ev) == 11
    for x in ev:
        assert obj(root / "checks/decks" / x["trial_id"] / x["attempt"] / "score.json")["passed"] == bool(
            int(x["after"])
        )
    assert len(rows(root / "checks/exposure.csv")) == 116 and all(
        x["requirement"] == x["scope"] == x["interface"] == "1" for x in rows(root / "checks/exposure.csv")
    )
    assert (
        len(rows(root / "integration.csv")) == 50
        and sum(int(r["requests"]) for r in rows(root / "integration.csv")) == 180
    )
    for f in (root / "examples").rglob("*"):
        if f.is_file():
            assert f.read_bytes() == (root / "held/1" / f.relative_to(root / "examples")).read_bytes()
    for v in ["12", "13"]:
        dst = root / ("patch" + v)
        old = local.parent / ("revised" + v) / "unified/replay.sqlite"
        matched = 0
        if old.exists():
            db = sqlite3.connect(old.as_uri() + "?mode=ro", uri=True)
            for x in rows(dst / "unified/calls.csv"):
                if x["source"] != "historic":
                    continue
                req, res = db.execute(
                    "select request,response from raw where response_id=?", (x["response_id"],)
                ).fetchone()
                d = dst / x["path"]
                assert obj(d / "request.json") == json.loads(req) and obj(d / "response.json") == json.loads(
                    res
                )
                matched += 1
            db.close()
            assert matched == int(obj(dst / "unified/manifest.json")["responses"]) - int(
                obj(dst / "unified/manifest.json")["new"]
            )
            print("original request and response pairs", v, matched, flush=True)
    for base, script, folder in [
        (root / "patch12", "mergebridge", "unified"),
        (root / "patch13", "mergebridge", "unified"),
        (root, "merge14", "unified"),
        (root, "report14", "diagnostics"),
        (root, "stages14", "accounting"),
        (root, "overview", "combined"),
    ]:
        tmp = root.parent / (base.name + "_" + folder)
        program = root / ("extra" if script in ["mergebridge", "overview"] else "source") / (script + ".py")
        subprocess.run([sys.executable, "-B", str(program), str(base), str(tmp)], check=True)
        compare(base / folder, tmp)
    print("Verified", len(seen), "entries. 400 trials and all derived databases agree.")


if __name__ == "__main__":
    assert __debug__
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp) / "r14", Path(__file__).resolve().parent)
