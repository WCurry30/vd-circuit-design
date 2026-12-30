"""R22: additive V4 Flash module sensitivity with frozen R21 scoring. Run via run.sh."""

import concurrent.futures as futures
import datetime, fcntl, json, os, random, shutil, sqlite3, sys, tempfile, threading, time
from pathlib import Path
import httpx
from openai.types.chat import ChatCompletion
import run16 as base
from boundary19 import install as alias_guard

base.install()
alias_guard(base.r2_common)
from run16 import OUT, PRO, CASES, read, save
from pilot_revised import PROVIDER, REQUEST, provider_blocks
import cells22 as cells
import r4_paired as paired
from r3_synthesis import result

HOME = OUT / "revised22"
SRC = Path(__file__).resolve().parent
MODEL = "deepseek-ai/DeepSeek-V4-Flash"
assert MODEL == REQUEST == PRO["model"] and PROVIDER == "https://api.siliconflow.cn/v1"
assert len(CASES) == 20 and set(PRO["blocks"]) == {"1", "2", "3"}
positions = [(k, t) for k in sorted(PRO["blocks"]) for t in sorted(CASES)]
random.Random(24031).shuffle(positions)


def seed(k, t):
    return PRO["blocks"][k]["seeds"][t]


def settings(messages, s, **opts):
    return dict(
        model=MODEL,
        temperature=0.3,
        seed=s,
        max_tokens=3072,
        extra_body={"enable_thinking": False},
        messages=messages,
        **opts,
    )


def prompts(messages, active):
    if (
        active
        and len(messages) > 1
        and any("def " + k + "(" in messages[1]["content"] for k in cells.ACTIVE)
    ):
        messages[1]["content"] = messages[1]["content"].replace(
            "without R/C prefixes", "without R/C/X/Q/M prefixes"
        )
    return messages


def history_at(root, k, t, meter):
    folder = root / k / t
    folder.mkdir(parents=True, exist_ok=True)
    h, err = paired.analog(meter, t, "reuse", seed(k, t), folder)
    r = result(t, "reuse", h, err)
    save(folder / "history.json", h)
    save(folder / "result.json", r)
    return r


def fixtures(tmp):
    samples = {
        "voltage_follower": ["vf", "a", "z", "vp", "vn"],
        "opamp_feedback": [
            "op",
            "a",
            "b",
            "c",
            "d",
            "e",
            "vp",
            "vn",
            "f",
            "12k",
            "21k",
        ],
        "npn_stage": ["q", "c", "e", "col", "b", "em", "vp", "0", "3k", "1k"],
        "nmos_stage": ["m", "m", "d", "g", "s", "0", "2k"],
        "parallel_rc": ["p", "p", "s", "0", "12k", "8n"],
    }
    items = [dict(name=k, args=v) for k, v in samples.items()]
    text, events = cells.export(
        json.dumps(dict(python="circuit=Circuit('probe')", instances=items)),
        list(samples),
        tmp / "positive",
    )
    assert len(events) == len(items) and all(x["expanded"] for x in events)
    assert "2N2222" in text and "EDA_NMOS" in text and text.count("LM2904") == 2
    from unified_benchmark import fixed_model_deck

    fixed_model_deck(text + "\n.end\n")
    bad = [
        dict(name="voltage_follower", args=["x", "a", "a", "p", "n"]),
        dict(name="npn_stage", args=samples["npn_stage"][:-1]),
        dict(name="unknown", args=[]),
        dict(name="nmos_stage", args=samples["nmos_stage"][:-1] + ["0"]),
    ]
    for i, x in enumerate(bad):
        try:
            cells.export(
                json.dumps(dict(python="circuit=Circuit('probe')", instances=[x])),
                list(samples),
                tmp / f"negative{i}",
            )
        except ValueError:
            continue
        raise AssertionError(i)
    return text


def replay_passive(tmp):
    db = sqlite3.connect(
        (OUT / "revised21/combined/replay.sqlite").as_uri() + "?mode=ro&immutable=1",
        uri=True,
    )
    old = {
        (k, t, slot): (json.loads(q), json.loads(r))
        for k, t, slot, q, r in db.execute(
            "select k,t,slot,request,response from trace where arm='reuse' and model='v4'"
        )
    }
    db.close()
    assert len(old) == 197

    class Replay:
        def __init__(self, k, t):
            self.k = k
            self.t = t
            self.n = 0

        def call(self, task, arm, phase, messages, s, **opts):
            self.n += 1
            slot = (
                "planning_1" if phase == "planning" else "generation_" + str(self.n - 1)
            )
            q, r = old[self.k, self.t, slot]
            actual = settings(messages, s, **opts)
            if q != actual:
                different = [x for x in q if q[x] != actual.get(x)]
                print(
                    "DIFF",
                    self.k,
                    self.t,
                    slot,
                    different,
                    [
                        (len(x["content"]), len(y["content"]))
                        for x, y in zip(q["messages"], messages)
                    ],
                )
                raise AssertionError("Replay prompt mismatch")
            return ChatCompletion.model_validate(r)

    def replay_one(pos):
        k, t = pos
        m = Replay(k, t)
        rr = history_at(tmp, k, t, m)
        return m.n, rr["effective"]

    with futures.ThreadPoolExecutor(4) as pool:
        results = list(pool.map(replay_one, positions))
    totals = [sum(col) for col in zip(*results)]
    print("passive replay (requests, effective)", totals)
    assert totals == [197, 30]
    return totals


