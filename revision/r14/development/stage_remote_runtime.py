"""Create an isolated development runtime and install reviewed local overlays."""

import hashlib
import json
import shutil
import os
from pathlib import Path


def main():
    base = Path('<workspace>')
    original = base / 'EDA_Last_Alignment_20260908'
    destination = base / 'EDA_Last_Framework_Repair_20260909'
    overlays = Path(__file__).resolve().parent
    if destination.exists():
        raise SystemExit('destination already exists; inspect before updating')
    source = destination / 'src/eda_last'
    runtime = destination / '.runtime/project'
    shutil.copytree(original / 'src/eda_last', source,
                    ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(original / '.runtime/project', runtime, symlinks=True,
                    ignore=shutil.ignore_patterns('__pycache__'))
    files = {
        'netlist_engine.py': runtime / 'framework/core/netlist_engine.py',
        'spice_contract.py': runtime / 'framework/spice_contract.py',
        'runtime_experts/led_constant_current_expert.py': runtime / 'framework/experts/led_constant_current_expert.py',
        'shared_spice_evaluator.py': source / 'shared_spice_evaluator.py',
        'revision_preparation.py': source / 'revision_preparation.py',
        'alignment_runner.py': source / 'alignment_runner.py',
    }
    manifest = {'status': 'development only; no formal experiment launched',
                'parent': str(original), 'overlays': {}}
    for relative, target in files.items():
        shutil.copyfile(overlays / relative, target)
        manifest['overlays'][str(target.relative_to(destination))] = hashlib.sha256(target.read_bytes()).hexdigest()
    (destination / 'development_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps({'destination': str(destination), 'installed_files': len(files)}))


if __name__ == '__main__':
    main()
