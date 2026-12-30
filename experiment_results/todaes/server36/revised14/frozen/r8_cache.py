"""Reuse only exact same-arm requests in the locked trial slot. Do not substitute across seeds or arms."""

import shutil
from openai.types.chat import ChatCompletion
from archive import read, OUT
from pilot_revised import save

ROOT = OUT / "revised9"


def restored(meter, folder, row, req):
    if not hasattr(meter, "reuse_roots"):
        raise RuntimeError("missing scope")
    if (ROOT / "STOP").exists():
        raise RuntimeError("halted")
    key = folder.relative_to(meter.root)
    fresh = {"reused": False, "path": "", "why": "new slot"}
    for base in meter.reuse_roots:
        old = OUT / base / key
        if not (old / "request.json").is_file():
            continue
        past = read(old / "request.json")
        if past != req:
            fresh["why"] = "changed " + ",".join(
                k for k in sorted(set(req) | set(past)) if req.get(k) != past.get(k)
            )
            continue
        if not (old / "response.json").is_file():
            if (old / "transport.json").is_file():
                continue
            raise RuntimeError("incomplete prior request, reconcile first")
        prior = read(old / "meter.json")
        data = read(old / "response.json")
        assert (
            all(prior[k] == v for k, v in row.items())
            and prior["finish"] == data["choices"][0]["finish_reason"]
            and (
                prior["finish"] == "stop"
                or (prior["finish"] == "length" and prior["output"] == req["max_tokens"])
            )
            and prior["model"] == req["model"] == data["model"]
        )
        assert prior["tokens"] == data["usage"]["total_tokens"] and data["id"]
        row.update(prior)
        for name in ("meter.json", "response.json", "timing.json"):
            shutil.copyfile(old / name, folder / name)
        save(
            folder / "origin.json",
            dict(reused=True, path=str(old.relative_to(OUT)), why="exact request"),
        )
        return ChatCompletion.model_validate(data)
    if meter.read_only:
        raise RuntimeError("unplanned live call " + str(key))
    save(folder / "origin.json", fresh)
    return None
