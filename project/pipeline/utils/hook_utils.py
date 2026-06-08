
import torch
import contextlib
import functools

from typing import Iterable, List, Optional, Tuple, Callable
from jaxtyping import Float
from torch import Tensor

@contextlib.contextmanager
def add_hooks(
    module_forward_pre_hooks: List[Tuple[torch.nn.Module, Callable]],
    module_forward_hooks: List[Tuple[torch.nn.Module, Callable]],
    **kwargs
):
    """
    Context manager for temporarily adding forward hooks to a model.

    Parameters
    ----------
    module_forward_pre_hooks
        A list of pairs: (module, fnc) The function will be registered as a
            forward pre hook on the module
    module_forward_hooks
        A list of pairs: (module, fnc) The function will be registered as a
            forward hook on the module
    """
    try:
        handles = []
        for module, hook in module_forward_pre_hooks:
            partial_hook = functools.partial(hook, **kwargs)
            handles.append(module.register_forward_pre_hook(partial_hook))
        for module, hook in module_forward_hooks:
            partial_hook = functools.partial(hook, **kwargs)
            handles.append(module.register_forward_hook(partial_hook))
        yield
    finally:
        for h in handles:
            h.remove()

def get_direction_ablation_input_pre_hook(direction: Tensor):
    def hook_fn(module, input):
        nonlocal direction

        if isinstance(input, tuple):
            activation: Float[Tensor, "batch_size seq_len d_model"] = input[0]
        else:
            activation: Float[Tensor, "batch_size seq_len d_model"] = input

        direction = direction / (direction.norm(dim=-1, keepdim=True) + 1e-8)
        direction = direction.to(activation) 
        activation -= (activation @ direction).unsqueeze(-1) * direction 

        if isinstance(input, tuple):
            return (activation, *input[1:])
        else:
            return activation
    return hook_fn

def get_direction_ablation_output_hook(direction: Tensor):
    def hook_fn(module, input, output):
        nonlocal direction

        if isinstance(output, tuple):
            activation: Float[Tensor, "batch_size seq_len d_model"] = output[0]
        else:
            activation: Float[Tensor, "batch_size seq_len d_model"] = output

        direction = direction / (direction.norm(dim=-1, keepdim=True) + 1e-8)
        direction = direction.to(activation)
        activation -= (activation @ direction).unsqueeze(-1) * direction 

        if isinstance(output, tuple):
            return (activation, *output[1:])
        else:
            return activation

    return hook_fn

def get_all_direction_ablation_hooks(
    model_base,
    direction: Float[Tensor, 'd_model'],
):
    return get_direction_ablation_hooks_for_module_types(
        model_base=model_base,
        direction=direction,
        module_types=("resid_pre", "attention", "ssm", "mlp"),
    )

def _module_at(modules, layer: int) -> Optional[torch.nn.Module]:
    if modules is None or layer >= len(modules):
        return None
    return modules[layer]

def _dedupe_modules(modules: Iterable[Optional[torch.nn.Module]]):
    seen = set()
    for module in modules:
        if module is None:
            continue
        module_id = id(module)
        if module_id in seen:
            continue
        seen.add(module_id)
        yield module

def get_direction_ablation_hooks_for_module_types(
    model_base,
    direction: Float[Tensor, 'd_model'],
    module_types: Iterable[str],
):
    normalized_types = {module_type.lower() for module_type in module_types}
    if "all" in normalized_types:
        normalized_types = {"resid_pre", "attention", "ssm", "mlp"}

    n_layers = model_base.model.config.num_hidden_layers
    fwd_pre_hooks = []
    fwd_hooks = []

    if normalized_types.intersection({"resid_pre", "block", "blocks"}):
        fwd_pre_hooks.extend(
            (module, get_direction_ablation_input_pre_hook(direction=direction))
            for module in _dedupe_modules(_module_at(model_base.model_block_modules, layer) for layer in range(n_layers))
        )

    output_module_groups = {
        "attention": getattr(model_base, "model_attn_modules", None),
        "attn": getattr(model_base, "model_attn_modules", None),
        "ssm": getattr(model_base, "model_ssm_modules", None),
        "mamba": getattr(model_base, "model_ssm_modules", None),
        "mlp": getattr(model_base, "model_mlp_modules", None),
        "moe": getattr(model_base, "model_mlp_modules", None),
    }

    for module_type, modules in output_module_groups.items():
        if module_type not in normalized_types:
            continue

        fwd_hooks.extend(
            (module, get_direction_ablation_output_hook(direction=direction))
            for module in _dedupe_modules(_module_at(modules, layer) for layer in range(n_layers))
        )

    return fwd_pre_hooks, fwd_hooks

def get_directional_patching_input_pre_hook(direction: Float[Tensor, "d_model"], coeff: Float[Tensor, ""]):
    def hook_fn(module, input):
        nonlocal direction

        if isinstance(input, tuple):
            activation: Float[Tensor, "batch_size seq_len d_model"] = input[0]
        else:
            activation: Float[Tensor, "batch_size seq_len d_model"] = input

        direction = direction / (direction.norm(dim=-1, keepdim=True) + 1e-8)
        direction = direction.to(activation) 
        activation -= (activation @ direction).unsqueeze(-1) * direction 
        activation += coeff * direction

        if isinstance(input, tuple):
            return (activation, *input[1:])
        else:
            return activation
    return hook_fn

def get_activation_addition_input_pre_hook(vector: Float[Tensor, "d_model"], coeff: Float[Tensor, ""]):
    def hook_fn(module, input):
        nonlocal vector

        if isinstance(input, tuple):
            activation: Float[Tensor, "batch_size seq_len d_model"] = input[0]
        else:
            activation: Float[Tensor, "batch_size seq_len d_model"] = input

        vector = vector.to(activation)
        activation += coeff * vector

        if isinstance(input, tuple):
            return (activation, *input[1:])
        else:
            return activation
    return hook_fn
