"""Compare primitive lines and parameterized implementations in the same isolated interpreter."""
from pilot_revised import CELLS,FINAL,R1,_extract_code,_run_pyspice_export
from revised_policy import save_rows

PAIRS=[('eda_005','resistor_pair',"circuit.R('IN', 'IN', 'INV', 1@u_kΩ)","circuit.R('F', 'OUT', 'INV', 10@u_kΩ)","'IN', 'F', 'IN', 'INV', 'OUT', 1@u_kΩ, 10@u_kΩ"),
       ('eda_009','rc_branch',"circuit.R('1', 'IN', 'OUT', R)","circuit.C('1', 'OUT', circuit.gnd, C@u_F)","'1','1','IN','OUT',circuit.gnd,R,C@u_F"),
       ('eda_007','parallel_rc',"circuit.R('E', 'EMIT', circuit.gnd, 470@u_Ω)","circuit.C('E', 'EMIT', circuit.gnd, 100@u_uF)","'E','E','EMIT',circuit.gnd,470@u_Ω,100@u_uF")]

if __name__=='__main__':
    root=R1/'cells';root.mkdir();records=[]
    for t,k,first,second,args in PAIRS:
        src=FINAL/'records/units/v4'/t/'1/analogcoder'/('attempt_2' if t=='eda_007' else 'attempt_1')/'response.txt'
        code=_extract_code(src.read_text(),'(?:python|pyspice)')
        assert code.count(first)==code.count(second)==1
        modified=CELLS[k]+code.replace(first,'').replace(second,f'{k}(circuit,{args})')
        a,e1=_run_pyspice_export(code,root/t/'flat',timeout_seconds=90)
        b,e2=_run_pyspice_export(modified,root/t/'expanded',timeout_seconds=90)
        assert not e1 and not e2 and a.read_text()==b.read_text(),(t,e1,e2)
        records.append(dict(task=t,cell=k,definition=CELLS[k].splitlines()[0],instance=args,identical=True,source=str(src.relative_to(FINAL))))
    print(len(records));save_rows('cells',records)
