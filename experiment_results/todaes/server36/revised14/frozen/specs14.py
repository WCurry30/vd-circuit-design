from math import pi, sqrt
from transfer14 import SCOPES
from copy import deepcopy
import json


def suite(cases):
    op = "OperationalAmplifiersAndLinearICs_3E"
    for k, kind in enumerate(SCOPES):
        for j in range(2):
            idx = 2 * k + j + 1
            t = f"blind14_{idx:02}"
            v = [6, 9][j]
            load = [12000, 27000][j]
            f = [400, 1200][j]
            double = k < 2
            signal = "VIP INP 0 DC 0 AC 1\nVIN INN 0 DC 0 AC 1" if double else "VIN IN 0 DC 0 AC 1"
            power = f"VCC VCC 0 DC {v}\nVEE VEE 0 DC -{v}"
            dc = {"VCC": v, "VEE": -v}
            nodes = dict(input="IN", output="OUT")
            tests = []

            def test(y, hz, metric="gain_real_v_per_v", tol=0.1, sources=None, inp=None, interval=None):
                cond = dict(frequency_hz=hz, resistances={"RLOAD": load})
                if dc:
                    cond["dc_sources"] = dc.copy()
                if sources:
                    cond["ac_sources"] = {"VIP": [sources[0], 0], "VIN": [sources[1], sources[2]]}
                else:
                    cond["ac_sources"] = {"VIN": [1, 0]}
                target = dict(metric=metric, value=y, tolerance=tol)
                if interval:
                    target.update(minimum=interval[0], maximum=interval[1])
                tests.append(dict(nodes=deepcopy(inp or nodes), target=target, condition=cond))

            mag = "gain_at_frequency_v_per_v"
            source = op
            if k == 0:
                page = "p.133"
                a, b = [(2, 3), (1.5, 4)][j]
                req = (
                    f"Design a two-input inverting summing amplifier with OUT = -{a} INP - {b} INN at {f} Hz."
                )
                circuit = (
                    f"RP INP S {60000 / a}\nRN INN S {60000 / b}\nRF S OUT 60k\nX1 0 S VCC VEE OUT LM2904"
                )
                wrong = ("60k", "6k")
                broken = ("RP INP", "RP INN")
                for val, src, port in [
                    (-a, (1, 0, 0), "INP"),
                    (-b, (0, 1, 0), "INN"),
                    (-a - b, (1, 1, 0), "INP"),
                ]:
                    test(val, f, sources=src, inp=dict(input=port, output="OUT"))
            elif k == 1:
                page = "Sec.6.2"
                g = [4, 7][j]
                req = f"Design a three-op-amp instrumentation amplifier for a bridge sensor. At {f} Hz target OUT = {g} (INP - INN), and at most 20 mV output for a 1 V common-mode AC input."
                circuit = f"XA INP A VCC VEE P LM2904\nXB INN B VCC VEE N LM2904\nRA A P 30k\nRB B N 30k\nRG A B {60000 / (g - 1)}\nR1 P Y 10k\nR2 Y 0 10k\nR3 N Z 10k\nR4 Z OUT 10k\nXC Y Z VCC VEE OUT LM2904"
                wrong = ("RG A B ", "RG A B 1e6 $ ")
                broken = ("R1 P", "R1 N")
                test(g, f, sources=(0.5, 0.5, 180), inp=dict(input="INP", input_negative="INN", output="OUT"))
                test(
                    0,
                    f,
                    "output_ac_magnitude_v",
                    sources=(1, 1, 0),
                    inp=dict(input="INP", output="OUT"),
                    interval=(0, 0.02),
                )
            elif k == 2:
                page = "Sec.10.3"
                g = [2, 3][j]
                req = f"Design a band-limited inverting op-amp differentiator. Set the input RC corner at {f} Hz and the high-frequency gain magnitude to {g}. Meet the specified signed real gain at the corner and magnitudes a decade below and above."
                circuit = f"C1 IN A {1 / (2 * pi * f * 10000):.12g}\nR1 A S 10k\nRF S OUT {g * 10}k\nX1 0 S VCC VEE OUT LM2904"
                wrong = ("R1 A S 10k", "R1 A S 100k")
                broken = ("R1 A S", "R1 IN S")
                test(-g / 2, f)
                test(g / sqrt(101), f / 10, mag)
                test(10 * g / sqrt(101), 10 * f, mag)
            elif k == 3:
                source = "SemiconductorDevices"
                page = "Sec.7.4"
                v = [9, 12][j]
                load = [2200, 4700][j]
                power = f"VCC VCC 0 DC {v}"
                dc = {"VCC": v}
                req = f"Design a divider-biased NPN common-collector amplifier for AC impedance buffering. Maintain signed real gain between 0.93 and 1.01 at {f} Hz and {f * 5} Hz."
                circuit = "C1 IN B 10u\nR1 VCC B 22k\nR2 B 0 22k\nQ1 VCC B E 2N2222\nRE E 0 1k\nC2 E OUT 10u"
                wrong = ("C2 E OUT 10u", "C2 E OUT 10p")
                broken = ("C2 E OUT", "C2 B OUT")
                for freq in (f, 5 * f):
                    test(0.97, freq, interval=(0.93, 1.01))
            else:
                source = "ACElectricalCircuitAnalysis"
                page = "Sec.8.2"
                dc = {}
                power = ""
                f = [2000, 5000][j]
                load = [100, 220][j]
                q = [2, 4][j]
                w = 2 * pi * f
                req = f"Design a passive series RLC resonant band-pass network centered at {f} Hz with loaded Q of {q}. Measure the response across the resistive termination at resonance and at half and twice that frequency."
                circuit = f"L1 IN J {q * load / w:.12g}\nC1 J OUT {1 / (w * q * load):.12g}"
                wrong = ("L1 IN J ", "L1 IN J 1 $ ")
                broken = ("C1 J OUT", "C1 IN OUT")
                test(1, f, tol=0.05)
                for freq in (f / 2, 2 * f):
                    test(1 / sqrt(1 + (1.5 * q) ** 2), freq, mag)
            req += f" Use dual {v} V rails." if k < 3 else f" Use a single {v} V rail." if k == 3 else ""
            req += f" Drive a {load} ohm load."
            case = deepcopy(cases["eda_201"])
            case.pop("reference_sha256", None)
            prefix = case["interface"].split("Acceptance tests:")[0]
            if double:
                prefix = prefix.replace("Use IN for a signal input", "Use INP and INN for inputs").replace(
                    "use VIN from IN to 0", "use VIP from INP to 0 and VIN from INN to 0"
                )
            case.update(
                id=t,
                user_requirement=req,
                checks=tests,
                targets=deepcopy(tests[0]["target"]),
                topology=kind,
                exposure="held_topology",
                interface=prefix + "Acceptance tests:\n" + json.dumps(tests, indent=2),
            )
            if k == 3:
                case["operating_point_requirement"] = "npn_forward_active_v1"
            assert all(x[0] in circuit for x in (wrong, broken))
            cards = [circuit, circuit.replace(*wrong), circuit.replace(*broken)]
            yield (
                case,
                source,
                page,
                [
                    f"* Offline qualification\n{signal}\n{power}\n{x}\nRLOAD OUT 0 {load}\n.end\n"
                    for x in cards
                ],
            )
