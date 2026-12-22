"""Opt-in sequential 9A.1 inference and closed-journal optimizations.

The pinned campaign imports functions by name. Scope the substitutions to one
dedicated, single-threaded research worker and always restore those bindings.
"""
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from functools import lru_cache
import json
from unittest.mock import patch

import torch

from battlemind import action_features, action_policy, competitive, comparison, labels, prediction_report
from battlemind.planning import adaptive, switching
from .. import phase5_collect
from ..counterplay import evidence


def one_input(fn):
    """One identity hit only. No hashing of history or reuse across equal snapshots."""
    previous = result = None

    def once(obs):
        nonlocal previous, result
        if obs is not None and obs is previous:
            return result
        value = fn(obs)
        previous, result = obs, value
        return value

    return once


def frozen_actor(net):
    # Script the actual forward, including its finite/logit and legal-mask checks.
    if net.training or any(p.requires_grad for p in net.parameters()):
        raise ValueError("Expected frozen evaluation weights")
    return torch.jit.freeze(torch.jit.script(net), optimize_numerics=False)


@contextmanager
def inference():
    """Enter inside registered(). Load every network through the original strict factory."""
    load = competitive.load_models

    def build(names):
        bundle, metadata = load(names)
        actors = tuple(frozen_actor(net) for net in bundle.models.actors)
        return replace(bundle, models=replace(bundle.models, actors=actors)), metadata

    with ExitStack() as stack:
        for owners, name in (((competitive, action_policy), "encode_menu"),
                             ((adaptive, switching), "tokens")):
            fn = getattr(owners[0], name)
            if any(getattr(m, name) is not fn for m in owners):
                raise ValueError("Feature bindings changed")
            once = one_input(fn)
            for module in owners:
                stack.enter_context(patch.object(module, name, once))
        for name in ("species_types", "effectiveness"):
            table = lru_cache(maxsize=1024)(getattr(action_features, name))
            stack.enter_context(patch.object(action_features, name, table))
        stack.enter_context(patch.object(competitive, "load_models", build))
        yield


@contextmanager
def closed_journal(folder):
    """Decode a completed cell once. Recheck exact bytes at each use by read-only auditors."""
    target = folder / "decisions.jsonl"
    original = labels.read_jsonl
    raw = records = None

    def read(path):
        nonlocal raw, records
        if path != target:
            return original(path)
        data = path.read_bytes()
        if raw is None:
            records = [json.loads(line) for line in data.decode("utf8").splitlines()]
            raw = data
        elif data != raw:
            raise ValueError("Decision journal changed during audit")
        return records

    with ExitStack() as stack:
        for module in (labels, prediction_report, comparison, phase5_collect, evidence):
            stack.enter_context(patch.object(module, "read_jsonl", read))
        yield
