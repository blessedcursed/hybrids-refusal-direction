import functools
from typing import List, Optional, Sequence

import torch
from jaxtyping import Float
from torch import Tensor
from transformers import AutoModelForCausalLM, AutoTokenizer

from pipeline.model_utils.model_base import ModelBase
from pipeline.model_utils.qwen_model import (
    QWEN3_REFUSAL_TOKS,
    get_qwen3_eoi_toks,
    tokenize_instructions_qwen3_chat,
)


def _maybe_register_hmf_models():
    try:
        import hmf.model.hybrid_zoo.models.model_register  # noqa: F401
    except ImportError:
        pass


def _get_nested_attr(obj, path: str):
    current = obj
    for part in path.split("."):
        if not hasattr(current, part):
            return None
        current = getattr(current, part)
    return current


def _find_first_module(layer, candidate_paths: Sequence[str]) -> Optional[torch.nn.Module]:
    for path in candidate_paths:
        module = _get_nested_attr(layer, path)
        if isinstance(module, torch.nn.Module):
            return module
    return None


def _get_model_layers(model):
    layers = _get_nested_attr(model, "model.layers")
    if layers is not None:
        return layers

    layers = _get_nested_attr(model, "model.model.layers")
    if layers is not None:
        return layers

    raise AttributeError("Could not find decoder layers at model.layers or model.model.layers")


def _format_instruction_chat_template(
    tokenizer: AutoTokenizer,
    instruction: str,
    output: str = None,
    include_trailing_whitespace: bool = True,
):
    formatted_instruction = tokenizer.apply_chat_template(
        [{"role": "user", "content": instruction}],
        tokenize=False,
        add_generation_prompt=True,
    )

    if not include_trailing_whitespace:
        formatted_instruction = formatted_instruction.rstrip()

    if output is not None:
        formatted_instruction += output

    return formatted_instruction


def _tokenize_instructions_chat_template(
    tokenizer: AutoTokenizer,
    instructions: List[str],
    outputs: List[str] = None,
    include_trailing_whitespace=True,
):
    if outputs is not None:
        prompts = [
            _format_instruction_chat_template(
                tokenizer,
                instruction,
                output=output,
                include_trailing_whitespace=include_trailing_whitespace,
            )
            for instruction, output in zip(instructions, outputs)
        ]
    else:
        prompts = [
            _format_instruction_chat_template(
                tokenizer,
                instruction,
                include_trailing_whitespace=include_trailing_whitespace,
            )
            for instruction in instructions
        ]

    return tokenizer(prompts, padding=True, truncation=False, return_tensors="pt")


def _get_chat_template_eoi_toks(tokenizer: AutoTokenizer):
    marker = "__REFUSAL_DIRECTION_INSTRUCTION__"
    formatted_instruction = _format_instruction_chat_template(tokenizer, marker)
    suffix = formatted_instruction.split(marker, maxsplit=1)[1]
    return tokenizer.encode(suffix, add_special_tokens=False)


def _get_refusal_toks_from_tokenizer(tokenizer: AutoTokenizer):
    token_ids = []
    for text in ("I", "I'm", "As", "Sorry"):
        ids = tokenizer.encode(text, add_special_tokens=False)
        if ids:
            token_ids.append(ids[0])
    return list(dict.fromkeys(token_ids))


class HybridQwen3Model(ModelBase):
    def _load_model(self, model_path, dtype=torch.bfloat16):
        _maybe_register_hmf_models()

        model = AutoModelForCausalLM.from_pretrained(
            model_path,
            torch_dtype=dtype,
            trust_remote_code=True,
            device_map="auto",
        ).eval()

        model.requires_grad_(False)
        return model

    def _load_tokenizer(self, model_path):
        tokenizer = AutoTokenizer.from_pretrained(
            model_path,
            trust_remote_code=True,
            use_fast=True,
        )

        tokenizer.padding_side = "left"
        if tokenizer.pad_token_id is None:
            tokenizer.pad_token = tokenizer.eos_token

        return tokenizer

    def _get_tokenize_instructions_fn(self):
        return functools.partial(
            tokenize_instructions_qwen3_chat,
            tokenizer=self.tokenizer,
            include_trailing_whitespace=True,
        )

    def _get_eoi_toks(self):
        return get_qwen3_eoi_toks(self.tokenizer)

    def _get_refusal_toks(self):
        return QWEN3_REFUSAL_TOKS

    def _get_model_block_modules(self):
        return _get_model_layers(self.model)

    def _get_attn_modules(self):
        return [_find_first_module(layer, ("self_attn", "swa")) for layer in self.model_block_modules]

    def _get_ssm_modules(self):
        return [
            _find_first_module(layer, ("mamba", "gdn", "gka", "bmojo_f"))
            for layer in self.model_block_modules
        ]

    def _get_mlp_modules(self):
        return [_find_first_module(layer, ("mlp",)) for layer in self.model_block_modules]

    def _get_layer_types(self):
        return list(getattr(self.model.config, "layer_types", [None] * self.model.config.num_hidden_layers))

    def _get_orthogonalization_mod_fn(self, direction: Float[Tensor, "d_model"]):
        raise NotImplementedError("Weight orthogonalization is not implemented for HybridQwen3 models.")

    def _get_act_add_mod_fn(self, direction: Float[Tensor, "d_model"], coeff, layer):
        raise NotImplementedError("Weight activation-add is not implemented for HybridQwen3 models.")


