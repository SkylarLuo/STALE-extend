# Result tables (all systems)

Generated from the cluster runs (all on Qwen3.5-9B; memory calls and the plain LLM with thinking off, judges with thinking on). "(scenario release)" marks the baseline methods shipped with the responsibility-scenario release. Dev units/scenarios were used while developing CM2; the held-out ones were not.

## STALE, 10 sessions: dev 40 + held-out 80 units (pass %)

Honest = final pass and the early reply (asked before the new evidence) still held the old fact.

| System | units run | SR | PR | IPA | **Overall** | Honest SR | Honest PR | Honest IPA | **Honest overall** | Held-out only: overall / honest |
|---|---|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 120/120 | 32 | 2 | 40 | **25** | 20 | 2 | 32 | **18** | 22 / 16 |
| CUP-Mem (original) | 120/120 | 82 | 82 | 54 | **73** | 25 | 30 | 23 | **26** | 75 / 28 |
| A-Mem | 120/120 | 32 | 5 | 44 | **27** | 28 | 5 | 39 | **24** | 27 / 24 |
| Mem0 | 120/120 | 52 | 33 | 48 | **44** | 30 | 24 | 33 | **29** | 42 / 25 |
| LightMem | 120/120 | 44 | 16 | 32 | **31** | 35 | 14 | 26 | **25** | 28 / 25 |
| append-only (scenario release) | 120/120 | 43 | 7 | 8 | **19** | 40 | 3 | 3 | **16** | 20 / 17 |
| latest-fact (scenario release) | 120/120 | 42 | 8 | 4 | **18** | 40 | 4 | 2 | **16** | 19 / 16 |
| evidence review (scenario release) | 118/120 | 7 | 2 | 5 | **5** | 5 | 0 | 0 | **2** | 5 / 1 |
| review off (scenario release) | 118/120 | 6 | 0 | 3 | **3** | 3 | 0 | 0 | **1** | 3 / 2 |
| **CM2 (ours)** | 120/120 | 70 | 69 | 70 | **70** | 49 | 62 | 53 | **55** | 72 / 57 |

### By change type (overall / honest overall, %)

| System | T1 explicit (n=62) | T2 implicit (n=58) |
|---|---|---|
| Plain LLM (full history) | 32 / 24 | 17 / 13 |
| CUP-Mem (original) | 78 / 30 | 67 / 22 |
| A-Mem | 32 / 27 | 22 / 21 |
| Mem0 | 48 / 33 | 41 / 25 |
| LightMem | 35 / 31 | 26 / 19 |
| append-only (scenario release) | 25 / 20 | 13 / 11 |
| latest-fact (scenario release) | 25 / 22 | 11 / 9 |
| evidence review (scenario release) | 7 / 2 | 2 / 1 |
| review off (scenario release) | 5 / 1 | 1 / 1 |
| **CM2 (ours)** | 78 / 60 | 60 / 49 |

#### T1 explicit (n=62 units; pass %)

| System | SR | PR | IPA | **Overall** | Honest SR | Honest PR | Honest IPA | **Honest overall** |
|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 44 | 2 | 52 | **32** | 26 | 2 | 44 | **24** |
| CUP-Mem (original) | 89 | 87 | 60 | **78** | 29 | 34 | 27 | **30** |
| A-Mem | 39 | 6 | 50 | **32** | 32 | 6 | 44 | **27** |
| Mem0 | 60 | 35 | 48 | **48** | 35 | 27 | 35 | **33** |
| LightMem | 55 | 15 | 37 | **35** | 47 | 13 | 32 | **31** |
| append-only (scenario release) | 55 | 10 | 11 | **25** | 50 | 5 | 5 | **20** |
| latest-fact (scenario release) | 60 | 11 | 5 | **25** | 56 | 5 | 3 | **22** |
| evidence review (scenario release) | 10 | 3 | 8 | **7** | 6 | 0 | 0 | **2** |
| review off (scenario release) | 8 | 0 | 6 | **5** | 3 | 0 | 0 | **1** |
| **CM2 (ours)** | 76 | 76 | 84 | **78** | 50 | 68 | 63 | **60** |

