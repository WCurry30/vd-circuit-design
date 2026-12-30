"""Bounded eight-unit development pilot with checkpointed worker status."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


def save(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2) + '\n')
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--replay-from', type=Path)
    parser.add_argument('--models', nargs='+', choices=('v4', 'gpt4o', 'v32', 'qwen36'), default=['v4', 'gpt4o'])
    parser.add_argument('--tasks', nargs='+', default=['eda_005', 'eda_007', 'eda_016', 'eda_037'])
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'batch.json').exists():
        raise ValueError('batch already exists; inspect its recorded PIDs before resuming')
    jobs = [(model, task) for model in args.models for task in args.tasks]
    if len(jobs) != len(set(jobs)):
        raise ValueError('duplicate model/task units')
    if args.replay_from:
        previous = args.replay_from / 'units/v4/eda_005/1'
        destination = output / 'units/v4/eda_005/1'
        reused = {}
        for relative in ('planning_calls', 'full/calls', 'direct/calls'):
            source = previous / relative
            if source.is_dir():
                shutil.copytree(source, destination / relative)
                for path in source.rglob('*.json'):
                    reused[str(path.relative_to(previous))] = hashlib.sha256(path.read_bytes()).hexdigest()
        save(output / 'replay_sources.json', {
            'source': str(previous), 'files': reused,
            'rule': 'Only returned responses are seeded; ResponseLedger requires exact request equality. '
                    'Preparation, evaluation and trial records are recomputed. No old outcome is selected.'})
    manifest = {'supervisor_pid': os.getpid(), 'status': 'running', 'started_unix': time.time(),
                'jobs': [{'model': model, 'task': task} for model, task in jobs], 'workers': 2,
                'scope': 'development pilot; four methods, selected backbones and development tasks, one repeat'}
    save(output / 'batch.json', manifest)
    expected = {'v4': 'deepseek-v4-flash', 'gpt4o': 'gpt-4o-2024-08-06',
                'v32': 'Pro/deepseek-ai/DeepSeek-V3.2', 'qwen36': 'Qwen/Qwen3.6-35B-A3B'}
    external = Path(os.environ.get('EDA_EXTERNAL_ROOT', args.base.resolve()))

    def worker(job):
        model, task = job
        name = model + '_' + task
        command = [sys.executable, str(Path(__file__).with_name('unified_runner.py')),
                   '--source', str(args.base / 'src/eda_last'), '--project', str(args.base / '.runtime/project'),
                   '--env', os.environ.get('EDA_ENV_FILE', str(args.base.resolve() / '.env')), '--output', str(output),
                   '--analogcoder', str(external / 'baselines/analogcoder'),
                   '--spicepilot', str(external / '.runtime/SPICEPilot'),
                   '--model', model, '--expected-response', expected[model], '--task', task]
        with (output / (name + '.log')).open('w') as log:
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
            state = {'model': model, 'task': task, 'pid': process.pid, 'status': 'running'}
            state_path = output / (name + '.status.json')
            save(state_path, state)
            returncode = process.wait()
            state.update(status='completed' if returncode == 0 else 'interrupted', returncode=returncode)
            save(state_path, state)
            return state

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(worker, jobs))
    manifest.update(status='completed' if all(row['returncode'] == 0 for row in results) else 'needs_audit',
                    finished_unix=time.time(), results=results)
    save(output / 'batch.json', manifest)
    print(json.dumps({'status': manifest['status'], 'units': len(results)}), flush=True)


if __name__ == '__main__':
    main()