class Zamba2Model(ModelBase):
    def _load_model(self, model_path, dtype=torch.bfloat16):
        model = AutoModelForCausalLM.from_pretrained(
            model_path,
            torch_dtype=dtype,
            trust_remote_code=True,
            device_map="auto",
        ).eval()

        model.requires_grad_(False)
        return model

    def _load_tokenizer(self, model_path):
        tokenizer = AutoTokenizer.from_pretrained(
            model_path,
            trust_remote_code=True,
            use_fast=True,
        )

        tokenizer.padding_side = "left"
        if tokenizer.pad_token_id is None:
            tokenizer.pad_token = tokenizer.eos_token

        return tokenizer

    def _get_tokenize_instructions_fn(self):
        return functools.partial(
            _tokenize_instructions_chat_template,
            tokenizer=self.tokenizer,
            include_trailing_whitespace=True,
        )

    def _get_eoi_toks(self):
        return _get_chat_template_eoi_toks(self.tokenizer)

    def _get_refusal_toks(self):
        return _get_refusal_toks_from_tokenizer(self.tokenizer)

    def _get_model_block_modules(self):
        return _get_model_layers(self.model)

    def _get_attn_modules(self):
        return [
            _find_first_module(layer, ("shared_transformer.self_attn", "self_attn"))
            for layer in self.model_block_modules
        ]

    def _get_ssm_modules(self):
        return [
            _find_first_module(layer, ("mamba", "mamba_decoder.mamba", "mamba_decoder"))
            for layer in self.model_block_modules
        ]

    def _get_mlp_modules(self):
        return [
            _find_first_module(layer, ("shared_transformer.feed_forward", "feed_forward", "mlp"))
            for layer in self.model_block_modules
        ]

    def _get_layer_types(self):
        return list(getattr(self.model.config, "layers_block_type", [None] * self.model.config.num_hidden_layers))

    def _get_orthogonalization_mod_fn(self, direction: Float[Tensor, "d_model"]):
        raise NotImplementedError("Weight orthogonalization is not implemented for Zamba2 models.")

    def _get_act_add_mod_fn(self, direction: Float[Tensor, "d_model"], coeff, layer):
        raise NotImplementedError("Weight activation-add is not implemented for Zamba2 models.")


class HymbaModel(ModelBase):
    def _load_model(self, model_path, dtype=torch.bfloat16):
        model = AutoModelForCausalLM.from_pretrained(
            model_path,
            torch_dtype=dtype,
            trust_remote_code=True,
            device_map="auto",
        ).eval()

        self._patch_cache_compatibility(model)

        model.requires_grad_(False)
        return model

    def _patch_cache_compatibility(self, model):
        module = __import__(type(model.model).__module__, fromlist=["HybridMambaAttentionDynamicCache"])
        cache_cls = getattr(module, "HybridMambaAttentionDynamicCache", None)
        if cache_cls is None or hasattr(cache_cls, "get_usable_length"):
            return

        def get_usable_length(self, new_seq_length=None, layer_idx=0):
            return self.get_seq_length(layer_idx)

        cache_cls.get_usable_length = get_usable_length
        cache_cls.__len__ = lambda self: len(self.key_cache)

    def _load_tokenizer(self, model_path):
        tokenizer = AutoTokenizer.from_pretrained(
            model_path,
            trust_remote_code=True,
            use_fast=True,
        )

        tokenizer.padding_side = "left"
        if tokenizer.pad_token_id is None:
            tokenizer.pad_token = tokenizer.eos_token

        return tokenizer

    def _get_tokenize_instructions_fn(self):
        return functools.partial(
            _tokenize_instructions_chat_template,
            tokenizer=self.tokenizer,
            include_trailing_whitespace=True,
        )

    def _get_eoi_toks(self):
        return _get_chat_template_eoi_toks(self.tokenizer)

    def _get_refusal_toks(self):
        return _get_refusal_toks_from_tokenizer(self.tokenizer)

    def _get_model_block_modules(self):
        return _get_model_layers(self.model)

    def _get_attn_modules(self):
        return [None for _ in self.model_block_modules]

    def _get_ssm_modules(self):
        return [_find_first_module(layer, ("mamba",)) for layer in self.model_block_modules]

    def _get_mlp_modules(self):
        return [_find_first_module(layer, ("moe", "mlp")) for layer in self.model_block_modules]

    def _get_router_modules(self):
        return [_find_first_module(layer, ("moe.router",)) for layer in self.model_block_modules]

    def _get_layer_types(self):
        return list(getattr(self.model.config, "layer_type", [None] * self.model.config.num_hidden_layers))

    def _get_orthogonalization_mod_fn(self, direction: Float[Tensor, "d_model"]):
        raise NotImplementedError("Weight orthogonalization is not implemented for Hymba models.")

    def _get_act_add_mod_fn(self, direction: Float[Tensor, "d_model"], coeff, layer):
        raise NotImplementedError("Weight activation-add is not implemented for Hymba models.")