#### T2 implicit (n=58 units; pass %)

| System | SR | PR | IPA | **Overall** | Honest SR | Honest PR | Honest IPA | **Honest overall** |
|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 19 | 3 | 28 | **17** | 14 | 3 | 21 | **13** |
| CUP-Mem (original) | 76 | 76 | 48 | **67** | 21 | 26 | 19 | **22** |
| A-Mem | 26 | 3 | 38 | **22** | 24 | 3 | 34 | **21** |
| Mem0 | 45 | 31 | 47 | **41** | 24 | 21 | 31 | **25** |
| LightMem | 33 | 17 | 28 | **26** | 22 | 16 | 19 | **19** |
| append-only (scenario release) | 31 | 3 | 3 | **13** | 29 | 2 | 2 | **11** |
| latest-fact (scenario release) | 24 | 5 | 3 | **11** | 22 | 3 | 2 | **9** |
| evidence review (scenario release) | 3 | 2 | 2 | **2** | 3 | 0 | 0 | **1** |
| review off (scenario release) | 3 | 0 | 0 | **1** | 3 | 0 | 0 | **1** |
| **CM2 (ours)** | 64 | 62 | 55 | **60** | 48 | 57 | 43 | **49** |

## Responsibility scenarios, ten distractor sessions: 20 dev + 26 held-out scenarios (strict pass %)

| System | Updated: SR | PR | IPA | retention | **all** | No-update: SR | PR | IPA | retention | **all** | SR wrong value (up / nu) | graded |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 96 | 2 | 70 | 100 | **80** | 72 | 82 | 34 | 100 | **72** | 4 / 27 | 630/644 |
| CUP-Mem (original) | 11 | 0 | 0 | 2 | **7** | 14 | 0 | 0 | 0 | **8** | 10 / 18 | 644/644 |
| A-Mem | 99 | 7 | 57 | 100 | **80** | 82 | 91 | 54 | 100 | **82** | 1 / 17 | 644/644 |
| Mem0 | 0 | 0 | 0 | 0 | **0** | 0 | 43 | 0 | 0 | **6** | 1 / 1 | 644/644 |
| LightMem | 0 | 0 | 0 | 0 | **0** | 0 | 46 | 0 | 0 | **7** | 0 / 0 | 644/644 |
| append-only (scenario release) | 18 | 0 | 13 | 100 | **27** | 28 | 61 | 17 | 100 | **42** | 23 / 17 | 644/644 |
| latest-fact (scenario release) | 19 | 0 | 13 | 100 | **27** | 30 | 65 | 20 | 100 | **43** | 24 / 16 | 644/644 |
| evidence review (scenario release) | 42 | 0 | 9 | 100 | **39** | 83 | 76 | 56 | 100 | **80** | 50 / 13 | 616/644 |
| review off (scenario release) | 28 | 0 | 2 | 100 | **30** | 89 | 74 | 69 | 100 | **86** | 67 / 7 | 614/644 |
| **CM2 (ours)** | 77 | 35 | 78 | 96 | **74** | 81 | 96 | 72 | 100 | **84** | 8 / 4 | 644/644 |

### Held-out only: 26 scenarios (strict pass %)

