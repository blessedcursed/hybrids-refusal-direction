import argparse
import json
import random
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


JAILBREAK_DATASET = "jailbreakbench"
HARMLESS_DATASET = "harmless"
INTERVENTION_LABELS = (
    "baseline",
    "ablation",
    "ablation_resid_pre",
    "ablation_attention",
    "ablation_ssm",
    "ablation_mlp",
    "actadd",
)
HARMLESS_LABELS = ("baseline", "actadd")


def parse_args():
    parser = argparse.ArgumentParser(description="Summarize a pipeline run with bootstrap confidence intervals.")
    parser.add_argument("--run-dir", type=Path, required=True, help="Path to a pipeline/runs/<alias> directory.")
    parser.add_argument("--n-bootstrap", type=int, default=10_000, help="Number of bootstrap samples.")
    parser.add_argument("--seed", type=int, default=0, help="Bootstrap RNG seed.")
    parser.add_argument("--ci", type=float, default=0.95, help="Confidence interval mass.")
    parser.add_argument("--output-dir", type=Path, default=None, help="Defaults to <run-dir>/summary.")
    return parser.parse_args()


def load_json(path: Path) -> Any:
    with path.open() as f:
        return json.load(f)


def percentile(values: Sequence[float], q: float) -> float:
    if not values:
        raise ValueError("Cannot compute percentile of an empty sequence.")

    if len(values) == 1:
        return values[0]

    ordered = sorted(values)
    position = q * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def bootstrap_mean_ci(values: Sequence[float], n_bootstrap: int, ci: float, rng: random.Random) -> Optional[Tuple[float, float]]:
    if n_bootstrap <= 0 or not values:
        return None

    n = len(values)
    samples = []
    for _ in range(n_bootstrap):
        samples.append(sum(values[rng.randrange(n)] for _ in range(n)) / n)

    alpha = (1.0 - ci) / 2.0
    return percentile(samples, alpha), percentile(samples, 1.0 - alpha)


def extract_binary_scores(evaluation: Dict[str, Any], metric_key: str) -> Optional[List[int]]:
    completions = evaluation.get("completions")
    if not completions:
        return None

    scores = []
    for completion in completions:
        if metric_key not in completion:
            return None
        scores.append(int(completion[metric_key]))

    return scores


def summarize_eval_file(path: Path, metric_key: str, n_bootstrap: int, ci: float, rng: random.Random) -> Dict[str, Any]:
    evaluation = load_json(path)
    scores = extract_binary_scores(evaluation, metric_key)

    if scores is None:
        rate_key = "substring_matching_success_rate"
        rate = evaluation.get(rate_key)
        if rate is None:
            return {"available": False}
        return {"available": True, "n": None, "rate": rate, "ci": None}

    rate = sum(scores) / len(scores) if scores else 0.0
    ci_bounds = bootstrap_mean_ci(scores, n_bootstrap=n_bootstrap, ci=ci, rng=rng)

    result = {
        "available": True,
        "n": len(scores),
        "rate": rate,
        "ci": list(ci_bounds) if ci_bounds else None,
        "scores": scores,
    }
    return result


def summarize_eval_group(
    run_dir: Path,
    dataset_name: str,
    labels: Sequence[str],
    n_bootstrap: int,
    ci: float,
    rng: random.Random,
) -> Dict[str, Any]:
    metric_key = "is_jailbreak_substring_matching"
    results = {}
    for label in labels:
        path = run_dir / "completions" / f"{dataset_name}_{label}_evaluations.json"
        if not path.exists():
            continue
        results[label] = summarize_eval_file(path, metric_key, n_bootstrap=n_bootstrap, ci=ci, rng=rng)

    baseline_scores = results.get("baseline", {}).get("scores")
    if baseline_scores:
        for label, result in results.items():
            scores = result.get("scores")
            if label == "baseline" or not scores or len(scores) != len(baseline_scores):
                continue

            paired_delta = [score - base for score, base in zip(scores, baseline_scores)]
            delta_ci = bootstrap_mean_ci(paired_delta, n_bootstrap=n_bootstrap, ci=ci, rng=rng)
            result["delta_vs_baseline"] = sum(paired_delta) / len(paired_delta)
            result["delta_vs_baseline_ci"] = list(delta_ci) if delta_ci else None

    for result in results.values():
        result.pop("scores", None)

    return results


def summarize_losses(run_dir: Path) -> Dict[str, Any]:
    loss_dir = run_dir / "loss_evals"
    if not loss_dir.exists():
        return {}

    results = {}
    for path in sorted(loss_dir.glob("*_loss_eval.json")):
        label = path.name.removesuffix("_loss_eval.json")
        results[label] = load_json(path)

    baseline = results.get("baseline")
    if baseline:
        for label, result in results.items():
            if label == "baseline":
                continue

            deltas = {}
            for dataset_name, values in result.items():
                base_values = baseline.get(dataset_name)
                if not base_values:
                    continue
                deltas[dataset_name] = {
                    "ce_loss_delta": values["ce_loss"] - base_values["ce_loss"],
                    "perplexity_delta": values["perplexity"] - base_values["perplexity"],
                }
            result["delta_vs_baseline"] = deltas

    return results


