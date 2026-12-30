#!/bin/bash
set -eu
umask 077
export PYTHONPATH=deps/py:revision/r16:revision/r19 HF_HUB_OFFLINE=1 CUDA_VISIBLE_DEVICES='' OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
exec "${R22_PYTHON:-python3}" -B -u revision/r22/study.py "$@"