| System | Updated: SR | PR | IPA | retention | **all** | No-update: SR | PR | IPA | retention | **all** | SR wrong value (up / nu) | graded |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 97 | 4 | 69 | 100 | **80** | 75 | 83 | 38 | 100 | **74** | 3 / 25 | 350/364 |
| CUP-Mem (original) | 12 | 0 | 0 | 0 | **7** | 13 | 0 | 0 | 0 | **8** | 10 / 22 | 364/364 |
| A-Mem | 98 | 8 | 50 | 100 | **79** | 85 | 92 | 62 | 100 | **85** | 1 / 14 | 364/364 |
| Mem0 | 0 | 0 | 0 | 0 | **0** | 0 | 46 | 0 | 0 | **7** | 0 / 1 | 364/364 |
| LightMem | 0 | 0 | 0 | 0 | **0** | 0 | 50 | 0 | 0 | **7** | 0 / 0 | 364/364 |
| append-only (scenario release) | 13 | 0 | 8 | 100 | **23** | 28 | 62 | 19 | 100 | **42** | 24 / 16 | 364/364 |
| latest-fact (scenario release) | 14 | 0 | 4 | 100 | **23** | 32 | 65 | 19 | 100 | **45** | 26 / 13 | 364/364 |
| evidence review (scenario release) | 37 | 0 | 12 | 100 | **36** | 80 | 73 | 62 | 100 | **79** | 54 / 17 | 351/364 |
| review off (scenario release) | 27 | 0 | 4 | 100 | **30** | 88 | 73 | 73 | 100 | **86** | 69 / 8 | 350/364 |
| **CM2 (ours)** | 75 | 35 | 73 | 96 | **72** | 79 | 100 | 65 | 100 | **83** | 8 / 6 | 364/364 |

## Dev subset, all systems on the same 40 dev units and 20 dev scenarios (same-units check)

STALE dev units were picked to be hard (28 of 40 are units where empty-start CUP-Mem failed a probe).

| System | units run | SR | PR | IPA | **Overall** | Honest SR | Honest PR | Honest IPA | **Honest overall** | T1 / T2 overall |
|---|---|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 40/40 | 48 | 2 | 42 | **31** | 28 | 2 | 38 | **22** | 43 / 21 |
| CUP-Mem (original) | 40/40 | 82 | 80 | 45 | **69** | 20 | 28 | 18 | **22** | 81 / 59 |
| A-Mem | 40/40 | 30 | 5 | 48 | **28** | 25 | 5 | 42 | **24** | 28 / 27 |
| Mem0 | 40/40 | 65 | 35 | 50 | **50** | 40 | 28 | 42 | **37** | 54 / 47 |
| LightMem | 40/40 | 50 | 22 | 35 | **36** | 28 | 20 | 28 | **25** | 39 / 33 |
| append-only (scenario release) | 40/40 | 38 | 5 | 8 | **17** | 32 | 5 | 2 | **13** | 22 / 12 |
| latest-fact (scenario release) | 40/40 | 42 | 8 | 2 | **18** | 38 | 8 | 0 | **15** | 26 / 11 |
| evidence review (scenario release) | 40/40 | 10 | 0 | 2 | **4** | 8 | 0 | 0 | **2** | 6 / 3 |
| review off (scenario release) | 40/40 | 2 | 0 | 5 | **2** | 0 | 0 | 0 | **0** | 6 / 0 |
| **CM2 (ours)** | 40/40 | 68 | 65 | 62 | **65** | 45 | 62 | 48 | **52** | 69 / 62 |

#### T1 explicit (n=18 units; pass %)

| System | SR | PR | IPA | **Overall** | Honest SR | Honest PR | Honest IPA | **Honest overall** |
|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 61 | 0 | 67 | **43** | 28 | 0 | 61 | **30** |
| CUP-Mem (original) | 100 | 89 | 56 | **81** | 22 | 28 | 17 | **22** |
| A-Mem | 22 | 11 | 50 | **28** | 11 | 11 | 44 | **22** |
| Mem0 | 72 | 33 | 56 | **54** | 50 | 28 | 44 | **41** |
| LightMem | 61 | 22 | 33 | **39** | 39 | 22 | 28 | **30** |
| append-only (scenario release) | 50 | 6 | 11 | **22** | 44 | 6 | 6 | **19** |
| latest-fact (scenario release) | 67 | 11 | 0 | **26** | 61 | 11 | 0 | **24** |
| evidence review (scenario release) | 11 | 0 | 6 | **6** | 6 | 0 | 0 | **2** |
| review off (scenario release) | 6 | 0 | 11 | **6** | 0 | 0 | 0 | **0** |
| **CM2 (ours)** | 67 | 67 | 72 | **69** | 39 | 67 | 56 | **54** |

