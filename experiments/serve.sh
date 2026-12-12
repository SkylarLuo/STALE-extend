#!/bin/bash
# vLLM server for CM2, the scenario grader and the STALE judge (one server does all three; the grader and the judge
# send their own thinking-mode sampling per request). Settings of the reported runs:
#   Qwen3.5-9B, thinking off by default, default sampling T=0.7 top_p=0.8 top_k=20 (Qwen's non-thinking recommendation),
#   131K context, no max_tokens anywhere (outputs are never truncated).
# Reported runs: vllm 0.30.0, 2x RTX A5000 (TP=2). Usage: PORT=8000 TP=2 bash experiments/serve.sh
# The plain LLM at 50 STALE sessions and on 40-distractor histories needs the longer context: MAXLEN=262144.
exec vllm serve Qwen/Qwen3.5-9B --served-model-name Qwen3.5-9B --port ${PORT:-8000} \
  --max-model-len ${MAXLEN:-131072} --reasoning-parser qwen3 --language-model-only \
  --gpu-memory-utilization 0.9 --tensor-parallel-size ${TP:-1} \
  --default-chat-template-kwargs '{"enable_thinking": false}' \
  --override-generation-config '{"temperature": 0.7, "top_p": 0.8, "top_k": 20}'
