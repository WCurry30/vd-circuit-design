"""Development-only overlays, with the frozen R14 executable and historical slot protection."""

from pathlib import Path
import os, sys, time
from copy import deepcopy

os.environ["CUDA_VISIBLE_DEVICES"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "r14"))
from check14 import ROOT as BASE, OUT, CASES, read, save, frozen
import r6_run, method12, r8_cache, revised_catalog, r2_common, pilot_revised

ROOT = OUT / "revised16"
LAST = OUT / "revised15"
DEV = BASE / "patch12"
PRO = read(DEV / "qualify/protocol.json")
original = r8_cache.restored


def install():
    assert frozen() == 229
    revised_catalog.ROOT = r8_cache.ROOT = ROOT
    method12.install()


def cached(meter, folder, row, req, readonly):
    assert not (ROOT / "STOP").exists()
    meter.read_only = readonly
    result = original(meter, folder, row, req)
    if result is not None:
        return result
    assert not readonly and row["stage"] == "generation" and 1 <= row["ordinal"] <= 3
    assert (
        req["extra_body"] == {"enable_thinking": False}
        and req["temperature"] == 0.3
        and req["max_tokens"] == 3072
    )
    send = meter.send

    def retry(**kw):
        meter.send = send
        assert kw == req
        for i in range(3):
            assert not (ROOT / "STOP").exists()
            try:
                return send(**kw)
            except Exception as e:
                code = getattr(e, "status_code", None)
                kind = type(e).__name__
                if i == 2 or not (
                    kind in ("APIConnectionError", "APITimeoutError") or code in (502, 503, 504)
                ):
                    raise
                save(folder / f"retry_{i + 1}.json", dict(error=kind, status=code, unmetered=True))
                time.sleep(8 * (i + 1))

    meter.send = retry
    return None


def qwen(verify):
    p = read(LAST / "slice_protocol.json")
    t = "eda_027"
    rel = "qwen38/2"
    a = "feedback"
    model = p["models"]["qwen38"]
    assert model == "Qwen/Qwen3.8-27B"
    r2_common.REQUEST = pilot_revised.REQUEST = pilot_revised.RETURN = model
    install()
    base = ROOT / ("replay" if verify else ".") / rel
    base.mkdir(parents=True)
    p["orders"][t] = [a]
    p["origins"] = {t: [("revised16/" if verify else "revised15/") + rel]}

    def guard(meter, folder, row, req):
        assert row["arm"] == a and row["task"] == t and req["model"] == model
        if row["ordinal"] == 3:
            for prev in ["interrupted", "interrupted2"]:
                d = LAST / prev / rel / t / a / "generation_3"
                assert (
                    req == read(d / "request.json")
                    and read(d / "transport.json")["error"] == "APITimeoutError"
                    and not (d / "response.json").exists()
                )
        return cached(meter, folder, row, req, verify or row["ordinal"] != 3)

    r8_cache.restored = guard
    r6_run.run_task(base, p, t)
    h = read(base / t / a / "history.json")
    assert h[:2] == read(LAST / rel / t / a / "history.json") and len(h) == 3
    if verify:
        assert h == read(ROOT / rel / t / a / "history.json")


if __name__ == "__main__":
    assert sys.argv[1] in ("qwen", "verify")
    qwen(sys.argv[1] == "verify")