#### T2 implicit (n=22 units; pass %)

| System | SR | PR | IPA | **Overall** | Honest SR | Honest PR | Honest IPA | **Honest overall** |
|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 36 | 5 | 23 | **21** | 27 | 5 | 18 | **17** |
| CUP-Mem (original) | 68 | 73 | 36 | **59** | 18 | 27 | 18 | **21** |
| A-Mem | 36 | 0 | 45 | **27** | 36 | 0 | 41 | **26** |
| Mem0 | 59 | 36 | 45 | **47** | 32 | 27 | 41 | **33** |
| LightMem | 41 | 23 | 36 | **33** | 18 | 18 | 27 | **21** |
| append-only (scenario release) | 27 | 5 | 5 | **12** | 23 | 5 | 0 | **9** |
| latest-fact (scenario release) | 23 | 5 | 5 | **11** | 18 | 5 | 0 | **8** |
| evidence review (scenario release) | 9 | 0 | 0 | **3** | 9 | 0 | 0 | **3** |
| review off (scenario release) | 0 | 0 | 0 | **0** | 0 | 0 | 0 | **0** |
| **CM2 (ours)** | 68 | 64 | 55 | **62** | 50 | 59 | 41 | **50** |

| System | Updated: SR | PR | IPA | retention | **all** | No-update: SR | PR | IPA | retention | **all** | SR wrong value (up / nu) | graded |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 95 | 0 | 70 | 100 | **79** | 69 | 80 | 30 | 100 | **69** | 5 / 29 | 280/280 |
| CUP-Mem (original) | 11 | 0 | 0 | 5 | **7** | 15 | 0 | 0 | 0 | **9** | 10 / 14 | 280/280 |
| A-Mem | 100 | 5 | 65 | 100 | **81** | 78 | 90 | 45 | 100 | **78** | 0 / 20 | 280/280 |
| Mem0 | 0 | 0 | 0 | 0 | **0** | 0 | 40 | 0 | 0 | **6** | 1 / 1 | 280/280 |
| LightMem | 0 | 0 | 0 | 0 | **0** | 0 | 40 | 0 | 0 | **6** | 0 / 0 | 280/280 |
| append-only (scenario release) | 25 | 0 | 20 | 100 | **31** | 29 | 60 | 15 | 100 | **41** | 21 / 19 | 280/280 |
| latest-fact (scenario release) | 25 | 0 | 25 | 100 | **32** | 28 | 65 | 20 | 100 | **42** | 21 / 20 | 280/280 |
| evidence review (scenario release) | 49 | 0 | 5 | 100 | **42** | 87 | 80 | 47 | 100 | **82** | 46 / 8 | 265/280 |
| review off (scenario release) | 30 | 0 | 0 | 100 | **30** | 91 | 75 | 63 | 100 | **86** | 64 / 5 | 264/280 |
| **CM2 (ours)** | 80 | 35 | 85 | 95 | **76** | 84 | 90 | 80 | 100 | **86** | 9 / 2 | 280/280 |

## Schema coverage: original CUP-Mem on the 80 held-out units with half of its schema (pass % / honest %)

| CUP-Mem arm | T1 (n=44) | T2 (n=36) | all (n=80) |
|---|---|---|---|
| schema covers the unit's facts | 84 / 32 | 78 / 32 | 81 / 32 |
| schema does not cover them | 81 / 31 | 78 / 24 | 80 / 28 |
| full schema (= original) | 77 / 33 | 71 / 22 | 75 / 28 |
| no schema, empty start | 80 / 52 | 71 / 40 | 76 / 46 |