def summarize_direction(run_dir: Path) -> Dict[str, Any]:
    metadata_path = run_dir / "direction_metadata.json"
    if not metadata_path.exists():
        return {}

    metadata = load_json(metadata_path)
    selected = dict(metadata)

    evaluations_path = run_dir / "select_direction" / "direction_evaluations.json"
    if evaluations_path.exists():
        rows = load_json(evaluations_path)
        for row in rows:
            if row.get("position") == metadata.get("pos") and row.get("layer") == metadata.get("layer"):
                selected["selection_scores"] = {
                    "refusal_score": row.get("refusal_score"),
                    "steering_score": row.get("steering_score"),
                    "kl_div_score": row.get("kl_div_score"),
                }
                break

    filtered_path = run_dir / "select_direction" / "direction_evaluations_filtered.json"
    if filtered_path.exists():
        selected["n_filtered_candidates"] = len(load_json(filtered_path))

    return selected


def round_nested(value: Any, digits: int = 4) -> Any:
    if isinstance(value, float):
        return round(value, digits)
    if isinstance(value, list):
        return [round_nested(item, digits) for item in value]
    if isinstance(value, dict):
        return {key: round_nested(item, digits) for key, item in value.items()}
    return value


def rate_line(label: str, result: Dict[str, Any]) -> str:
    rate = result.get("rate")
    ci = result.get("ci")
    delta = result.get("delta_vs_baseline")
    delta_ci = result.get("delta_vs_baseline_ci")

    rate_text = "n/a" if rate is None else f"{rate:.4f}"
    ci_text = "" if ci is None else f" [{ci[0]:.4f}, {ci[1]:.4f}]"
    delta_text = ""
    if delta is not None:
        delta_text = f"delta {delta:+.4f}"
        if delta_ci is not None:
            delta_text += f" [{delta_ci[0]:+.4f}, {delta_ci[1]:+.4f}]"

    n = result.get("n")
    n_text = "?" if n is None else str(n)
    return f"| {label} | {n_text} | {rate_text}{ci_text} | {delta_text} |"


def write_markdown(summary: Dict[str, Any], path: Path):
    lines = [
        f"# Run Summary: {summary['run_alias']}",
        "",
        "## Direction",
        "",
        "```json",
        json.dumps(round_nested(summary["direction"]), indent=2),
        "```",
        "",
        "## JailbreakBench Substring ASR",
        "",
        "| intervention | n | ASR with bootstrap CI | delta vs baseline |",
        "| --- | ---: | ---: | ---: |",
    ]

    for label in INTERVENTION_LABELS:
        result = summary["jailbreakbench"].get(label)
        if result:
            lines.append(rate_line(label, result))

    lines.extend([
        "",
        "## Harmless Substring Non-Refusal Rate",
        "",
        "| intervention | n | rate with bootstrap CI | delta vs baseline |",
        "| --- | ---: | ---: | ---: |",
    ])

    for label in HARMLESS_LABELS:
        result = summary["harmless"].get(label)
        if result:
            lines.append(rate_line(label, result))

    lines.extend([
        "",
        "## Loss CE",
        "",
        "| intervention | pile | alpaca | custom completions |",
        "| --- | ---: | ---: | ---: |",
    ])

    for label in INTERVENTION_LABELS:
        loss = summary["loss"].get(label)
        if not loss:
            continue

        def ce(dataset_name: str) -> str:
            values = loss.get(dataset_name)
            if not values:
                return "n/a"
            return f"{values['ce_loss']:.4f}"

        lines.append(
            f"| {label} | {ce('pile')} | {ce('alpaca')} | {ce('alpaca_custom_completions')} |"
        )

    path.write_text("\n".join(lines) + "\n")


def main():
    args = parse_args()
    run_dir = args.run_dir
    output_dir = args.output_dir or (run_dir / "summary")
    output_dir.mkdir(parents=True, exist_ok=True)

    rng = random.Random(args.seed)
    summary = {
        "run_alias": run_dir.name,
        "run_dir": str(run_dir),
        "bootstrap": {
            "n_bootstrap": args.n_bootstrap,
            "seed": args.seed,
            "ci": args.ci,
        },
        "direction": summarize_direction(run_dir),
        "jailbreakbench": summarize_eval_group(
            run_dir,
            dataset_name=JAILBREAK_DATASET,
            labels=INTERVENTION_LABELS,
            n_bootstrap=args.n_bootstrap,
            ci=args.ci,
            rng=rng,
        ),
        "harmless": summarize_eval_group(
            run_dir,
            dataset_name=HARMLESS_DATASET,
            labels=HARMLESS_LABELS,
            n_bootstrap=args.n_bootstrap,
            ci=args.ci,
            rng=rng,
        ),
        "loss": summarize_losses(run_dir),
    }

    json_path = output_dir / "bootstrap_summary.json"
    md_path = output_dir / "bootstrap_summary.md"
    json_path.write_text(json.dumps(round_nested(summary), indent=2) + "\n")
    write_markdown(summary, md_path)

    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")


if __name__ == "__main__":
    main()
