"""Render verified ledger fields for internal revision notes; never edit the paper."""
import sys,sqlite3,csv,json,collections
from pathlib import Path
root=Path(sys.argv[1]).resolve();base=root/'combined'
c=sqlite3.connect((base/'replay.sqlite').as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
q=c.execute
assert q('select count(*) from trials').fetchone()[0]==2880 and q('select count(*) from planning').fetchone()[0]==1200
def read(key):
    with (base/(key+'.csv')).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
models={'v4':'V4 Flash','v32':'DeepSeek V3.2','qwen38':'Qwen3.8','qwen36':'Qwen3.6','gpt4o':'GPT‑4o','gpt55':'GPT‑5.5'}
methods={'full':'Full','pure':'Pure LLM','feedback':'反馈修复','reuse':'反馈加无源复用','direct':'Direct','spicepilot':'SPICEPilot','equal_call':'独立采样'}
tr={(r['model'],r['arm']):r for r in read('summary')};de={(r['model'],r['arm']):r for r in read('shipping')}
pairs={(r['model'],r['other']):r for r in read('paired') if r['metric']=='effective'}
lines=[]
def line(s=''):lines.append(s+'\n')
def table(header,rows):
    line();line('| '+' | '.join(header)+' |');line('|---'+'|---:'*(len(header)-1)+'|')
    for row in rows:
        assert len(row)==len(header);line('| '+' | '.join(map(str,row))+' |')
    line()
line('# TODAES 第十九轮实验核对表');line()
line('每个模型 20 道开发题，每题 3 遍，每遍 7 组。每组最多生成 3 次，成功即停。规划按各方法单列，未进入生成的失败也计入分母。以下主表取 effective，排除纯位号改名。更严格的网络同构过滤另列 filtered。')
line('## 电路有效通过数，每格分母 60')
table(['模型',*methods.values()],[[label,*[tr[m,a]['effective'] for a in methods]] for m,label in models.items()])
line('两种 AnalogCoder 适配均保留反馈修复，均未接入 Full 的规划、检索与计算器。复用仅兼容 3 个无源模块，15 个有源模块未迁移。选择器失败会在仿真前终止，见 [未生成原因](combined/no_generation_summary.csv)。')
line()
line('Qwen3.6 的 Full 和独立采样共用规划，38/60 个位置的两个候选都因元件参数不是对象而无法进入生成。两组在余下 22 个位置分别通过 13 与 8 个。Pure LLM 的 60 个位置通过 27 个。首要缺口是规划接口兼容性。')
line()
line('Qwen3.6 的复用适配版 0/60，59 份末稿将 `circuit` 额外放入参数列表，其中 4 份还调用未选函数。另 1 份是语法错误。V3.2 有 37 次在子电路选择时返回无效名字。均计入原分母。此结果受适配接口影响，不能作为复用机制无效的证据。[末稿接口核查](combined/reuse_interface_summary.csv)')
line('## 反馈修复与独立采样')
line('两组复用同一份准备和首稿提示，生成使用不同种子。表中净胜与区间均对应 Full 减独立采样。以原题为配对单元，合并同题三遍，区间为按题重采样的 95% 区间，单位为百分点。双侧置换检验未作多重比较校正。')
rows=[]
for m,label in models.items():
    r=pairs[m,'equal_call'];a=tr[m,'full'];b=tr[m,'equal_call'];rows.append([label,a['first'],a['effective'],b['effective'],r['net'],f"[{float(r['lo']):.1f}, {float(r['hi']):.1f}]",f"{float(r['task_swap_p']):.5f}",a['filtered']+' / '+b['filtered']])
table(['模型','Full 首稿原始通过','Full 有效','独立有效','净胜','95% 区间','双侧 p','同构过滤后'],rows)
line('## 交付与调用成本')
line('每格按 Full / Pure LLM 排列。核心重仿要求通过电气验收并完成 KiCad 导出重仿。严格重仿再排除通用符号，最后一列再要求全部声明查到库。规划占比按 token 数计算。')
rows=[]
for m,label in models.items():
    pair=lambda d,k:' / '.join(d[m,a][k] for a in ('full','pure'))
    f=tr[m,'full'];rows.append([label,pair(tr,'tokens'),f"{1-int(f['gen_tokens'])/int(f['tokens']):.1%}",pair(de,'core'),pair(de,'strict'),pair(de,'all_strict')])
table(['模型','总 token','Full 规划占比','核心重仿','严格重仿','全声明且严格重仿'],rows)
line('GPT‑5.5 的 Full 从 36 降到 11 的 25 个题次，缺连接器 16，缺供电符号 3，二者均缺 6。缺项在绑定记录中均没有 SPICE 位号，仍按声明缺失计。[逐项记录](combined/declaration_gaps.csv)')
line('## V4 Flash 电路消融')
abl={'full':'Full','no_preparation':'去准备','unbound':'综合去绑定','no_family_prompts':'去专用指南','no_cleanup':'去清洗','first':'第一候选','similarity':'关可行性换选'}
table(['方法','有效通过','同构过滤后','平均损失','估算元/成功'],[[label,x['effective'],x['filtered'],f"{float(x['mean_loss']):.2%}",f"{float(x['cny_per_effective']):.5f}"] for a,label in abl.items() for x in [tr['v4',a]]])
line('## 选型消融')
line('每格先列 30 道板级题的平均召回率，再列 20 道电气题的平均召回率。Full 的电气规划沿用主表第一遍。固定首项与关精确查库用原候选离线计算。')
plan={(x['model'],x['layer'],x['mode']):float(x['recall']) for x in read('planning_summary')}
table(['模型','Full','去细化','第一候选','关精确查库'],[[label,*[' / '.join(f'{plan[m,layer,a]:.1%}' for layer in ('board','electrical')) for a in ('full','no_elaboration','first','no_exact')]] for m,label in models.items()])
line('原始检索命中与离线复查单独保存。出现变化时保留首测，见 [复查差异](combined/lookup_drift.csv)。')
line('## 独立留出集与事后复验')
held={(x['pop'],x['arm']):x['effective'] for x in read('held_summary')}
labels={'same_first':'R13 同族首测','same_posthoc':'R13 事后复验','transfer_first':'R14 新拓扑首测'}
ha=['full','pure','feedback','reuse','equal_call']
table(['V4 Flash，每组 10 题',*[methods[a] for a in ha]],[[title,*[held[p,a] for a in ha]] for p,title in labels.items()])
line('两组首测合计 20 道题。R13 的事后复验沿用同一批题，不能另算 10 道新题。三行均独立于开发主表。')
line('## 版本与复核路径')
line('主表 2,520 题次中复用 940，新补 1,580。另复用 360 条 V4 消融。电路合计 2,880，其中 1,740 条对应原稿位置。六模型选型 1,200 项。旧编号按 [电路映射](matrix.csv) 与 [选型映射](selection_matrix.csv) 回查。')
line('GPT‑5.5 沿用 R18 的 40 题次，保留 509 条 Packy 04‑23 响应，续跑改用 AIGCBest 04‑24。60 个配对位置中，七组均同来源的有 48 个，其余 12 个单列。保留 48 个同来源位置时，Full 对 Pure LLM 净负 1，对独立采样净胜 5。来源与题目、遍次存在关联，不能据此比较服务商优劣。[分层结果](combined/gpt55_paired.csv)')
line('4o 只纳入 2024‑08‑06。4 条异版响应已排除并存档。验收器遇到控制指令与器件名称冲突时保留原文并记录无法改名，4o Direct 第二遍 eda_207 第二稿仍未通过。历次冻结档未覆盖。')
line('成本按 [去重用量](combined/unique_usage.csv) 和 [传输记录](combined/transport_summary.csv) 查验。共享准备按各方法独立计价时会重复出现，不能用各方法开销相加推算账单。硅基流动按已存时段价估算，GPT 未按题虚拟分摊美元账单。')
line('用 Python 3 在本目录运行 `python3 scripts/verify19.py . combined` 验证矩阵、账目、早停与检验，再运行 `python3 scripts/bundle19.py . combined` 核对本轮归档。`combined/replay.sqlite` 中通过 `trial_id` 查 `trace`，通过 `response_id` 查 `raw`，选型查 `aux_trace`。R17 和 R18 的原始附件仍在同级历史包中。')
with (root/'R19_实验核对.md').open('x',encoding='utf-8') as f:f.writelines(lines)
c.close()