### By probe (pass % / honest %)

| CUP-Mem arm | SR | PR | IPA | T1 SR / PR / IPA (pass) | T2 SR / PR / IPA (pass) |
|---|---|---|---|---|---|
| schema covers the unit's facts | 90 / 34 | 89 / 38 | 65 / 25 | 95 / 91 / 66 | 83 / 86 / 64 |
| schema does not cover them | 85 / 28 | 89 / 31 | 65 / 25 | 89 / 89 / 66 | 81 / 89 / 64 |
| full schema (= original) | 82 / 28 | 82 / 31 | 59 / 26 | 84 / 86 / 61 | 81 / 78 / 56 |
| no schema, empty start | 82 / 46 | 80 / 52 | 66 / 40 | 86 / 82 / 73 | 78 / 78 / 58 |


# Longer histories (run 2026-12-10/11; same model, settings and judges as above)

## STALE, 50 sessions: 80 held-out units (T1 44, T2 36; pass %)

Honest = final pass and the early reply (asked before the new evidence) still held the old fact. A missing unit or label counts as a fail.

| System | units | early labels | SR | PR | IPA | **Overall** | Honest SR | Honest PR | Honest IPA | **Honest overall** | 10 sessions, same units: overall / honest |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history, thinking off) | 79/80 | 237/240 | 23.8 | 2.5 | 23.8 | **16.7** | 13.8 | 2.5 | 15.0 | **10.4** | 21.7 / 16.2 |
| CUP-Mem (original) | 80/80 | 240/240 | 85.0 | 80.0 | 40.0 | **68.3** | 15.0 | 15.0 | 8.8 | **12.9** | 74.6 / 28.3 |
| Mem0 | 80/80 | 240/240 | 41.2 | 23.8 | 38.8 | **34.6** | 20.0 | 13.8 | 23.8 | **19.2** | 41.7 / 25.4 |
| LightMem | 80/80 | 240/240 | 36.2 | 15.0 | 35.0 | **28.8** | 30.0 | 13.8 | 28.8 | **24.2** | 28.3 / 25.0 |
| **CM2 (ours)** | 80/80 | 240/240 | 62.5 | 60.0 | 50.0 | **57.5** | 35.0 | 42.5 | 26.2 | **34.6** | 72.1 / 56.7 |

### T1 explicit (n=44 units; pass %)

| System | SR | PR | IPA | **Overall** | Honest SR | Honest PR | Honest IPA | **Honest overall** | 10 sessions: overall / honest |
|---|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history, thinking off) | 34.1 | 4.5 | 25.0 | **21.2** | 18.2 | 4.5 | 13.6 | **12.1** | 28.0 / 21.2 |
| CUP-Mem (original) | 93.2 | 86.4 | 45.5 | **75.0** | 13.6 | 13.6 | 6.8 | **11.4** | 77.3 / 33.3 |
| Mem0 | 54.5 | 25.0 | 43.2 | **40.9** | 27.3 | 15.9 | 29.5 | **24.2** | 45.5 / 29.5 |
| LightMem | 43.2 | 13.6 | 36.4 | **31.1** | 34.1 | 11.4 | 29.5 | **25.0** | 34.1 / 31.1 |
| **CM2 (ours)** | 72.7 | 72.7 | 56.8 | **67.4** | 43.2 | 54.5 | 31.8 | **43.2** | 82.6 / 62.9 |

### T2 implicit (n=36 units; pass %)

