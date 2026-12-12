from __future__ import annotations

import os
from typing import List, Optional

from .retrieval.embedding import BaseRetriever, build_retriever
from .llm_layer.client import LLMClient
from .memory.models import (
    SessionChunk,
    SessionDelta,
)
from .memory.schema import begin_dynamic_schema, end_dynamic_schema, schema_prompt_text
from .core.config import PipelineThresholds, TraceConfig
from .core.engine_utils import EngineUtilityMixin
from .core.sample_runner import SampleRunnerMixin
from .store_layer import ProfileStore
from .write.chunker import ChunkerMixin
from .write.delta_extractor import DeltaExtractorMixin
from .write.update_resolver import UpdateResolverMixin
from .write.invalidation_resolver import InvalidationResolverMixin
from .write.stale_linker import StaleLinkerMixin
from .write.schema_builder import SchemaBuilderMixin
from .write.writer import SessionWriterMixin
from .write.memory_editor import MemoryEditorMixin
from .query.action_grounding import ActionGroundingMixin
from .query.engine import QueryEngineMixin
from .query.retrieval import QueryRetrievalMixin
from .query.premise_verifier import VerifierBasisMixin


class CupMemEngine(EngineUtilityMixin, ChunkerMixin, SchemaBuilderMixin, DeltaExtractorMixin, UpdateResolverMixin, InvalidationResolverMixin, StaleLinkerMixin, MemoryEditorMixin, SessionWriterMixin, VerifierBasisMixin, ActionGroundingMixin, QueryRetrievalMixin, QueryEngineMixin, SampleRunnerMixin):
    def __init__(
        self,
        *,
        llm: LLMClient,
        embedding_model_path: Optional[str] = None,
        embedding_device: str = "cpu",
        thresholds: Optional[PipelineThresholds] = None,
        trace_config: Optional[TraceConfig] = None,
    ):
        self.llm = llm
        self.thresholds = thresholds or PipelineThresholds()
        self.trace_config = trace_config or TraceConfig()
        if not embedding_model_path:
            raise ValueError(
                "embedding_model_path is required. Please pass a local sentence-embedding model directory "
                "(for example, a local all-MiniLM-L6-v2 checkpoint)."
            )
        self.store = ProfileStore()
        self.embedding: BaseRetriever = build_retriever(
            embedding_model_path,
            device=embedding_device,
        )
        self.chunk_bank: List[SessionChunk] = []
        self.delta_store: List[SessionDelta] = []
        self._chunk_counter = 0
        self._delta_counter = 0
        self._proposal_counter = 0
        # Opt-in: let the schema expander add buckets/tracks per sample (see write/schema_expander.py).
        self.dynamic_schema = os.environ.get("CUPMEM_DYNAMIC_SCHEMA", "") == "1"
        # Opt-in: start each sample with no buckets at all; the schema builder creates every category.
        self.empty_schema = os.environ.get("CUPMEM_SCHEMA_MODE", "") == "empty"
        # Opt-in: the chunker sees no taxonomy, and the model labels each chunk before seeing the memory.
        self.neutral_prompts = os.environ.get("CUPMEM_NEUTRAL_PROMPTS", "") == "1"
        # Opt-in: keep only one group's buckets (memory/schema.py SCHEMA_GROUPS); no category can be added.
        self.schema_group = os.environ.get("CUPMEM_SCHEMA_GROUP", "")

    @property
    def schema_text(self) -> str:
        return schema_prompt_text()

    def reset(self) -> None:
        if self.schema_group:
            begin_dynamic_schema(group=self.schema_group)
        elif self.dynamic_schema:
            begin_dynamic_schema(empty=self.empty_schema)
        else:
            end_dynamic_schema()
        self.store.reset()
        self.bridge_notes = {}  # loop flag bridges: topic -> [{to, reason, session}] (write/invalidation_lanes.py)
        self.chunk_bank = []
        self.delta_store = []
        self._chunk_counter = 0
        self._delta_counter = 0
        self._proposal_counter = 0

    def _next_chunk_id(self) -> str:
        self._chunk_counter += 1
        return f"c_{self._chunk_counter:05d}"

    def _next_delta_id(self) -> str:
        self._delta_counter += 1
        return f"d_{self._delta_counter:05d}"

    def _next_proposal_id(self) -> str:
        self._proposal_counter += 1
        return f"lip_{self._proposal_counter:05d}"
