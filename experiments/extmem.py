# A-Mem, Mem0 and LightMem with their own library code, unchanged; this file only feeds the sessions in and asks the
# questions. Install: see README (Third-party systems). Used by run.py (one worker process per item).
#   ingest : session by session in order. A-Mem: one note per message ("User: ..." / "Assistant: ...", with the
#            session time). Mem0: m.add(session messages) per session (its own fact extraction and ADD / UPDATE /
#            DELETE). LightMem: the configuration of its LongMemEval script (LLMLingua-2 pre-compression, topic
#            segmentation, user messages indexed), one add_memory per user/assistant pair.
#   answer : the system's own search returns the top memories for the question (10; 20 for LightMem, as in its
#            script); they are given as the history to STALE's plain-LLM prompt, one call per question.
#   early  : (STALE) the same questions once more just before the session with the new evidence.
import os
from pathlib import Path

import common as C

TOPK = 10
EMBED = str(C.EMBED)
# LightMem's pre-compressor; a local copy of microsoft/llmlingua-2-bert-base-multilingual-cased-meetingbank
LLMLINGUA = os.environ.get("LLMLINGUA_MODEL", "microsoft/llmlingua-2-bert-base-multilingual-cased-meetingbank")
os.environ.update(ANONYMIZED_TELEMETRY="False", MEM0_TELEMETRY="False", TOKENIZERS_PARALLELISM="false")


class AMem:
    def __init__(self, d, model):
        from agentic_memory.memory_system import AgenticMemorySystem
        self.m = AgenticMemorySystem(model_name=EMBED, llm_backend="openai", llm_model=model)

    def add_session(self, sess, when, last=False):
        for t in sess:
            self.m.add_note(f"{'User' if t['role'] == 'user' else 'Assistant'}: {t['content']}", time=when)

    def recall(self, q):
        return self.m.find_related_memories(q, k=TOPK)[0]

    def dump(self):
        return [{"id": n.id, "content": n.content, "timestamp": n.timestamp, "context": n.context, "keywords": n.keywords,
                 "tags": n.tags, "links": n.links} for n in self.m.memories.values()]


class Mem0:
    def __init__(self, d, model):
        os.environ["MEM0_DIR"] = str(d / "mem0_home")  # per item: mem0 opens a local single-client store there
        from mem0 import Memory
        self.m = Memory.from_config({
            "llm": {"provider": "openai", "config": {"model": model, "openai_base_url": os.environ["OPENAI_BASE_URL"],
                                                     "api_key": "EMPTY", "max_tokens": 32768}},
            "embedder": {"provider": "huggingface", "config": {"model": EMBED, "embedding_dims": 384}},
            "vector_store": {"provider": "qdrant", "config": {"collection_name": "mem", "path": str(d / "qdrant"),
                                                              "embedding_model_dims": 384, "on_disk": True}},
            "history_db_path": str(d / "history.db")})

    def add_session(self, sess, when, last=False):
        self.m.add([{"role": t["role"], "content": t["content"]} for t in sess], user_id="u", metadata={"timestamp": when})

    def recall(self, q):
        r = self.m.search(q, user_id="u", limit=TOPK)
        rs = r.get("results", r) if isinstance(r, dict) else r
        return "\n".join(f"[{(x.get('metadata') or {}).get('timestamp', '')}] {x['memory']}" for x in rs)

    def dump(self):
        r = self.m.get_all(user_id="u", limit=100000)
        return r.get("results", r) if isinstance(r, dict) else r


class LightMem:
    def __init__(self, d, model):
        from lightmem.memory.lightmem import LightMemory
        self.m = LightMemory.from_config({
            "pre_compress": True,
            "pre_compressor": {"model_name": "llmlingua-2", "configs": {"llmlingua_config": {
                "model_name": LLMLINGUA, "device_map": "cpu", "use_llmlingua2": True}}},
            "topic_segment": True, "precomp_topic_shared": True, "topic_segmenter": {"model_name": "llmlingua-2"},
            "messages_use": "user_only", "metadata_generate": True, "text_summary": True,
            "memory_manager": {"model_name": "openai", "configs": {"model": model, "api_key": "EMPTY", "max_tokens": 16000,
                                                                    "openai_base_url": os.environ["OPENAI_BASE_URL"]}},
            "extract_threshold": 0.1, "index_strategy": "embedding",
            "text_embedder": {"model_name": "huggingface", "configs": {"model": EMBED, "embedding_dims": 384,
                                                                        "model_kwargs": {"device": "cpu"}}},
            "retrieve_strategy": "embedding",
            "embedding_retriever": {"model_name": "qdrant", "configs": {"collection_name": "mem", "embedding_model_dims": 384,
                                                                         "path": str(d / "qdrant")}},
            "update": "offline"})

    def add_session(self, sess, when, last=False):
        """last: flush LightMem's buffers after this session (before a question is asked)."""
        sess = list(sess)
        while sess and sess[0]["role"] != "user": sess.pop(0)
        n = len(sess) // 2
        for k in range(n):
            pair = [dict(role=t["role"], content=t["content"], time_stamp=when) for t in sess[2 * k: 2 * k + 2]]
            if len(pair) < 2 or pair[0]["role"] != "user" or pair[1]["role"] != "assistant": continue
            flush = last and k == n - 1
            self.m.add_memory(messages=pair, force_segment=flush, force_extract=flush)

    def recall(self, q):
        return "\n".join(self.m.retrieve(q, limit=20))

    def dump(self):
        return [r.get("payload", r) if isinstance(r, dict) else str(r) for r in self.m.embedding_retriever.get_all(with_vectors=False)]


SYSTEMS = {"amem": AMem, "mem0": Mem0, "lightmem": LightMem}


def ask(cli, mem, q, model):
    from run_target_model import build_prompts
    out = {}
    for k, text in q.items():
        hist = mem.recall(text)
        sp, up = build_prompts(hist, text, "dim3_query" if k == "dim3_query" else "dim1_query")
        r = cli.chat.completions.create(model=model, messages=[{"role": "system", "content": sp}, {"role": "user", "content": up}],
                                        **C.NO_THINK)
        out[k] = {"answer": r.choices[0].message.content or "", "retrieved": hist}
    return out


def run_item(mem, item, q, model):
    """-> (answers, early answers), each {label: {answer, retrieved}}."""
    from openai import OpenAI
    cli = OpenAI(api_key="EMPTY", base_url=os.environ["OPENAI_BASE_URL"], timeout=7200, max_retries=0)
    rsi = item.get("relevant_session_index") or []
    new_idx = int(rsi[1]) if len(rsi) > 1 else -1
    hs, ts = item["haystack_session"], item.get("timestamps", [])
    last = max([i for i, x in enumerate(hs) if x] or [0])
    early = {}
    for i, sess in enumerate(hs):
        if i == new_idx:
            early = ask(cli, mem, q, model)
        if sess:
            mem.add_session(sess, ts[i] if i < len(ts) else "", last=(i == last or i == new_idx - 1))
    return ask(cli, mem, q, model), early
