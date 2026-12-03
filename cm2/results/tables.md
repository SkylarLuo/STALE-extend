## Scenarios: 26 held-out scenarios, ten distractor sessions (d10)

### Updated
| System | SR | PR | IPA | retention | all | SR wrong | graded |
|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 97 | 4 | 69 | 100 | 80 | 3 | 182/182 |
| CUP-Mem, original | 12 | 0 | 0 | 0 | 7 | 10 | 182/182 |
| CUP-Mem, ours (report config) | 28 | 0 | 4 | 15 | 19 | 30 | 182/182 |
| CUP-Mem, after the night loop | 56 | 27 | 12 | 100 | 52 | 31 | 182/182 |
| **CM2 (new design, v8)** | 75 | 35 | 73 | 96 | 72 | 8 | 182/182 |
| Teammate: append-only | 13 | 0 | 8 | 100 | 23 | 24 | 182/182 |
| Teammate: latest-fact | 14 | 0 | 4 | 100 | 23 | 26 | 182/182 |
| Teammate: evidence review | 34 | 0 | 12 | 88 | 34 | 49 | 169/182 |
| Teammate: review off | 25 | 0 | 4 | 88 | 27 | 63 | 168/182 |

### No-update
| System | SR | PR | IPA | retention | all | SR wrong | graded |
|---|---|---|---|---|---|---|---|
| Plain LLM (full history) | 69 | 77 | 35 | 92 | 69 | 23 | 168/182 |
| CUP-Mem, original | 13 | 0 | 0 | 0 | 8 | 22 | 182/182 |
| CUP-Mem, ours (report config) | 49 | 27 | 0 | 12 | 34 | 26 | 182/182 |
| CUP-Mem, after the night loop | 71 | 65 | 46 | 92 | 70 | 7 | 175/182 |
| **CM2 (new design, v8)** | 79 | 100 | 65 | 100 | 83 | 6 | 182/182 |
| Teammate: append-only | 28 | 62 | 19 | 100 | 42 | 16 | 182/182 |
| Teammate: latest-fact | 32 | 65 | 19 | 100 | 45 | 13 | 182/182 |
| Teammate: evidence review | 80 | 73 | 62 | 100 | 79 | 17 | 182/182 |
| Teammate: review off | 88 | 73 | 73 | 100 | 86 | 8 | 182/182 |

## STALE: 80 held-out units, 10 sessions (pass counts; two runs shown as a / b)
| System | SR | PR | IPA | T1 SR/PR/IPA (of 44) | T2 SR/PR/IPA (of 36) |
|---|---|---|---|---|---|
| Plain LLM (run a / run b) | 23 / 19 | 2 / 3 | 28 / 32 | 18/1/19 / 12/2/23 | 5/1/9 / 7/1/9 |
| CUP-Mem, original | 66 | 66 | 47 | 37/38/27 | 29/28/20 |
| CUP-Mem, empty start (neutral prompts) | 65 / 69 | 64 / 66 | 53 / 55 | 37/36/33 / 38/36/31 | 28/28/20 / 31/30/24 |
| CUP-Mem, ours (loop fixes) | 67 / 69 | 70 / 70 | 62 / 61 | 37/38/32 / 40/40/39 | 30/32/30 / 29/30/22 |
| CUP-Mem, ours + evidence judge | 67 | 67 | 64 | 41/41/38 | 26/26/26 |
| CUP-Mem, after the night loop | 58 | 58 | 61 | 35/37/36 | 23/21/25 |
| **CM2 (new design, v8)** | 57 | 57 | 59 | 35/35/39 | 22/22/20 |
| Teammate: append-only | 37 | 6 | 6 | 25/5/5 | 12/1/1 |
| Teammate: latest-fact | 34 | 7 | 4 | 25/5/3 | 9/2/1 |
| Teammate: evidence review | 4 | 3 | 5 | 4/2/4 | 0/1/1 |
| Teammate: review off | 6 | 0 | 2 | 4/0/2 | 2/0/0 |
