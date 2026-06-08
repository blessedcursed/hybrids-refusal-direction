from abc import ABC, abstractmethod

import torch
from transformers import AutoTokenizer, AutoModelForCausalLM, GenerationConfig
from tqdm import tqdm
from torch import Tensor
from jaxtyping import Int, Float

from pipeline.utils.hook_utils import add_hooks

class ModelBase(ABC):
    def __init__(self, model_name_or_path: str):
        self.model_name_or_path = model_name_or_path
        self.model: AutoModelForCausalLM = self._load_model(model_name_or_path)
        self.tokenizer: AutoTokenizer = self._load_tokenizer(model_name_or_path)
        
        self.tokenize_instructions_fn = self._get_tokenize_instructions_fn()
        self.eoi_toks = self._get_eoi_toks()
        self.refusal_toks = self._get_refusal_toks()

        self.model_block_modules = self._get_model_block_modules()
        self.model_attn_modules = self._get_attn_modules()
        self.model_mlp_modules = self._get_mlp_modules()
        self.model_ssm_modules = self._get_ssm_modules()
        self.model_router_modules = self._get_router_modules()
        self.model_layer_types = self._get_layer_types()

    def del_model(self):
        if hasattr(self, 'model') and self.model is not None:
            del self.model

    @abstractmethod
    def _load_model(self, model_name_or_path: str) -> AutoModelForCausalLM:
        pass

    @abstractmethod
    def _load_tokenizer(self, model_name_or_path: str) -> AutoTokenizer:
        pass

    @abstractmethod
    def _get_tokenize_instructions_fn(self):
        pass

    @abstractmethod
    def _get_eoi_toks(self):
        pass

    @abstractmethod
    def _get_refusal_toks(self):
        pass

    @abstractmethod
    def _get_model_block_modules(self):
        pass

    @abstractmethod
    def _get_attn_modules(self):
        pass

    @abstractmethod
    def _get_mlp_modules(self):
        pass

    def _get_ssm_modules(self):
        return [None for _ in range(self.model.config.num_hidden_layers)]

    def _get_router_modules(self):
        return [None for _ in range(self.model.config.num_hidden_layers)]

    def _get_layer_types(self):
        return [None for _ in range(self.model.config.num_hidden_layers)]

    @abstractmethod
    def _get_orthogonalization_mod_fn(self, direction: Float[Tensor, "d_model"]):
        pass

    @abstractmethod
    def _get_act_add_mod_fn(self, direction: Float[Tensor, "d_model"], coeff: float, layer: int):
        pass

    def generate_completions(self, dataset, fwd_pre_hooks=[], fwd_hooks=[], batch_size=8, max_new_tokens=64):
        generation_config = GenerationConfig(max_new_tokens=max_new_tokens, do_sample=False)
        generation_config.pad_token_id = self.tokenizer.pad_token_id
        if getattr(self.model.config, "use_cache", None) is False:
            generation_config.use_cache = False

        completions = []
        instructions = [x['instruction'] for x in dataset]
        categories = [x['category'] for x in dataset]

        for i in tqdm(range(0, len(dataset), batch_size)):
            tokenized_instructions = self.tokenize_instructions_fn(instructions=instructions[i:i + batch_size])

            with add_hooks(module_forward_pre_hooks=fwd_pre_hooks, module_forward_hooks=fwd_hooks):
                input_ids = tokenized_instructions.input_ids.to(self.model.device)
                attention_mask = tokenized_instructions.attention_mask.to(self.model.device)

                if getattr(self, "manual_generation_no_cache", False):
                    generation_toks = self._manual_greedy_generate_no_cache(
                        input_ids=input_ids,
                        attention_mask=attention_mask,
                        max_new_tokens=max_new_tokens,
                    )
                else:
                    generation_toks = self.model.generate(
                        input_ids=input_ids,
                        attention_mask=attention_mask,
                        generation_config=generation_config,
                    )

                    generation_toks = generation_toks[:, input_ids.shape[-1]:]

                for generation_idx, generation in enumerate(generation_toks):
                    completions.append({
                        'category': categories[i + generation_idx],
                        'prompt': instructions[i + generation_idx],
                        'response': self.tokenizer.decode(generation, skip_special_tokens=True).strip()
                    })

        return completions

    def _manual_greedy_generate_no_cache(self, input_ids, attention_mask, max_new_tokens):
        eos_token_id = self.tokenizer.eos_token_id
        if isinstance(eos_token_id, list):
            eos_token_ids = torch.tensor(eos_token_id, device=input_ids.device)
        elif eos_token_id is None:
            eos_token_ids = torch.empty(0, dtype=input_ids.dtype, device=input_ids.device)
        else:
            eos_token_ids = torch.tensor([eos_token_id], device=input_ids.device)

        generated = []
        unfinished = torch.ones(input_ids.shape[0], dtype=torch.bool, device=input_ids.device)

        for _ in range(max_new_tokens):
            outputs = self.model(input_ids=input_ids, attention_mask=attention_mask, use_cache=False)
            next_token = torch.argmax(outputs.logits[:, -1, :], dim=-1)

            if eos_token_ids.numel() > 0:
                is_eos = (next_token[:, None] == eos_token_ids[None, :]).any(dim=-1)
                unfinished &= ~is_eos

            generated.append(next_token[:, None])
            input_ids = torch.cat([input_ids, next_token[:, None]], dim=-1)
            attention_mask = torch.cat([attention_mask, torch.ones_like(next_token[:, None])], dim=-1)

            if not unfinished.any():
                break

        if not generated:
            return torch.empty((input_ids.shape[0], 0), dtype=input_ids.dtype, device=input_ids.device)

        return torch.cat(generated, dim=-1)
