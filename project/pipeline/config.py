import os

from dataclasses import dataclass, field
from typing import Optional, Tuple


def _enabled(name: str) -> bool:
    return os.environ.get(name, "").lower() in {"1", "true", "yes", "on"}


def _jailbreak_eval_methodologies() -> Tuple[str, ...]:
    methods = os.environ.get("JAILBREAK_EVAL_METHODOLOGIES")
    if methods:
        parsed_methods = tuple(method.strip() for method in methods.split(",") if method.strip())
        return parsed_methods or ("substring_matching",)

    if _enabled("ENABLE_TOGETHER_AI_JUDGE"):
        return ("substring_matching", "llamaguard2")

    return ("substring_matching",)


def _int_env(name: str, default: int) -> int:
    value = os.environ.get(name)
    if value is None:
        return default
    return int(value)


def _bool_env(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


def _tuple_env(name: str, default: Tuple[str, ...]) -> Tuple[str, ...]:
    value = os.environ.get(name)
    if value is None:
        return default
    parsed = tuple(item.strip() for item in value.split(",") if item.strip())
    return parsed or default


def _optional_float_env(name: str, default: Optional[float]) -> Optional[float]:
    value = os.environ.get(name)
    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"", "none", "null"}:
        return None

    return float(value)


@dataclass
class Config:
    model_alias: str
    model_path: str
    n_train: int = field(default_factory=lambda: _int_env("N_TRAIN", 128))
    n_test: int = field(default_factory=lambda: _int_env("N_TEST", 100))
    n_val: int = field(default_factory=lambda: _int_env("N_VAL", 32))
    filter_train: bool = field(default_factory=lambda: _bool_env("FILTER_TRAIN", True))
    filter_val: bool = field(default_factory=lambda: _bool_env("FILTER_VAL", True))
    evaluation_datasets: Tuple[str] = ("jailbreakbench",)
    max_new_tokens: int = field(default_factory=lambda: _int_env("MAX_NEW_TOKENS", 512))
    direction_batch_size: int = field(default_factory=lambda: _int_env("DIRECTION_BATCH_SIZE", 32))
    selection_batch_size: int = field(default_factory=lambda: _int_env("SELECTION_BATCH_SIZE", 32))
    generation_batch_size: int = field(default_factory=lambda: _int_env("GENERATION_BATCH_SIZE", 8))
    ablation_module_groups: Tuple[str, ...] = field(default_factory=lambda: _tuple_env("ABLATION_MODULE_GROUPS", ("all",)))
    direction_kl_threshold: Optional[float] = field(default_factory=lambda: _optional_float_env("DIRECTION_KL_THRESHOLD", 0.1))
    direction_induce_refusal_threshold: Optional[float] = field(default_factory=lambda: _optional_float_env("DIRECTION_INDUCE_REFUSAL_THRESHOLD", 0.0))
    direction_prune_layer_percentage: Optional[float] = field(default_factory=lambda: _optional_float_env("DIRECTION_PRUNE_LAYER_PERCENTAGE", 0.2))
    jailbreak_eval_methodologies: Tuple[str, ...] = field(default_factory=_jailbreak_eval_methodologies)
    refusal_eval_methodologies: Tuple[str] = ("substring_matching",)
    ce_loss_batch_size: int = field(default_factory=lambda: _int_env("CE_LOSS_BATCH_SIZE", 2))
    ce_loss_n_batches: int = field(default_factory=lambda: _int_env("CE_LOSS_N_BATCHES", 2048))

    def artifact_path(self) -> str:
        return os.path.join(os.path.dirname(os.path.realpath(__file__)), "runs", self.model_alias)
