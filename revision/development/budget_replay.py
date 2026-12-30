"""Offline validation of a prospective equal-cap generation policy. Never issue API calls."""
from archive import ROOT, FINAL, CASES, read, write
from types import SimpleNamespace
from copy import deepcopy
import sys
sys.path.insert(0,str(ROOT/'revision/development'))
import netlist_engine
from repair_history import repair_feedback
from unified_benchmark import MODEL_CONTRACT
from runtime_experts.filter_expert import FilterExpert
from runtime_experts.opamp_amplifier_expert import OpAmpAmplifierExpert
from runtime_experts.bjt_amplifier_expert import BjtAmplifierExpert
from runtime_experts.led_constant_current_expert import LedConstantCurrentExpert
from runtime_experts.zener_regulator_expert import ZenerRegulatorExpert

EXPERTS=dict(filter=FilterExpert,opamp_amplifier=OpAmpAmplifierExpert,bjt_amplifier=BjtAmplifierExpert,
             zener_regulator=ZenerRegulatorExpert,led_constant_current=LedConstantCurrentExpert)
CAP=3


def generate(engine,expert,plan,folder,arm,seed,history):
    if arm not in ('full','equal_call'):raise ValueError(arm)
    if len(history)>=CAP or any(h['passed'] for h in history):raise StopIteration
    repair=arm=='full' and bool(history)
    n=len(history)+1
    return engine.generate_spice(deepcopy(plan),expert,iteration=n if repair else 1,
        previous_spice=history[-1]['deck'] if repair else None,
        feedback=repair_feedback(history) if repair else None,
        retrieved_path=str(folder/'retrieved.json'),temperature=.3,seed=seed+n-1)


class RequestCaptured(Exception):pass


class ArchiveClient:
    def __init__(self):self.chat=SimpleNamespace(completions=self)
    def create(self,**kwargs):
        self.request=kwargs
        if self.response is None:raise RequestCaptured
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.response))])
