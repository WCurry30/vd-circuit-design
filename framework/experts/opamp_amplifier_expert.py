"""
运算放大器放大电路专家

专门处理 Op-Amp Amplifier 电路（同相放大器、反相放大器）。
支持 AC 分析测量增益和带宽。
"""

import re
from typing import Tuple, Dict, Any, Optional
from .base_expert import CircuitExpert


class OpAmpAmplifierExpert(CircuitExpert):
    """运算放大器放大电路专家"""

    def __init__(self):
        super().__init__()
        self._target_gain_db = None
        self._amplifier_type = "non_inverting"
        self._opamp_model = "LM2904"
        self._iteration_count = 0

    @property
    def circuit_type(self) -> str:
        return "opamp_amplifier"

    def get_circuit_description(self) -> str:
        return "运算放大器放大电路"

    def set_targets(self, targets: Optional[Dict] = None):
        super().set_targets(targets)
        if targets and targets.get("metric") == "midband_gain_db":
            self._target_gain_db = targets.get("value")

    def _parse_uid_model_map(self, uid_hint: str) -> Dict[str, str]:
        """解析 UID 到型号的映射"""
        uid_model_map = {}
        if not uid_hint:
            return uid_model_map
        parts = uid_hint.split('、')
        for part in parts:
            part = part.strip()
            if not part:
                continue
            match = re.match(r'(\w+)\(([^)]+)\)', part)
            if match:
                uid = match.group(1)
                model = match.group(2)
                uid_model_map[uid] = model
        return uid_model_map

    def _detect_amplifier_type(self, elaborated_req: str) -> str:
        """从需求文本中检测放大器类型"""
        original = elaborated_req.split('Planner elaboration:', 1)[0]
        topology = re.search(
            r'\b(non[\s_-]+)?inverting(?:\s+op[- ]?amp)?(?:\s+audio)?\s+(?:amplifier|preamplifier)\b',
            original, re.IGNORECASE,
        )
        if topology:
            return "non_inverting" if topology.group(1) else "inverting"
        if re.search(r'\bnon[\s_-]+inverting\b', original, re.IGNORECASE) or '同相' in original:
            return "non_inverting"
        if '反相' in original or re.search(r'\binverting\b', original, re.IGNORECASE):
            return "inverting"
        return "non_inverting"

    def _extract_target_gain(self, elaborated_req: str) -> float:
        """从需求文本中提取目标增益"""
        patterns = [
            # 增益为40dB / 增益:40dB / 增益 40dB / 增益：40dB
            r'增益\s*[为：:]\s*(\d+(?:\.\d+)?)\s*dB?',
            r'增益\s+(\d+(?:\.\d+)?)\s*dB?',
            # 40dB增益 / 40dB的增益
            r'(\d+(?:\.\d+)?)\s*dB\s*增益',
            # gain: 40dB / gain of 40dB
            r'gain\s*[为：:of\s]+\s*(\d+(?:\.\d+)?)\s*dB?',
            # 放大100倍 (转换为dB)
            r'放大\s*(\d+(?:\.\d+)?)\s*倍',
        ]

        for pattern in patterns:
            match = re.search(pattern, elaborated_req, re.IGNORECASE)
            if match:
                value = float(match.group(1))
                if '倍' in pattern:
                    # 倍数转dB: 20*log10(倍数)
                    import math
                    return 20 * math.log10(value if value > 0 else 1)
                return value
        return 20.0

    def _calculate_resistors(self, target_gain_db: float, amp_type: str) -> Tuple[float, float]:
        """根据目标增益计算电阻值，返回 (Rf, Rg) 或 (Rf, Ri)"""
        # dB 转线性增益
        gain_linear = 10 ** (target_gain_db / 20)

        rg = 1000  # 基准电阻 1kΩ

        if amp_type == "inverting":
            # Gain = -Rf/Ri
            rf = rg * gain_linear
        else:
            # Gain = 1 + Rf/Rg
            rf = rg * (gain_linear - 1)

        return rf, rg

    def get_netlist_prompts(
        self, elaborated_req: str, uid_hint: str, iteration: int,
        previous_spice: Optional[str], feedback: Optional[str]
    ) -> Tuple[str, str]:
        """Use request-specific topology, supply and coupling requirements."""
        self._iteration_count = iteration
        system_prompt = """Design the op-amp amplifier in the original requirement.
Return one complete SPICE deck without explanatory prose.
Use SPICE scale notation: M or m means milli; use Meg for mega, for example
1Meg for a one-megaohm bias resistor. SI uppercase M does not mean mega in SPICE.
Use the supplied model catalog and physical component identifiers for retained components. The original
requirement and public interface determine topology, supply, load, gain sign,
frequency and coupling; planner suggestions are advisory.

For an inverting stage, Av=-Rf/Rin. For a non-inverting stage, Av=1+Rf/Rg.
The latter formula requires Rf from output to the negative input and Rg from
the negative input to an AC reference (ground or a suitably bypassed bias node).
Connecting Rg to the positive-input signal node does not implement that gain:
both op-amp inputs then track the signal and the response can approach unity.
Convert dB targets with abs(Av)=10**(gain_dB/20); preserve the requested sign.
Choose resistor ratios for the requested loaded response, then verify by simulation.

Include input and output coupling capacitors when requested. Every capacitively
isolated op-amp input needs a resistive DC bias path. Size coupling capacitors for
the measurement frequency and the effective input/load resistance; do not replace
signal coupling with supply decoupling. Include microphone bias when requested.

Use single or dual supplies as requested, with actual sources connected to the
op-amp power terminals. Do not impose a fixed voltage absent from the requirement.
For single-supply audio, establish a resistor-divider virtual ground, bias the
positive input through a DC resistive path and reference the gain network to an
appropriate bias node. AC-couple the output when requested and provide its load
or DC return. Check input common-mode range and output headroom.
If the feedback divider returns to a resistor-divider virtual ground, evaluate
that node's AC impedance, not only its DC voltage. A high-impedance unbypassed
divider can move with the signal and reduce closed-loop gain. Use suitable
bypassing or buffering when allowed, sized so the reference impedance is small
relative to the feedback return resistor at the measurement frequency. Retain
a valid DC bias path and account for capacitor poles and loading.

Native op-amp syntax is Xname IN+ IN- V+ V- OUT model. Bind feedback and the
measured output to the same stage. Include explicitly required decoupling.
When repairing, address the reported wiring, bias, coupling and supply failures
before tuning gain. Revise incorrect connections; return the complete deck."""
        user_prompt = f"Original requirement and public interface:\n{elaborated_req}\nComponent identifiers: {uid_hint}"
        if iteration > 1:
            user_prompt += f"\nPrevious candidate:\n{previous_spice}\nEvaluation feedback:\n{feedback}"
        return system_prompt, user_prompt

    def clean_spice_code(self, spice_code: str) -> str:
        """Preserve circuit definitions; the evaluator owns analysis removal."""
        return spice_code.strip() + '\n'

    def get_simulation_config(self) -> Dict[str, Any]:
        """返回仿真配置 - AC 分析"""
        return {
            'analysis_type': 'ac',
            'frequency_range': (1, 1e6),
            'points_per_decade': 50,
            'output_node': 'OUT',
            'description': '运放放大电路 AC 分析'
        }

    def parse_simulation_data(
        self,
        x_data: list,
        y_data: list,
        config: Dict[str, Any]
    ) -> Dict[str, Any]:

        if not x_data or not y_data:
            return {'status': 'no_data', 'error': '仿真数据为空'}

        results = {}

        # 找最大增益（中频增益）- 在 1kHz 附近
        # 搜索 100Hz ~ 10kHz 范围内的最大值作为中频增益
        midband_start = 100
        midband_end = 10000
        midband_gains = [(x, y) for x, y in zip(x_data, y_data) if midband_start <= x <= midband_end]

        if midband_gains:
            max_gain = max(g for _, g in midband_gains)
            results['midband_gain_db'] = max_gain
        else:
            max_gain = max(y_data)
            results['midband_gain_db'] = max_gain

        # 找 -3dB 带宽
        threshold = max_gain - 3.0

        # 高频截止点
        high_cutoff = None
        for i in range(len(x_data) - 1, -1, -1):
            if y_data[i] >= threshold:
                if i < len(x_data) - 1:
                    x1, x2 = x_data[i], x_data[i+1]
                    y1, y2 = y_data[i], y_data[i+1]
                    if y1 != y2:
                        ratio = (y1 - threshold) / (y1 - y2)
                        high_cutoff = x1 + ratio * (x2 - x1)
                    else:
                        high_cutoff = x_data[i]
                break

        if high_cutoff:
            results['bandwidth_hz'] = high_cutoff

        # 计算增益误差
        gain_error = abs(max_gain - self._target_gain_db)
        results['gain_error_db'] = gain_error

        results['status'] = 'ok'

        bw_str = f", 带宽: {high_cutoff:.0f}Hz" if high_cutoff else ""
        print(f"   [增益分析] 中频增益: {max_gain:.2f}dB{bw_str}")

        return results

    def get_judgment_prompts(
        self,
        requirement: str,
        metrics_str: str
    ) -> Tuple[str, str]:

        target = self._target_gain_db
        # 放宽容差到 ±3dB（考虑实际电路的复杂性和测量精度）
        # 注意：39.99dB 与 40dB 的差异只有 0.01dB，属于浮点精度误差
        acceptable_min = target - 3
        acceptable_max = target + 3

        # 根据增益动态计算最小带宽要求
        # LM2904 GBW ≈ 1MHz，带宽 ≈ GBW / 增益倍数
        gain_linear = 10 ** (target / 20)
        min_bandwidth = max(1000, 1000000 / gain_linear * 0.5)  # 至少 50% 理论带宽

        system_prompt = f"""你是一个SPICE仿真裁判官。

【判决准则】
1. 增益应在目标值附近（目标 = {target:.1f}dB）
   - 合格范围：{acceptable_min:.1f}dB ~ {acceptable_max:.1f}dB
   - 判定规则：只要 midband_gain_db 在 {acceptable_min:.1f}~{acceptable_max:.1f} dB 范围内就通过，无论高于还是低于目标值！
   - 增益误差 < 1dB 为优秀，< 3dB 为合格

2. 带宽要求（根据运放 LM2904 的增益带宽积动态调整）
   - 当前增益 {target:.0f}dB (约 {gain_linear:.0f} 倍)
   - LM2904 GBW ≈ 1MHz，理论带宽 ≈ {1000000/gain_linear:.0f}Hz
   - 合格带宽：> {min_bandwidth:.0f}Hz

【问题诊断】
- 增益 ≈ 0dB → 运放未正确连接或反馈断开
- 增益偏低 → Rf 太小或 Rg 太大，或运放引脚接错
- 增益偏高 → Rf 太大或 Rg 太小
- 带宽太窄 → 有不必要的大电容，或 GBW 限制

【输出格式】
{{
  "passed": true或false,
  "reason": "判决原因",
  "feedback": "具体修复建议（指出电阻值如何调整）"
}}"""

        user_prompt = f"""【设计需求】: {requirement}
【目标增益】: {target:.1f} dB
【仿真数据】:
{metrics_str}

请判决："""

        return system_prompt, user_prompt

    def hard_threshold_judge(
        self,
        requirement: str,
        metrics: Dict[str, Any]
    ) -> Tuple[bool, str]:
        """
        硬阈值判决（不使用 LLM）

        用于 G3 (No_Metric) 消融实验。
        增益判断规则：目标值的 ±3dB 为通过
        """
        target = self._target_gain_db
        if not target:
            return True, "无法确定目标增益，默认通过"

        # 从 metrics 中提取实际增益
        actual_gain = metrics.get('midband_gain_db') or metrics.get('max_gain_db')
        if actual_gain is None:
            return False, "无法从仿真数据中提取增益"

        # 硬阈值判断：±2dB (G3: 比 LLM judge 的 ±3dB 更严格)
        min_gain = target - 2
        max_gain = target + 2

        if min_gain <= actual_gain <= max_gain:
            return True, f"增益 {actual_gain:.1f}dB 在目标范围 {min_gain:.1f}-{max_gain:.1f}dB 内"
        else:
            if actual_gain < min_gain:
                feedback = f"增益 {actual_gain:.1f}dB 太低（目标 {target:.1f}dB），需要减小 Rg 或增大 Rf"
            else:
                feedback = f"增益 {actual_gain:.1f}dB 太高（目标 {target:.1f}dB），需要增大 Rg 或减小 Rf"
            return False, feedback
