"""Offline fixed-pool ranker comparison on a private copy of the submission catalog."""
from archive import ROOT, FINAL, OUT, MODELS, read, write
from pathlib import Path
from collections import Counter
from statistics import mean
import os, sys, re, json, contextlib, argparse

os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',ANONYMIZED_TELEMETRY='False',CUDA_VISIBLE_DEVICES='',OMP_NUM_THREADS='3',MKL_NUM_THREADS='3',TOKENIZERS_PARALLELISM='false')
from components import score_candidate, ZeroSemantic
from component50 import covered
sys.path.insert(0,str(ROOT/'framework'))
from retriever_final_merged import IntelligentRetriever
from sentence_transformers import SentenceTransformer, util