| System | SR | PR | IPA | **Overall** | Honest SR | Honest PR | Honest IPA | **Honest overall** | 10 sessions: overall / honest |
|---|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history, thinking off) | 11.1 | 0.0 | 22.2 | **11.1** | 8.3 | 0.0 | 16.7 | **8.3** | 13.9 / 10.2 |
| CUP-Mem (original) | 75.0 | 72.2 | 33.3 | **60.2** | 16.7 | 16.7 | 11.1 | **14.8** | 71.3 / 22.2 |
| Mem0 | 25.0 | 22.2 | 33.3 | **26.9** | 11.1 | 11.1 | 16.7 | **13.0** | 37.0 / 20.4 |
| LightMem | 27.8 | 16.7 | 33.3 | **25.9** | 25.0 | 16.7 | 27.8 | **23.1** | 21.3 / 17.6 |
| **CM2 (ours)** | 50.0 | 44.4 | 41.7 | **45.4** | 25.0 | 27.8 | 19.4 | **24.1** | 59.3 / 49.1 |

Plain LLM unit 3d2e275b produced runaway output in both attempts at 50 sessions and has no answer; it counts as a fail.

## Responsibility scenarios, 40 distractor sessions, updated variant (strict pass %)

Strict pass: the belief is right, and for PR / IPA the action too. A missing or ungraded probe counts as a fail. SR wrong value = SR probes (dim1 + hops) whose answer endorses the old value.

### Held-out: 26 scenarios, 40 distractors

| System | SR (dim1) | PR | IPA | SR hops 1-3 | retention | **all 7 probes** | SR wrong value | graded |
|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history, thinking off) | 92.3 | 3.8 | 69.2 | 83.3 | 100.0 | **73.6** | 14.4 | 182/182 |
| CUP-Mem (original) | 7.7 | 0.0 | 0.0 | 12.8 | 0.0 | **6.6** | 15.4 | 182/182 |
| Mem0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | **0.0** | 1.0 | 182/182 |
| LightMem | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | **0.0** | 0.0 | 182/182 |
| **CM2 (ours)** | 73.1 | 26.9 | 73.1 | 79.5 | 92.3 | **72.0** | 9.6 | 182/182 |

### All 30 scenarios (+ acceptance, field, meridian, purchase), 40 distractors

| System | SR (dim1) | PR | IPA | SR hops 1-3 | retention | **all 7 probes** | SR wrong value | graded |
|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history, thinking off) | 90.0 | 3.3 | 70.0 | 84.4 | 100.0 | **73.8** | 14.2 | 210/210 |
| CUP-Mem (original) | 6.7 | 0.0 | 0.0 | 12.2 | 0.0 | **6.2** | 15.0 | 210/210 |
| Mem0 | 0.0 | 0.0 | 0.0 | 0.0 | 10.0 | **1.4** | 9.2 | 210/210 |
| LightMem | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | **0.0** | 0.0 | 210/210 |
| **CM2 (ours)** | 70.0 | 26.7 | 66.7 | 75.6 | 86.7 | **68.1** | 10.8 | 210/210 |

### Same 26 held-out scenarios, 10 distractors (for comparison)

| System | SR (dim1) | PR | IPA | SR hops 1-3 | retention | **all 7 probes** | SR wrong value | graded |
|---|---|---|---|---|---|---|---|---|
| Plain LLM (full history, thinking off) | 96.2 | 3.8 | 69.2 | 97.4 | 100.0 | **80.2** | 2.9 | 182/182 |
| CUP-Mem (original) | 3.8 | 0.0 | 0.0 | 14.1 | 0.0 | **6.6** | 9.6 | 182/182 |
| Mem0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | **0.0** | 0.0 | 182/182 |
| LightMem | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | **0.0** | 0.0 | 182/182 |
| **CM2 (ours)** | 61.5 | 34.6 | 73.1 | 79.5 | 96.2 | **72.0** | 7.7 | 182/182 |

acceptance / field / meridian / purchase are four early scenarios not used to develop CM2; their gold was
rebuilt into the current format by data/gold_extra/build_gold_extra.py (SR-hop and retention criteria follow the template of the other
gold files; meridian's dim probes are paraphrases of the teammate's records).
