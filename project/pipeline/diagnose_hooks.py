import argparse
import json
import os
from collections import defaultdict

import torch
from tqdm import tqdm

from dataset.load_dataset import load_dataset_split
from pipeline.model_utils.model_factory import construct_model_base


def parse_args():
    parser = argparse.ArgumentParser(description="Measure whether direction-ablation hooks are active.")
    parser.add_argument("--model_path", required=True)
    parser.add_argument("--model_alias", default=None)
    parser.add_argument("--direction_path", default=None)
    parser.add_argument("--n_prompts", type=int, default=16)
    parser.add_argument("--batch_size", type=int, default=4)
    parser.add_argument(
        "--module_types",
        default="resid_pre,attention,ssm,mlp",
        help="Comma-separated module types to diagnose."
    )
    parser.add_argument("--output_path", default=None)
    return parser.parse_args()


def _module_at(modules, layer):
    if modules is None or layer >= len(modules):
        return None
    return modules[layer]


def _activation_from_input(input_value):
    if isinstance(input_value, tuple):
        return input_value[0]
    return input_value


def _replace_input_activation(input_value, activation):
    if isinstance(input_value, tuple):
        return (activation, *input_value[1:])
    return activation


def _activation_from_output(output_value):
    if isinstance(output_value, tuple):
        return output_value[0]
    return output_value


def _replace_output_activation(output_value, activation):
    if isinstance(output_value, tuple):
        return (activation, *output_value[1:])
    return activation


def _empty_stats(module_type, layer, layer_type):
    return {
        "module_type": module_type,
        "layer": layer,
        "layer_type": layer_type,
        "hook_called": 0,
        "shape_mismatch": 0,
        "tokens": 0,
        "activation_norm_sum": 0.0,
        "delta_norm_sum": 0.0,
        "projection_before_sum": 0.0,
        "projection_after_sum": 0.0,
        "projection_removed_sum": 0.0,
    }


def _update_stats(stats, activation, patched, direction):
    with torch.no_grad():
        before = activation.detach().to(torch.float32)
        after = patched.detach().to(torch.float32)
        d = direction.detach().to(before.device, dtype=torch.float32)
        d = d / (d.norm() + 1e-8)

        delta = after - before
        proj_before = before @ d
        proj_after = after @ d
        tokens = before.numel() // before.shape[-1]

        stats["tokens"] += int(tokens)
        stats["activation_norm_sum"] += before.norm().item()
        stats["delta_norm_sum"] += delta.norm().item()
        stats["projection_before_sum"] += proj_before.sum().item()
        stats["projection_after_sum"] += proj_after.sum().item()
        stats["projection_removed_sum"] += (proj_before - proj_after).sum().item()


def _patch_activation(activation, direction):
    d = direction.to(activation.device, dtype=activation.dtype)
    d = d / (d.norm() + 1e-8)
    return activation - (activation @ d).unsqueeze(-1) * d


def make_input_hook(stats, direction):
    def hook_fn(module, input_value):
        activation = _activation_from_input(input_value)
        stats["hook_called"] += 1

        if not torch.is_tensor(activation) or activation.shape[-1] != direction.shape[-1]:
            stats["shape_mismatch"] += 1
            return input_value

        patched = _patch_activation(activation, direction)
        _update_stats(stats, activation, patched, direction)
        return _replace_input_activation(input_value, patched)

    return hook_fn


def make_output_hook(stats, direction):
    def hook_fn(module, input_value, output_value):
        activation = _activation_from_output(output_value)
        stats["hook_called"] += 1

        if not torch.is_tensor(activation) or activation.shape[-1] != direction.shape[-1]:
            stats["shape_mismatch"] += 1
            return output_value

        patched = _patch_activation(activation, direction)
        _update_stats(stats, activation, patched, direction)
        return _replace_output_activation(output_value, patched)

    return hook_fn


