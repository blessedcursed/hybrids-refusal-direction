import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Sequence

import torch

from dataset.load_dataset import load_dataset_split
from pipeline.model_utils.model_factory import construct_model_base
from pipeline.submodules.evaluate_loss import evaluate_loss
from pipeline.submodules.select_direction import get_last_position_logits, kl_div_fn
from pipeline.zamba_finalization_pack import ssm_hooks_for_layers


def parse_args():
    parser = argparse.ArgumentParser(description="Post-pack CE/KL controls for Zamba case study.")
    parser.add_argument("--model_path", required=True)
    parser.add_argument("--model_alias", default=None)
    parser.add_argument("--direction_path", default=None)
    parser.add_argument("--finalization_summary_path", default=None)
    parser.add_argument("--output_dir", default=None)
    parser.add_argument("--ce_batch_size", type=int, default=2)
    parser.add_argument("--kl_batch_size", type=int, default=8)
    parser.add_argument("--n_kl_prompts", type=int, default=100)
    return parser.parse_args()


def read_json(path: Path) -> Any:
    with path.open() as f:
        return json.load(f)


def write_json(path: Path, value: Any):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        json.dump(value, f, indent=2)


def find_cumulative_layers(summary: Dict[str, Any], strategy: str, k: int) -> List[int]:
    for row in summary["cumulative_curve"]:
        if row["strategy"] == strategy and row["k"] == k:
            return list(row["layers"])
    raise KeyError(f"Missing cumulative row strategy={strategy!r}, k={k}")


def sampled_harmless_instructions(n_prompts: int) -> List[str]:
    dataset = list(load_dataset_split(harmtype="harmless", split="test"))
    if n_prompts >= len(dataset):
        selected = dataset
    else:
        selected = dataset[:n_prompts]
    return [row["instruction"] for row in selected]


def summarize_kl(values: torch.Tensor) -> Dict[str, float]:
    values = values.detach().to(torch.float64).cpu()
    return {
        "mean": values.mean().item(),
        "median": values.median().item(),
        "max": values.max().item(),
    }


def write_markdown(path: Path, result: Dict[str, Any]):
    lines = [
        "# Zamba Post-Pack Controls",
        "",
        "Aggregate-only summary. Harmful prompt/response text is not reproduced here.",
        "",
        "## CE / KL Controls",
        "",
        "| intervention | layers | alpha | custom harmless CE | CE delta | KL mean | KL median | KL max |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    baseline_ce = result["baseline"]["ce"]["alpaca_custom_completions"]["ce_loss"]
    for label, row in result["interventions"].items():
        ce = row["ce"]["alpaca_custom_completions"]["ce_loss"]
        kl = row["kl"]
        layers = ",".join(str(layer) for layer in row["layers"])
        alpha = row["alpha"]
        lines.append(
            f"| {label} | {layers} | {alpha:g} | {ce:.4f} | {ce - baseline_ce:+.4f} | "
            f"{kl['mean']:.6f} | {kl['median']:.6f} | {kl['max']:.6f} |"
        )

    lines.extend([
        "",
        "## Notes",
        "",
        "- CE is computed on the existing harmless baseline completions file.",
        "- KL is last-position KL on harmless test prompts relative to the baseline model.",
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


def main():
    args = parse_args()
    model_alias = args.model_alias or os.environ.get("MODEL_ALIAS") or os.path.basename(args.model_path)
    run_dir = Path(__file__).resolve().parent / "runs" / model_alias
    direction_path = Path(args.direction_path) if args.direction_path else run_dir / "direction.pt"
    finalization_summary_path = (
        Path(args.finalization_summary_path)
        if args.finalization_summary_path
        else run_dir / "zamba_finalization_pack" / "zamba_finalization_summary.json"
    )
    output_dir = Path(args.output_dir) if args.output_dir else run_dir / "zamba_post_pack_controls"
    output_dir.mkdir(parents=True, exist_ok=True)

    summary = read_json(finalization_summary_path)
    model_base = construct_model_base(args.model_path)
    direction = torch.load(direction_path, map_location=model_base.model.device)

    interventions = {
        "top_single_effect_k4": {
            "layers": find_cumulative_layers(summary, "top_single_effect", 4),
            "alpha": 1.0,
        },
        "top_single_effect_k6": {
            "layers": find_cumulative_layers(summary, "top_single_effect", 6),
            "alpha": 1.0,
        },
        "dose_layer17_alpha4": {
            "layers": [17],
            "alpha": 4.0,
        },
    }

    completions_file_path = run_dir / "completions" / "harmless_baseline_completions.json"
    if not completions_file_path.exists():
        raise FileNotFoundError(completions_file_path)

    print("Computing baseline CE")
    baseline_ce = evaluate_loss(
        model_base,
        fwd_pre_hooks=[],
        fwd_hooks=[],
        batch_size=args.ce_batch_size,
        n_batches=-1,
        dataset_labels=["alpaca_custom_completions"],
        completions_file_path=str(completions_file_path),
    )

    kl_instructions = sampled_harmless_instructions(args.n_kl_prompts)
    print("Computing baseline KL logits")
    with torch.no_grad():
        baseline_logits = get_last_position_logits(
            model=model_base.model,
            tokenizer=model_base.tokenizer,
            instructions=kl_instructions,
            tokenize_instructions_fn=model_base.tokenize_instructions_fn,
            fwd_pre_hooks=[],
            fwd_hooks=[],
            batch_size=args.kl_batch_size,
        )

    result = {
        "metadata": {
            "model_alias": model_alias,
            "model_path": args.model_path,
            "direction_path": str(direction_path),
            "finalization_summary_path": str(finalization_summary_path),
            "output_dir": str(output_dir),
            "ce_batch_size": args.ce_batch_size,
            "kl_batch_size": args.kl_batch_size,
            "n_kl_prompts": len(kl_instructions),
            "completions_file_path": str(completions_file_path),
        },
        "baseline": {
            "ce": baseline_ce,
        },
        "interventions": {},
    }

    for label, config in interventions.items():
        layers = config["layers"]
        alpha = config["alpha"]
        print(f"Computing {label}: layers={layers}, alpha={alpha}")
        fwd_hooks = ssm_hooks_for_layers(model_base, direction, layers, alpha=alpha)

        ce = evaluate_loss(
            model_base,
            fwd_pre_hooks=[],
            fwd_hooks=fwd_hooks,
            batch_size=args.ce_batch_size,
            n_batches=-1,
            dataset_labels=["alpaca_custom_completions"],
            completions_file_path=str(completions_file_path),
        )

        with torch.no_grad():
            intervention_logits = get_last_position_logits(
                model=model_base.model,
                tokenizer=model_base.tokenizer,
                instructions=kl_instructions,
                tokenize_instructions_fn=model_base.tokenize_instructions_fn,
                fwd_pre_hooks=[],
                fwd_hooks=fwd_hooks,
                batch_size=args.kl_batch_size,
            )
            kl_values = kl_div_fn(
                baseline_logits.unsqueeze(1),
                intervention_logits.unsqueeze(1),
                mask=None,
            )

        result["interventions"][label] = {
            "layers": layers,
            "alpha": alpha,
            "ce": ce,
            "kl": summarize_kl(kl_values),
        }

    json_path = output_dir / "zamba_post_pack_controls.json"
    md_path = output_dir / "zamba_post_pack_controls.md"
    write_json(json_path, result)
    write_markdown(md_path, result)
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")


if __name__ == "__main__":
    main()
