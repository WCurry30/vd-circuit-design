"""Run each prespecified unit once; preserve failures and never restart a batch."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time

from formal_protocol import MAIN_ARMS, ABLATION_ARMS, validate_allocation


def save(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2) + '\n')
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--env', type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    lock = (output / '.batch.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if (output / 'batch.json').exists():
        raise ValueError('batch already exists; audit its status rather than restarting')
    jobs = []
    for repeat in (1, 2, 3):
        tasks = list(manifest['tasks'])
        random.Random(manifest['order_seed'] + repeat).shuffle(tasks)
        for task in tasks:
            for model in manifest['models']:
                arms = MAIN_ARMS + (ABLATION_ARMS + ['equal_call']
                                    if model == manifest['ablation_backbone'] else [])
                if manifest['version'] == 'unified20-routing-fix-v1':
                    arms = ['full', 'no_preparation', 'no_grounding', 'no_family_prompts', 'no_cleanup', 'equal_call']
                validate_allocation(manifest, model, task, repeat, arms)
                jobs.append({'model': model, 'task': task, 'repeat': repeat, 'arms': arms})
    expected_units, expected_trials = ((60, 360) if manifest['version'] == 'unified20-routing-fix-v1' else (240, 1260))
    if len(jobs) != expected_units or sum(len(j['arms']) for j in jobs) != expected_trials:
        raise ValueError('formal matrix cardinality differs from preregistration')
    batch = {'status': 'running', 'supervisor_pid': os.getpid(), 'started_unix': time.time(),
             'jobs': jobs, 'workers': manifest['workers'], 'expected_trials': expected_trials}
    save(output / 'batch.json', batch)

    def worker(job):
        name = f"{job['model']}_{job['task']}_r{job['repeat']}"
        command = [sys.executable, str(args.base / 'development/unified_runner.py'),
                   '--source', str(args.base / 'src/eda_last'),
                   '--project', str(args.base / '.runtime/project'), '--env', str(args.env),
                   '--output', str(output), '--analogcoder', str(args.base / 'external/analogcoder'),
                   '--spicepilot', str(args.base / 'external/spicepilot'),
                   '--formal-manifest', str(args.manifest), '--model', job['model'],
                   '--expected-response', manifest['models'][job['model']]['expected_response_model'],
                   '--task', job['task'], '--repeat', str(job['repeat']), '--arms', *job['arms']]
        state = {**job, 'started_unix': time.time(), 'command': command}
        with (output / (name + '.log')).open('w') as log:
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
            state.update(pid=process.pid, status='running')
            save(output / (name + '.status.json'), state)
            try:
                code = process.wait(timeout=manifest['unit_timeout_seconds'])
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                state['timeout'] = True
                code = 124
            state.update(returncode=code, status='completed' if code == 0 else 'interrupted',
                         finished_unix=time.time())
            save(output / (name + '.status.json'), state)
            return state

    with ThreadPoolExecutor(max_workers=manifest['workers']) as executor:
        results = list(executor.map(worker, jobs))
    batch.update(results=results, finished_unix=time.time(),
                 status='completed' if all(r['returncode'] == 0 for r in results) else 'needs_audit')
    save(output / 'batch.json', batch)
    print(json.dumps({'status': batch['status'], 'units': len(results)}), flush=True)


if __name__ == '__main__':
    main()