def hooks_for_module_type(model_base, module_type, direction):
    n_layers = model_base.model.config.num_hidden_layers
    layer_types = getattr(model_base, "model_layer_types", [None] * n_layers)
    rows = []
    handles = []

    if module_type == "resid_pre":
        modules = model_base.model_block_modules
        for layer in range(n_layers):
            module = _module_at(modules, layer)
            if module is None:
                continue
            stats = _empty_stats(module_type, layer, layer_types[layer])
            handles.append(module.register_forward_pre_hook(make_input_hook(stats, direction)))
            rows.append(stats)
        return handles, rows

    module_map = {
        "attention": getattr(model_base, "model_attn_modules", None),
        "ssm": getattr(model_base, "model_ssm_modules", None),
        "mlp": getattr(model_base, "model_mlp_modules", None),
    }
    modules = module_map[module_type]
    for layer in range(n_layers):
        module = _module_at(modules, layer)
        if module is None:
            continue
        stats = _empty_stats(module_type, layer, layer_types[layer])
        handles.append(module.register_forward_hook(make_output_hook(stats, direction)))
        rows.append(stats)

    return handles, rows


def finalize_rows(rows):
    finalized = []
    for row in rows:
        row = dict(row)
        tokens = row["tokens"]
        row["delta_norm_over_activation_norm"] = (
            row["delta_norm_sum"] / row["activation_norm_sum"]
            if row["activation_norm_sum"]
            else None
        )
        row["projection_before_mean"] = row["projection_before_sum"] / tokens if tokens else None
        row["projection_after_mean"] = row["projection_after_sum"] / tokens if tokens else None
        row["projection_removed_mean"] = row["projection_removed_sum"] / tokens if tokens else None
        finalized.append(row)
    return finalized


def summarize(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["module_type"]].append(row)

    summary = {}
    for module_type, module_rows in grouped.items():
        called = [row for row in module_rows if row["hook_called"] > 0]
        proj_removed = [
            abs(row["projection_removed_mean"])
            for row in called
            if row["projection_removed_mean"] is not None
        ]
        rel_delta = [
            row["delta_norm_over_activation_norm"]
            for row in called
            if row["delta_norm_over_activation_norm"] is not None
        ]
        summary[module_type] = {
            "modules": len(module_rows),
            "modules_called": len(called),
            "total_hook_calls": sum(row["hook_called"] for row in module_rows),
            "total_shape_mismatches": sum(row["shape_mismatch"] for row in module_rows),
            "mean_abs_projection_removed": sum(proj_removed) / len(proj_removed) if proj_removed else 0.0,
            "mean_delta_norm_over_activation_norm": sum(rel_delta) / len(rel_delta) if rel_delta else 0.0,
        }

    return summary


def main():
    args = parse_args()
    model_alias = args.model_alias or os.environ.get("MODEL_ALIAS") or os.path.basename(args.model_path)
    direction_path = args.direction_path or os.path.join(
        os.path.dirname(os.path.realpath(__file__)),
        "runs",
        model_alias,
        "direction.pt",
    )
    output_path = args.output_path or os.path.join(
        os.path.dirname(os.path.realpath(__file__)),
        "runs",
        model_alias,
        "hook_diagnostics.json",
    )

    model_base = construct_model_base(args.model_path)
    direction = torch.load(direction_path, map_location=model_base.model.device)

    harmful = load_dataset_split(harmtype="harmful", split="val", instructions_only=True)
    harmless = load_dataset_split(harmtype="harmless", split="val", instructions_only=True)
    instructions = harmful[: args.n_prompts // 2] + harmless[: args.n_prompts - args.n_prompts // 2]

    all_rows = []
    module_types = [part.strip() for part in args.module_types.split(",") if part.strip()]

    for module_type in module_types:
        print(f"Diagnosing {module_type}")
        handles, rows = hooks_for_module_type(model_base, module_type, direction)
        try:
            for i in tqdm(range(0, len(instructions), args.batch_size)):
                inputs = model_base.tokenize_instructions_fn(instructions=instructions[i:i + args.batch_size])
                with torch.no_grad():
                    model_base.model(
                        input_ids=inputs.input_ids.to(model_base.model.device),
                        attention_mask=inputs.attention_mask.to(model_base.model.device),
                    )
        finally:
            for handle in handles:
                handle.remove()

        all_rows.extend(finalize_rows(rows))

    result = {
        "model_alias": model_alias,
        "model_path": args.model_path,
        "direction_path": direction_path,
        "n_prompts": len(instructions),
        "batch_size": args.batch_size,
        "summary": summarize(all_rows),
        "rows": all_rows,
    }

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(result, f, indent=2)

    print(json.dumps(result["summary"], indent=2))
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
