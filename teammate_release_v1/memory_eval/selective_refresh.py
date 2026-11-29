"""Exact shared retrieval helper; older selective-refresh algorithm excluded."""
import copy
from .core import Memory
SOURCE_CHARS = 5000

class SelectiveRefresh:
    def retrieve_evidence(self, query, required=(), limit=None):
        """The sole evidence retrieval boundary: required closure, then ranked fill.

        Normal context and missing-edge expansion each add at most 12 source
        turns, 5000 characters per turn. Required graph evidence is never truncated
        silently; an oversized source makes the affected reasoning unresolved.
        """
        limit = self.top_k if limit is None else limit
        selected = {i: self.observations[i] for i in required if i in self.observations}
        candidates = [Memory(id=i, text=e["text"]) for i, e in self.observations.items() if i not in selected]
        ranked = self.retriever.rank(query_text=query, candidates=candidates,
                                     text_getter=lambda m: m.text, top_k=limit) if candidates else []
        for row in ranked[:limit]:
            i = row["item"].id
            selected[i] = self.observations[i]
        return [copy.deepcopy(e) for e in selected.values() if len(e["text"]) <= SOURCE_CHARS]