def preflight():
    with tempfile.TemporaryDirectory(dir=HOME) as work:
        tmp = Path(work)
        original = dict(paired.CELLS)
        cells.install()
        text = fixtures(tmp)
        print("fixtures OK", text)
        paired.CELLS.clear()
        paired.CELLS.update(original)
        totals = replay_passive(tmp / "replay")
    save(HOME / "preflight.json", dict(passive=totals, negative=4, probe=text))


def protocol():
    # Save actual selector, no-selection and all-selected templates. No historical answers as model input.
    class Captured(Exception):
        pass

    class Templates:
        def __init__(self):
            self.prompts = {}

        def call(self, task, arm, phase, messages, s, **opts):
            if phase == "planning":
                self.prompts[task, "select"] = messages
                from types import SimpleNamespace as Obj

                return Obj(
                    choices=[
                        Obj(message=Obj(content=json.dumps(dict(cells=self.names))))
                    ]
                )
            self.prompts[task, "all" if self.names else "empty"] = prompts(
                messages, True
            )
            raise Captured

    cap = Templates()
    with tempfile.TemporaryDirectory(dir=HOME) as work:
        for t in sorted(CASES):
            for cap.names in ([], list(paired.CELLS)):
                try:
                    paired.analog(
                        cap,
                        t,
                        "reuse",
                        seed("1", t),
                        Path(work) / t / str(len(cap.names)),
                    )
                except Captured:
                    pass
                else:
                    raise AssertionError(t)
    return dict(
        label="post-hoc additional active helpers; R21 main results unchanged",
        comparator="archived R21 passive reuse, feedback-only and Full, matched by task and repeat; separate run time",
        model=MODEL,
        provider=PROVIDER,
        temperature=0.3,
        max_tokens=3072,
        enable_thinking=False,
        positions=[[k, t, seed(k, t)] for k, t in positions],
        limits=dict(
            total_HTTP_attempts=240,
            selection_slots=60,
            generation_slots=180,
            per_trial=[1, 3],
        ),
        stop="first joint acceptance per trial; invalid selection retains zero; log transport separately; no quality retries or scale-up",
        outcomes="effective excluding first/final or last-step instance rename, raw, selections, expansion and accepted instances, generations and tokens; task-paired descriptive differences only",
        cells=paired.CELLS,
        ports=paired.PORTS,
        templates={
            t: {k: cap.prompts[t, k] for k in ["select", "all", "empty"]}
            for t in sorted(CASES)
        },
    )


def freeze():
    assert read(HOME / "preflight.json")["passive"] == [197, 30]
    cells.install()
    plan = protocol()
    f = HOME / "frozen"
    f.mkdir()
    for src in sorted([*SRC.glob("*.py"), SRC / "run.sh"]):
        shutil.copy2(src, f / src.name)
    save(f / "protocol.json", plan)
    save(
        f / "timestamp.json",
        dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat()),
    )
    for x in f.iterdir():
        x.chmod(0o400)
    f.chmod(0o500)
    print("FROZEN", len(plan["positions"]), len(plan["templates"]), len(plan["cells"]))


LOCK = threading.Lock()
STOP = HOME / "STOP"
ledger = HOME / "transport.jsonl"


def log(event):
    with ledger.open("a") as file:
        file.write(json.dumps(dict(time=time.time(), **event)) + "\n")
        file.flush()
        os.fsync(file.fileno())


def halt(reason):
    if not STOP.exists():
        STOP.write_text(reason)
    raise RuntimeError(reason)


def send(q, dest, position):
    wire = dict(q)
    wire.update(wire.pop("extra_body"))
    for retry in range(3):
        with LOCK:
            if STOP.exists():
                raise RuntimeError("STOP")
            if limits["http"] >= 240:
                halt("HTTP budget")
            limits["http"] += 1
            idx = limits["http"]
            log(dict(i=idx, kind="send", slot=position))
        try:
            resp = client.post(PROVIDER + "/chat/completions", json=wire)
            status = resp.status_code
        except httpx.TransportError as exc:
            status = type(exc).__name__
            resp = None
        if status == 200:
            body = resp.json()
            save(dest / "response.json", body)
            with LOCK:
                log(dict(i=idx, kind="reply", slot=position, status=200))
            return body
        txt = resp.text.lower() if resp is not None else ""
        flags = [
            x
            for x in (
                "insufficient",
                "quota",
                "balance",
                "余额",
                "额度",
                "permission",
                "model not found",
                "model_not_found",
                "unauthorized",
                "rate limit",
                "sensitive",
                "overloaded",
                "not support",
            )
            if x in txt
        ]
        with LOCK:
            log(dict(i=idx, kind="error", slot=position, status=status, flags=flags))
            if status == 402 or set(flags) & {
                "insufficient",
                "balance",
                "余额",
                "额度",
            }:
                halt("provider balance")
            if (
                isinstance(status, int) and status not in (429, 500, 502, 503, 504)
            ) or retry == 2:
                halt(f"provider {status} {flags}")
        time.sleep(4 * (retry + 1))


