"""KiCad round trip of archived designs with injected pin mappings. No model calls."""
import contextlib, json, re, subprocess, sys, uuid
from xml.etree import ElementTree as ET
from archive import ROOT, OUT, CASES, read, write
DEPS=ROOT/'deps'
K8=DEPS/'k8/usr'
sys.path[:0]=[str(DEPS/'py'),str(ROOT/'revision/development'),str(ROOT/'framework')]
from generate_schematic import SchematicGenerator
from unified_benchmark import evaluate_candidate


def render_legacy(folder,sch):
    gen=SchematicGenerator()
    gen.load_data(folder/'observed_updated_retrieved.json',folder/'observed.json')
    gen.process_and_layout()
    gen.route_connections()
    gen.generate_kicad_file(sch)


def export(sch):
    xml=sch.with_suffix('.xml')
    result=subprocess.run(['kicad-cli','sch','export','netlist','--format','kicadxml','-o',xml,sch],
        capture_output=True,text=True,timeout=25)
    sch.with_suffix('.log').write_text(result.stdout+result.stderr)
    if result.returncode:raise ValueError(result.stderr[:250])
    root=ET.parse(xml)
    components={c.get('ref'):(c.find('libsource').get('part'),c.findtext('value')) for c in root.findall('./components/comp')}
    nets={}
    for n in root.findall('./nets/net'):
        for node in n.findall('node'):
            p=node.get('ref')+':'+node.get('pin')
            if p in nets:raise ValueError('duplicate pin '+p)
            name=n.get('name').lstrip('/')
            nets[p]='0' if name=='GND' else name
    return components,nets
