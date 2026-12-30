"""
稳压二极管并联稳压电路专家

专门处理 Zener Diode Shunt Regulator 电路。
涉及时域（Tran 瞬态分析），验证输出电压稳定性和纹波抑制能力。
"""

import re
from typing import Tuple, Dict, Any, Optional
from .base_expert import CircuitExpert


class ZenerRegulatorExpert(CircuitExpert):
    """稳压二极管并联稳压电路专家"""

    def __init__(self):
        super().__init__()
        self._zener_model = "1N4733A"
        self._zener_voltage = 5.1

    def set_targets(self, targets: Optional[Dict] = None):
        super().set_targets(targets)
        if targets and targets.get("metric") == "v_out_avg_v":
            self._zener_voltage = targets.get("value")  # 覆盖模型查找值

    @property
    def circuit_type(self) -> str:
        return "zener_regulator"

    def get_circuit_description(self) -> str:
        return "稳压二极管并联稳压电路"

    def _parse_uid_model_map(self, uid_hint: str) -> Dict[str, str]:
        uid_model_map = {}
        parts = uid_hint.split('、')
        for part in parts:
            match = re.match(r'(\w+)\(([^)]+)\)', part.strip())
            if match:
                uid = match.group(1)
                model = match.group(2)
                uid_model_map[uid] = model
        return uid_model_map

    def _extract_zener_voltage(self, model: str) -> float:
        zener_voltages = {
            '1N4728': 3.3, '1N4728A': 3.3,
            '1N4729': 3.6, '1N4729A': 3.6,
            '1N4730': 3.9, '1N4730A': 3.9,
            '1N4731': 4.3, '1N4731A': 4.3,
            '1N4732': 4.7, '1N4732A': 4.7,
            '1N4733': 5.1, '1N4733A': 5.1,
            '1N4734': 5.6, '1N4734A': 5.6,
            '1N4735': 6.2, '1N4735A': 6.2,
            '1N4736': 6.8, '1N4736A': 6.8,
            '1N4737': 7.5, '1N4737A': 7.5,
            '1N4738': 8.2, '1N4738A': 8.2,
            '1N4739': 9.1, '1N4739A': 9.1,
            '1N4740': 10.0, '1N4740A': 10.0,
            '1N4741': 11.0, '1N4741A': 11.0,
            '1N4742': 12.0, '1N4742A': 12.0,
            '1N4743': 13.0, '1N4743A': 13.0,
            '1N4744': 15.0, '1N4744A': 15.0,
            '1N4745': 16.0, '1N4745A': 16.0,
            '1N4746': 18.0, '1N4746A': 18.0,
            '1N4747': 20.0, '1N4747A': 20.0,
            '1N4748': 22.0, '1N4748A': 22.0,
            '1N4749': 24.0, '1N4749A': 24.0,
            '1N4750': 27.0, '1N4750A': 27.0,
            '1N4751': 30.0, '1N4751A': 30.0,
        }
        model_upper = model.upper()
        return zener_voltages.get(model_upper, 5.1)

    def get_netlist_prompts(
        self,
        elaborated_req: str,
        uid_hint: str,
        iteration: int,
        previous_spice: Optional[str],
        feedback: Optional[str]
    ) -> Tuple[str, str]:
        """Generate supply-connected shunt or buffered regulator guidance."""
        system_prompt = f"""Design the Zener regulator specified in the requirement.
Return one complete SPICE deck without surrounding prose.
Use the provided component identifiers: {uid_hint}.
The public interface determines input/output nodes, supply and load names,
device models, targets and test conditions. Component-library hints do not
override that interface. Include an explicit nonzero DC supply and every
required load. A node label alone is not a power source.

For a shunt regulator, connect the feed resistor from the powered supply node
to the regulated node, the Zener cathode to that node and anode to ground,
and the load from that node to ground. Check that the feed resistor actually
shares a node with the supply; do not use a disconnected input alias.
At minimum input and maximum load, require
(Vin_min - Vz)/Rfeed > Iload_max + Iz_min.
At maximum input and minimum load, check Zener and resistor dissipation.
Use the provided model and simulate its loaded operating point; the nominal
Zener voltage alone does not establish regulation.

Include a buffer only when requested. For an NPN emitter follower, connect the
collector to the supply, base to the biased Zener node and emitter to OUT.
Account for base current and Vout approximately Vz - Vbe. The Zener node and
OUT are distinct in this topology. For an explicitly requested op-amp buffer,
provide its supply rails and negative feedback from its own output.
Do not add a buffer to an unbuffered shunt requirement.
Use native device terminal ordering and the supplied model catalog.

On repair, first resolve parsing and connectivity errors, then verify supply,
load, bias current and voltage under each requested condition. Change values
or incorrect connections as needed while retaining the requested topology.
Planner values are initial suggestions and may be revised when simulation
shows that they do not satisfy the original requirement."""
        user_prompt = f"Requirement:\n{elaborated_req}\nComponent identifiers: {uid_hint}"
        if iteration > 1:
            user_prompt += f"\nPrevious deck:\n{previous_spice}\nEvaluation feedback:\n{feedback}"
        return system_prompt, user_prompt

    def clean_spice_code(self, spice_code: str) -> str:
        lines = spice_code.split('\n')
        cleaned_lines = []
        removed_count = 0

        for line in lines:
            line_stripped = line.strip()
            should_remove = False
            skip_message = None
            replacement_line = None

            if re.match(r'^\.control\s*$', line_stripped, re.IGNORECASE):
                should_remove = True
                skip_message = f"[控制块] {line_stripped}"
            elif re.match(r'^\.endc\s*$', line_stripped, re.IGNORECASE):
                should_remove = True
                skip_message = f"[控制块] {line_stripped}"
            elif re.match(r'^\.model\s+', line_stripped, re.IGNORECASE):
                should_remove = True
                skip_message = f"[模型定义] {line_stripped}"
            elif re.match(r'^\.subckt\s+', line_stripped, re.IGNORECASE):
                should_remove = True
                skip_message = f"[子电路] {line_stripped}"
            # 🔧 修复：将保险丝转换为小电阻 (SPICE 不支持 FUSE 元件类型)
            # 匹配: FUSE, F1, F2, F_FUSE, F_PROTECT 等（F开头，后跟数字或下划线或字母的保险丝命名）
            elif re.match(r'^F(USE|[0-9]+|_[A-Za-z0-9]+)\s+', line_stripped, re.IGNORECASE):
                parts = line_stripped.split()
                if len(parts) >= 3:
                    # Fuse node1 node2 [value] -> R_Fuse node1 node2 0.01
                    orig_name = parts[0]
                    node1, node2 = parts[1], parts[2]
                    replacement_line = f"R_{orig_name} {node1} {node2} 0.01"
                    print(f"   [SPICE修复] {orig_name} -> R_{orig_name} (0.01Ω 等效电阻，SPICE不支持FUSE)")
                should_remove = True

            if should_remove:
                removed_count += 1
                if skip_message:
                    print(f"   [自动清洗] {skip_message}")
            else:
                cleaned_lines.append(line)

            # 添加替换行（在移除原行后）
            if replacement_line:
                cleaned_lines.append(replacement_line)

        if removed_count > 0:
            print(f"   警告：LLM 生成了 {removed_count} 个错误行，已自动移除")

        return '\n'.join(cleaned_lines)

    def get_simulation_config(self) -> Dict[str, Any]:
        return {
            'analysis_type': 'tran',
            'tran_time': '100m',
            'time_step': '100u',
            'output_node': 'OUT',
            'description': '并联稳压电路瞬态分析'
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

        steady_y = []
        for i, t in enumerate(x_data):
            if t > 0.02:
                steady_y.append(y_data[i])

        if not steady_y:
            results['status'] = 'sim_error'
            print(f"   ⚠️ 稳态数据为空！")
            return results

        v_max = max(steady_y)
        v_min = min(steady_y)
        v_ripple = v_max - v_min
        v_avg = sum(steady_y) / len(steady_y)

        results['v_out_avg_v'] = v_avg
        results['v_max_v'] = v_max
        results['v_min_v'] = v_min
        results['v_ripple_v'] = v_ripple

        if v_avg > 0:
            ripple_percent = (v_ripple / v_avg) * 100
            results['ripple_percent'] = ripple_percent
        else:
            results['ripple_percent'] = 100.0

        results['status'] = 'ok'
        print(f"   [电压分析] 平均输出: {v_avg:.2f}V, 纹波: {v_ripple:.3f}V ({results['ripple_percent']:.1f}%)")

        # 输出电压偏离度百分比
        if self._zener_voltage and v_avg > 0:
            results['voltage_error_percent'] = abs(v_avg - self._zener_voltage) / self._zener_voltage * 100

        return results

    def get_judgment_prompts(
        self,
        requirement: str,
        metrics_str: str
    ) -> Tuple[str, str]:

        # 使用实例中保存的稳压值
        zv = self._zener_voltage
        # 计算容差范围 (±10%)
        min_v = zv * 0.9
        max_v = zv * 1.1

        system_prompt = f"""你是一个SPICE仿真裁判官。

【判决准则】
1. 输出电压应在稳压值附近（当前稳压管 {self._zener_model} 标称值 = {zv}V，允许误差 ±10%）
   - 合格范围：{min_v:.2f}V ~ {max_v:.2f}V
   - 判定规则：只要 v_out_avg 在 {min_v:.2f}~{max_v:.2f}V 范围内就通过，无论高于还是低于目标值！
2. 输出电压接近0V或0.7V = 稳压二极管极性错误或电路拓扑错误
3. 纹波应小于输出电压的5%

【常见问题诊断】
- 输出电压偏低但稳压管两端电压正常 → 稳压管没直接接在OUT节点，被分压了
- 输出电压约0.7V → 稳压管正向偏置（极性接反）
- 输出电压为0V → 稳压管或电阻未正确连接

【输出格式】
{{
  "passed": true或false,
  "reason": "判决原因",
  "feedback": "具体修复建议（必须明确指出如何修改SPICE代码）"
}}"""

        user_prompt = f"【设计需求】:\n{requirement}\n\n【仿真数据】:\n{metrics_str}\n\n请判决："

        return system_prompt, user_prompt

    def hard_threshold_judge(
        self,
        requirement: str,
        metrics: Dict[str, Any]
    ) -> Tuple[bool, str]:
        """
        硬阈值判决（不使用 LLM）

        用于 G3 (No_Metric) 消融实验。
        稳压输出判断规则：目标值的 90% ~ 110% 为通过
        """
        zv = self._zener_voltage
        if not zv:
            return True, "无法确定稳压目标值，默认通过"

        # 从 metrics 中提取实际输出电压
        actual_voltage = metrics.get('v_out_avg_v')
        if actual_voltage is None:
            return False, "无法从仿真数据中提取输出电压"

        # 硬阈值判断：95% ~ 105% (G3: 比 LLM judge 更严格)
        min_v = zv * 0.95
        max_v = zv * 1.05

        if min_v <= actual_voltage <= max_v:
            return True, f"输出电压 {actual_voltage:.2f}V 在目标范围 {min_v:.2f}-{max_v:.2f}V 内"
        else:
            if actual_voltage < min_v:
                feedback = f"输出电压 {actual_voltage:.2f}V 太低（目标 {zv:.2f}V），可能是稳压管极性接反或未正确连接"
            else:
                feedback = f"输出电压 {actual_voltage:.2f}V 太高（目标 {zv:.2f}V），可能是负载太轻或稳压管型号不匹配"
            return False, feedback