class Meter:
    def __init__(self, k, t, offline=False):
        self.k = k
        self.t = t
        self.n = 0
        self.offline = offline

    def call(self, task, arm, phase, messages, s, **opts):
        k = self.k
        t = self.t
        n = self.n
        self.n += 1
        assert (
            task == t
            and arm == "reuse"
            and n <= 3
            and phase == ("planning" if n == 0 else "generation")
            and s == seed(k, t) + max(0, n - 1)
        )
        q = settings(prompts(messages, True), s, **opts)
        slot = "planning_1" if not n else f"generation_{n}"
        if n == 0:
            assert q["messages"] == plan["templates"][t]["select"]
        position = f"{k}/{t}/{slot}"
        dest = HOME / "live" / position
        if (dest / "request.json").exists():
            assert read(dest / "request.json") == q
        else:
            assert not self.offline
            save(dest / "request.json", q)
        if (dest / "response.json").exists():
            body = read(dest / "response.json")
        else:
            assert not self.offline
            body = send(q, dest, position)
        assert (
            body["model"] == MODEL
            and body["id"]
            and body["choices"][0]["finish_reason"] in ("stop", "length")
        )
        u = body["usage"]
        assert (
            u["prompt_tokens"] > 0
            and u["completion_tokens"] > 0
            and u["total_tokens"] == u["completion_tokens"] + u["prompt_tokens"]
        )
        return ChatCompletion.model_validate(body)


def one(pos):
    if STOP.exists():
        return
    k, t = pos
    folder = HOME / "live" / k / t
    if (folder / "result.json").exists():
        return
    try:
        m = Meter(k, t)
        with tempfile.TemporaryDirectory(dir=HOME) as work:
            root = Path(work)
            rr = history_at(root, k, t, m)
            temp = root / k / t
            assert rr["generations"] == m.n - 1
            for file in sorted(temp.iterdir(), key=lambda p: p.name == "result.json"):
                target = folder / file.name
                if target.exists():
                    assert target.is_file() and read(target) == read(file)
                else:
                    file.rename(target)
        with LOCK:
            limits["done"] += 1
            print("completed", limits["done"], "HTTP", limits["http"], flush=True)
    except Exception as e:
        import traceback

        with LOCK:
            if not STOP.exists():
                STOP.write_text(type(e).__name__)
            print(
                "Stopped",
                k,
                t,
                type(e).__name__,
                STOP.read_text(),
                [(x.name, x.lineno) for x in traceback.extract_tb(e.__traceback__)][
                    -5:
                ],
            )
            return


def verify_frozen():
    for f in (HOME / "frozen").glob("*.py"):
        assert f.read_bytes() == (SRC / f.name).read_bytes()
    cells.install()
    plan = read(HOME / "frozen/protocol.json")
    assert plan == protocol()
    return plan


if __name__ == "__main__":
    assert __debug__
    cmd = sys.argv[1]
    with (HOME / "study.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if cmd == "preflight":
            preflight()
        elif cmd == "freeze":
            freeze()
        elif cmd == "live":
            assert not STOP.exists()
            plan = verify_frozen()
            providers = provider_blocks(Path("../.env"))
            cfg = providers.get(MODEL) or providers["deepseek-ai/DeepSeek-V4.1-Flash"]
            assert cfg["URL"].rstrip("/") == PROVIDER and cfg["KEY"]
            limits = dict(
                http=sum(
                    json.loads(l)["kind"] == "send"
                    for l in ledger.read_text().splitlines()
                )
                if ledger.exists()
                else 0,
                done=len(list((HOME / "live").glob("*/*/result.json"))),
            )
            with httpx.Client(
                timeout=220,
                follow_redirects=False,
                headers={"Authorization": "Bearer " + cfg["KEY"]},
            ) as client:
                if not limits["done"]:
                    one(positions[0])
                assert not STOP.exists()
                with futures.ThreadPoolExecutor(max_workers=5) as pool:
                    list(pool.map(one, positions))
            assert not STOP.exists() and limits["done"] == 60 and limits["http"] <= 240
            print("FINISHED", limits)
        else:
            raise ValueError(cmd)
