"""Build a private, read-only revision ledger, separate from the manuscript."""
import csv,sys,collections
from pathlib import Path
root=Path(sys.argv[1])
text=[]

def line(s):text.append(s+'\n')
def read(rel):
    with (root/(rel+'.csv')).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def table(header,rows):
    def cells(a):return '| '+' | '.join(map(str,a))+' |'
    text.extend([cells(header),cells(['---']*len(header))])
    text.extend(cells(r) for r in rows)
    text.append('')

models={'v4':'V4 Flash','v32':'DeepSeek V3.2','qwen38':'Qwen3.8','qwen36':'Qwen3.6','gpt4o':'GPT‑4o','gpt55':'GPT‑5.5'}
methods={'full':'Full','pure':'Pure LLM','feedback':'反馈修复','reuse':'反馈加无源复用','direct':'Direct','spicepilot':'SPICEPilot','equal_call':'独立采样'}
tr={(x['model'],x['arm']):x for x in read('combined/summary')}
prev={(x['model'],x['arm']):x for x in read('../revised19/combined/summary')}
inc=read('combined/increment')
ship={(x['model'],x['arm']):x for x in read('combined/shipping')}
plan={(x['model'],x['layer'],x['mode']):float(x['recall']) for x in read('paper_data/table5')}
paired={(r['model'],r['other']):r for r in read('combined/paired') if r['metric']=='effective'}
line('# TODAES 六模型数据核对与返修台账')
line('R19 保留六模型首测。R20 固定回答诊断接口。R21 在开发集修正两类接口，重新计算受影响的结果。留出成绩沿用当时冻结的版本。以下只供改稿核对。')
line('## 原稿覆盖和版本')
line('原稿 1,740 个电路题次和 1,200 条选型均有一一对应记录。新版另有 1,140 个电路题次，含 Pure LLM 360、反馈加无源复用 360、另外五模型独立采样 300、V4 的两项新增消融 120。主对照共 2,520，另有 V4 消融 360。原题、遍次和对应方法已核对。候选数由 3 改为 2，16 道电气题选型使用主对照首遍种子，修复工具、预算和接口也有变化。跨版本差值不能全部归因于某一项改动。')
line('[电路逐条对照](paper_data/circuit_versions.csv) · [选型逐条对照](paper_data/selection_versions.csv) · [首测核对](../revised19/R19_实验核对.md) · [固定回答](../revised20/check/fixed/summary.csv) · [补丁范围](scope.json) · [改动轨迹](combined/delta.csv)')
line('## 六模型有效通过数')
line('每格分母 60。保留未进入生成的失败。raw 为原始联合验收，effective 排除纯位号改名，filtered 再排除网络同构的改名。反馈修复和反馈加无源复用均为 AnalogCoder 适配。')
table(['模型',*methods.values()],[[label,*[tr[m,a]['effective'] for a in methods]] for m,label in models.items()])
line('六模型各 60 个位置合计，Full 原始通过 236/360，排纯改名 235，追加网络同构过滤后 233。Pure LLM 为 211、211、206。Full 首稿 109，独立采样首稿 130，末稿有效通过分别为 235 和 150。主要差距出现在后续轮次。合计仅描述这六个模型，同题重复不能按 360 个独立需求推断。[合计](audit/all_models.csv)')
line('Full 在首稿后新增的 127 次原始通过，按互斥口径分为纯改名 1、额外同构接口 2、电气或模型 46、接线或混合 77、首稿缺可比较网表 1。Qwen3.6 第二遍 eda_024 最后一步仅将 C3 改为 C4，首末稿虽有接线变化，仍按末步改名排除。该模型原始 30、有效 29。两次额外同构排除来自 V3.2 与 Qwen3.8。[分模型分类](audit/full_recovery.csv) · [逐次分类](audit/recovery_attribution.csv) · [全部排除项网表](audit/exclusions.csv)')
line('### 首测和补丁版并列')
line('只有两个候选都无效时才尝试保留非空字符串参数的原文，不猜阻值。Full 和独立采样共享同一准备。仅当已选函数多出一个前置 circuit 参数时去除该参数，再走原检查和展开验证。没有改生成提示、模型、评分阈值或留出轨迹。')
delta=read('combined/delta')
table(['模型','方法','复核题次','R19 / 60','R21 / 60','转为通过','转为失败'],[[models[m],methods[a],len(g),prev[m,a]['effective'],tr[m,a]['effective'],sum(x['old_effective']<x['new_effective'] for x in g),sum(x['old_effective']>x['new_effective'] for x in g)] for m,a in sorted({(x['model'],x['arm']) for x in delta}) for g in [[x for x in delta if (x['model'],x['arm'])==(m,a)]]])
line('### 等预算、修复与开销')
line('生成上限各 3 次，分别成功即停。独立采样每轮使用原首稿提示。两组共享规划，首稿独立请求。更正 R19 说明中的种子描述，每模型有 8 个配对位置首稿种子相同，另 52 个位置独立组偏移 5。两组回答 ID 均不同。下表按原题聚类，净胜为 Full 减独立采样。双侧配对置换检验未作多重比较校正。')
table(['模型','首稿','有效通过','独立通过','净胜','95% 区间（百分点）','p','同构过滤后','生成次数','总 token'],[[label,tr[m,'full']['first'],tr[m,'full']['effective'],tr[m,'equal_call']['effective'],p['net'],f"[{float(p['lo']):.1f}, {float(p['hi']):.1f}]",f"{float(p['task_swap_p']):.5f}",*[' / '.join(tr[m,a][k] for a in ('full','equal_call')) for k in ('filtered','generation','tokens')]] for m,label in models.items() for p in [paired[m,'equal_call']]])
line('[逐题预算](paper_data/task_pairs.csv) · [种子和回答 ID](paper_data/seed_audit.csv) · [配对检验](combined/paired.csv) · [首稿及逐轮恢复](paper_data/recovery.csv) · [首个失败阶段](paper_data/first_failure.csv) · [首末稿变化类型](combined/repair.csv)')
line('### KiCad 交付')
line('每格为 Full / Pure LLM，均以 60 题次为分母。严格重仿要求核心重仿通过且排除通用符号。全声明再要求每项声明查到库。具体封装仍须核对。')
table(['模型','核心重仿','严格重仿','全声明且严格重仿','Full 规划 token 占比'],[[label,*[' / '.join(ship[m,a][k] for a in ('full','pure')) for k in ('core','strict','all_strict')],f"{1-int(tr[m,'full']['gen_tokens'])/int(tr[m,'full']['tokens']):.1%}"] for m,label in models.items()])
line('六模型合计核心重仿为 211 对 186，严格重仿为 168 对 153，全声明且严格重仿为 106 对 153。Full 在最后一项少 47 次。Qwen3.6 为 9 对 20。三个层次要分栏报告，核心交付结果不能代替全部声明的可追溯性。')
line('GPT‑5.5 的 Full 在严格重仿后还有 25 个题次因声明缺项被扣除。其中 16 个仅缺连接器，3 个仅缺供电，两者均缺 6 个。缺项无对应 SPICE 位号。保留原分母。[缺项明细](combined/declaration_gaps.csv) · [原理图分层](combined/delivery.csv) · [板级高通](paper_data/board.csv)')
line('### 选型和消融')
line('每格为 30 道板级 / 20 道电气题的平均召回。Full 的电气规划来自主表首遍。首项选择和关闭精确查库复用原候选。175 项用既有回答离线重算，首测与补丁版同时可查。')
table(['模型','Full','去细化','第一候选','关闭精确查库'],[[label,*[' / '.join(f'{plan[m,l,a]:.2%}' for l in ('board','electrical')) for a in ('full','no_elaboration','first','no_exact')]] for m,label in models.items()])
line('[Table 4 含通过率、区间与开销](paper_data/table4.csv) · [损失分布](paper_data/loss_ecdf.csv) · [六项电路消融](paper_data/ablations.csv) · [Table 5 含格式、命中和召回](paper_data/table5.csv) · [原图选型示例](paper_data/grounding_example.csv) · [同候选池、编码器、关键词专项](../revised17/aux/planning_summary.csv)')
line('通过率及损失按题重采样 10,000 次，同题三遍一并抽取。消融损失差按移除项减 Full。选型按板级和电气分层配对重采样。衍生表使用 NumPy 随机种子 20261223。配对通过率差另沿用原脚本的种子 24031。原始检索和复查分开，R19 有两处库 ID 变动，见[复查记录](../revised19/combined/lookup_drift.csv)。')
line('### AnalogCoder 实际复用范围')
ac=read('analog/analog_summary')
table(['模型','选择失败','选择非空','展开核对通过的题次','实际展开实例','通过末稿含复用','电路反馈次数（仅反馈 / 复用）'],[[models[r['model']],*[r[k] for k in ('selector_failed','selected','expanded_trials','expanded_instances','accepted_with_cell')], ' / '.join(x['circuit_feedback'] for x in ac if x['model']==r['model'])] for r in ac if r['arm']=='reuse'])
line('两档均保留 PySpice 执行及电路级失败反馈，不共享 Full 的规划、检索和参数计算器。复用版提供 3 个无源函数。上游 15 个有源模块均自带模型与电源，20 题均禁止自定义模型。未经修改直接接入会违反统一接口。该检查只能界定适用范围，无法估计迁移有源模块带来的效果。GPT‑4o 在 60 次选择中均返回空列表，V3.2 有 37 次因无效函数名未进入生成。这些失败保留在分母。')
line('[300 组接口核对](analog/upstream_scope.csv) · [720 题次展开和反馈](analog/analog_trials.csv) · [首测复用审计](analog_first/analog_summary.csv) · [选择和绑定失败](combined/no_generation_summary.csv) · [末稿接口](combined/reuse_interface_summary.csv)')
line('### 冻结留出与人工工作量')
line('同族首测 Full 7/10、Pure 5/10，修正 .PROBE 等问题后的同题复验为 9/10 和 6/10。新拓扑首测为 6/10 和 1/10，反馈修复 8/10。Full 核心重仿分别为 7/10 和 5/10。两批合计 20 道独立需求，事后复验不增加样本。首测分别约束当时的冻结版本，不能当作 R21 补丁后的全新盲测。')
line('新拓扑有 5 种，每种两题。生成侧新规则、模板、示例、映射、别名和计算器均为 0。验收新增 5 项结构判定、26 个测试条件、10 个正例与 20 个反例。未实测人工工时。[首测与复验](combined/held_summary.csv) · [逐题交付](paper_data/held_delivery.csv) · [工作量](combined/human_cost.csv)')
line('## 归档和费用')
line('169 个电路题次受影响，其他 2,711 个保持原结果。合并库有 9,736 条去重响应，其中 9,395 条沿用、341 条新增。原首测有 149 条旧响应在新轨迹中不再引用，保存在 R19。累计 368 次请求，24 次传输异常、3 次余额不足，均已关联后续响应。新增 1,458,824 token，估算 ¥5.65531。选型及 GPT 新调用均为 0。[响应来源](audit/response_sources.csv)')
line('R21 只新增硅基流动的生成请求。失败请求同样计入 404 次上限，含 3 次余额不足。费用按已返回用量和已存价格估计，未返回用量的请求无法精确计价。共享规划按单方法开销计列，合计账单时按响应去重。')
table(['模型','请求含重试','有效响应','失败请求','token','估算人民币'],[[models[x['model']],x['attempts'],x['responses'],x['retries'],x['tokens'],f"{float(x['estimated_cny']):.5f}"] for x in inc])
line('GPT‑4o 固定 2024‑08‑06，4 条异版已排除。GPT‑5.5 沿用 Packy 04‑23 和 AIGCBest 04‑24 两个返回版本。七组均同来源的 48 个位置中，Full 对 Pure 净负 1、对独立采样净胜 5。全部 60 个位置分别为持平、净胜 7。来源与题次有关，不能估计渠道差异。[同来源结果](combined/gpt55_paired.csv)')
line('[统一数据库](combined/replay.sqlite) · [补丁原始证据包](r21_combined.tar.gz) · [去重用量](combined/unique_usage.csv) · [首测传输记录](../revised19/combined/transport.csv) · [补丁异常与最终响应](analog/transport.csv) · [审稿逐条核查](审稿核查.md)')
line('数据库用 trial_id 关联 trials、attempts、delivery 和 trace，用 response_id 查 raw。选型按 model、task、mode 查 planning，原始调用查 aux_trace。补丁包为增量归档，原始附件还依赖 R13–R20 和 R14 冻结代码。不要只保留一个压缩包。')
line('在 revised21 下核验数据与压缩包。以下命令只读原始结果，衍生表需要同级 revised19 和 NumPy，输出目录须尚不存在。')
line('```sh\npython3 -B scripts/verify19.py . combined\npython3 -B scripts/bundle21.py . combined\npython3 -B scripts/report21.py . regenerated\npython3 -B scripts/final_audit.py . audit_recheck\n```')
(root/'R21_实验核对.md').write_text('\n'.join(text))
