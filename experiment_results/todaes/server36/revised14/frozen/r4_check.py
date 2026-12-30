"""Validate provider logs, rerun scored decks, check actual cell use, and count the extra instruction."""

import json
from tokenizers import Tokenizer
from r2_common import read, save, table, score2, CASES, TASKS
from r4_loop import check, R4, R3, response
from r3_synthesis import result
from paired_stats import rows
from r3_symbols import SignedCatalog, deliver
from revised_delivery import metrics


def main():
    dst = R4 / "verification"
    dst.mkdir()
    pairs = R4 / "paired"
    calls = rows("revised4/calls.csv")
    ids = set()
    checks = []
    advice = []
    usage = []
    cells = []
    cores = []
    cat = SignedCatalog()
    tok = Tokenizer.from_file(str(R4 / "tokenizer.json"))

    def length(s):
        return len(tok.encode(s, add_special_tokens=False).ids)

    for r in calls:
        f = R4 / r["path"]
        resp = read(f / "response.json")
        assert resp["id"] not in ids
        ids.add(resp["id"])
        if r["batch"] == "paired":
            usage.append(read(f / "meter.json"))
        elif r["batch"] == "open":
            assert r["arm"] == "feedback" and int(r["seed"]) == read(pairs / "protocol.json")["seeds"][
                r["task"]
            ] + int(r["ordinal"])
        else:
            assert r["batch"] == "probe"
            old = R3 / "paired/eda_007" / r["arm"] / "generation_2"
            before = read(old / "request.json")
            after = read(f / "request.json")
            old_text = before["messages"][-1]["content"]
            new_text = after["messages"][-1]["content"]
            assert new_text.startswith(old_text)
            after["messages"][-1]["content"] = old_text
            assert before == after
            assert (
                length(new_text) - length(old_text)
                == int(r["input"]) - read(old / "meter.json")["input"]
            )
    order = lambda z: (z["task"], z["arm"], z["stage"], z["ordinal"])
    assert sorted(usage, key=order) == sorted(read(pairs / "meter.json"), key=order)
    assert (
        len(usage) + 2 + sum(x["batch"] == "open" for x in calls)
        == len(ids)
        == len(list(R4.glob("**/request.json")))
        == len(list(R4.glob("**/response.json")))
    )
    prev = read(R3 / "paired/protocol.json")
    protocol = read(pairs / "protocol.json")
    assert all(
        prev[k] == protocol[k]
        for k in ("seeds", "orders", "limits", "primary", "cost", "decision", "stop", "model")
    )
    for t in TASKS:
        for arm in protocol["orders"][t]:
            src = pairs / t / arm
            hist = read(src / "history.json")
            rec = read(src / "result.json")
            assert result(t, arm, hist, rec["error"]) == rec
            assert len(hist) <= 3 and (not hist or len(hist) == 3 or hist[-1]["passed"])
            for n, h in enumerate(hist, 1):
                work = src / f"attempt_{n}"
                gen = src / f"generation_{n}"
                ev = {}
                req = read(gen / "request.json")
                if h["deck"]:
                    ev = score2(h["deck"], CASES[t], dst / t / arm / work.name)
                    old = read(work / "score.json")
                    assert ev["passed"] == old["passed"] == h["passed"] and ev.get(
                        "measured"
                    ) == old.get("measured")
                else:
                    assert not h["passed"]
                checks.append(
                    dict(
                        task=t,
                        arm=arm,
                        n=n,
                        deck=bool(h["deck"]),
                        passed=h["passed"],
                        gain_or_measurement=ev.get("measured"),
                        failure=ev.get("failure_stage") if ev else "pre-export",
                    )
                )
                if arm == "reuse":
                    selected = read(src / "selection.json")
                    events = h.get("events", [])
                    equivalent = None
                    if events:
                        equivalent = read(work / "equivalent.json")["same"]
                        assert equivalent and all(x["expanded"] for x in events)
                        assert (work / "cells/sandbox/submitted.cir").read_bytes() == (
                            work / "flat/sandbox/submitted.cir"
                        ).read_bytes()
                    if selected and n > 1:
                        assert "in one Python code block" not in req["messages"][-1]["content"]
                    cells.append(
                        dict(
                            task=t,
                            n=n,
                            selected=" ".join(selected),
                            executed=len(events),
                            events=json.dumps(events),
                            same=equivalent,
                            passed=h["passed"],
                            measured=ev.get("measured"),
                            feedback=h["feedback"][:480],
                        )
                    )
                if (gen / "advice.json").exists():
                    cfg = read(gen / "advice.json")
                    actual = check(cfg["plan"], work, response(src, n))
                    assert actual == read(gen / "comparison.json")
                    text = req["messages"][-1]["content"]
                    note = cfg["note"]
                    assert text.endswith(note)
                    u = read(gen / "meter.json")
                    delta = length(text) - length(text[: -len(note)])
                    advice.append(
                        dict(
                            task=t,
                            arm=arm,
                            n=n,
                            first_gain=cfg["plan"]["gain"],
                            recommended=json.dumps(cfg["plan"]["branches"]),
                            actual=json.dumps(actual["actual"]),
                            decision=actual["declared"],
                            reason=actual["reason"],
                            observed=actual["observed"],
                            conflict=actual["conflict"],
                            matched=actual["matched"],
                            next_gain=actual["gain"],
                            passed=actual["passed"],
                            verification_extra_input=delta,
                            request_input=u["input"],
                            request_total=u["tokens"],
                        )
                    )
            if arm in ("pure", "full") and rec["effective"]:
                final = src / f"attempt_{len(hist)}"
                text = read(final / "normalization.json")["normalized"]
                before = metrics(final / "evaluation")
                after = []
                why = ""
                try:
                    after = deliver(
                        text,
                        read(src / "retrieved.json"),
                        read(src / "bindings.json"),
                        CASES[t],
                        dst / "cores" / t / arm,
                        cat,
                    )
                except ValueError as exc:
                    why = str(exc)
                if after:
                    assert len(before) == len(after) and all(
                        abs(a - b) < 1e-6 for a, b in zip(before, after)
                    )
                cores.append(
                    dict(task=t, arm=arm, core_xml=bool(after), reason=why, before=before, after=after)
                )
    table(R4 / "recheck.csv", checks)
    table(R4 / "cells.csv", cells)
    if advice:
        table(R4 / "adoption.csv", advice)
    if cores:
        table(R4 / "cores.csv", cores)
    report = dict(
        unique_responses=len(ids),
        paired_calls=len(usage),
        trials=16,
        attempts=len(checks),
        resimulated=sum(x["deck"] for x in checks),
        advice_rounds=len(advice),
        cell_invocations=sum(x["executed"] for x in cells),
        tokenizer="https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/resolve/main/tokenizer.json",
        token_delta_controls_matched=2,
    )
    save(R4 / "validation.json", report)
    print(report)


if __name__ == "__main__":
    main()
