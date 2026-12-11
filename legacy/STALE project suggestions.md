02**Memory · temporal reasoning**

**Research-oriented**

#### **Memory That Knows What Changed**

Keep an agent's decisions current when new events make old memories unreliable.  
**Open project brief**  
**Consider this example**  
A collaborator changes teams. The agent remembers the new team but still routes requests according to the collaborator's old responsibilities.  
**What you will investigate**  
An agent can remember a new fact and still act on an old assumption. A change in someone's role, for example, may affect several responsibilities that were never explicitly mentioned in the update. You will study how an agent can recognize these consequences, keep useful history, and ask for clarification when the effect of a change is uncertain.  
**The central question**  
Can an agent detect indirect changes, update dependent beliefs, and decide when it needs more evidence before acting?  
**An idea to test**  
Tracking when facts are valid and which decisions depend on them may reduce stale actions without discarding useful older knowledge.  
**Your first experiment**  
Reproduce a small STALE evaluation, including its CUPMem baseline where available. Add short sequences in which one change affects several later decisions. Store observations separately from inferred beliefs, with source and time information. Begin with one domain, such as changing project responsibilities.  
**What would count as convincing evidence?**  
Compare append-only retrieval, latest-fact replacement, CUPMem, and dependency-aware updates. Measure stale decisions, correct retained facts, update delay, and unnecessary requests for clarification. Hold out types of change and evaluate multi-step consequences rather than only whether the new fact can be retrieved.  
**Where to be careful**  
STALE already studies implicit conflicts and propagation-aware revision. The contribution must improve a specific unresolved case, such as uncertain changes or long dependency chains.  
**Choosing your scope**  
Focus on uncertain updates, selective refresh, or deciding when to ask. Project 22 addresses memory structure; this project asks whether behavior changes appropriately.  
**retrievaltemporal statecalibration**  
**Readings and resources**

1. [**STALE: Can LLM Agents Know When Their Memories Are No Longer Valid? — Chao et al. (arXiv 2026\) ↗**](https://arxiv.org/abs/2605.06527)  
   Start here: implicit memory conflicts and CUPMem. Reproduce these cases before proposing a new update rule.  
2. [**Evo-Memory: Benchmarking LLM Agent Test-time Learning with Self-Evolving Memory — Wei et al. (arXiv 2025\) ↗**](https://arxiv.org/abs/2511.20857)  
   Evaluation design: sequential task streams and evolving memory.  
3. [**LongMemEval: Benchmarking Chat Assistants on Long-Term Interactive Memory — Wu et al. (arXiv 2024\) ↗**](https://arxiv.org/abs/2410.10813)  
   Benchmark: temporal reasoning, knowledge updates, and abstention.

