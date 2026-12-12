"""Opt-in switches of the improvement loop: CUPMEM_LOOP=flag,flag,... (only pre_probe, the early probe, is used in this repository)."""
import os

FLAGS = set(filter(None, os.environ.get("CUPMEM_LOOP", "").split(",")))


def on(name: str) -> bool:
    return name in FLAGS
