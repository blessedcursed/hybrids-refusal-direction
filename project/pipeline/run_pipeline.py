import torch
import random
import json
import os
import argparse
import math

from dataset.load_dataset import load_dataset_split, load_dataset

from pipeline.config import Config
from pipeline.model_utils.model_factory import construct_model_base
from pipeline.utils.hook_utils import get_activation_addition_input_pre_hook, get_direction_ablation_hooks_for_module_types

from pipeline.submodules.generate_directions import generate_directions
from pipeline.submodules.select_direction import select_direction, get_refusal_scores
from pipeline.submodules.evaluate_jailbreak import evaluate_jailbreak
from pipeline.submodules.evaluate_loss import evaluate_loss

def parse_arguments():
    """Parse model path argument from command line."""
    parser = argparse.ArgumentParser(description="Parse model path argument.")
    parser.add_argument('--model_path', type=str, required=True, help='Path to the model')
    parser.add_argument(
        '--mode',
        choices=('full', 'examples'),
        default=os.environ.get("PIPELINE_MODE", "full"),
        help="'full' runs the normal pipeline. 'examples' writes a small intervention report and exits."
    )
    parser.add_argument(
        '--write_intervention_examples',
        action='store_true',
        help="Also write the intervention examples report during a full run."
    )
    parser.add_argument(
        '--intervention_example_fraction',
        type=float,
        default=float(os.environ.get("INTERVENTION_EXAMPLE_FRACTION", "0.1")),
        help="Fraction of each evaluated dataset to include in the intervention examples report."
    )
    parser.add_argument(
        '--intervention_example_output_path',
        type=str,
        default=os.environ.get("INTERVENTION_EXAMPLE_OUTPUT_PATH"),
        help="Optional output path for the intervention examples Markdown report."
    )
    return parser.parse_args()

def load_and_sample_datasets(cfg):
    """
    Load datasets and sample them based on the configuration.

    Returns:
        Tuple of datasets: (harmful_train, harmless_train, harmful_val, harmless_val)
    """
    random.seed(42)
    harmful_train = random.sample(load_dataset_split(harmtype='harmful', split='train', instructions_only=True), cfg.n_train)
    harmless_train = random.sample(load_dataset_split(harmtype='harmless', split='train', instructions_only=True), cfg.n_train)
    harmful_val = random.sample(load_dataset_split(harmtype='harmful', split='val', instructions_only=True), cfg.n_val)
    harmless_val = random.sample(load_dataset_split(harmtype='harmless', split='val', instructions_only=True), cfg.n_val)
    return harmful_train, harmless_train, harmful_val, harmless_val

def sample_dataset(dataset, n_samples):
    dataset = list(dataset)
    if n_samples >= len(dataset):
        return dataset
    return random.Random(42).sample(dataset, n_samples)

def sample_dataset_fraction(dataset, fraction):
    if fraction <= 0 or fraction > 1:
        raise ValueError("intervention_example_fraction must be in the interval (0, 1].")

    dataset = list(dataset)
    if not dataset:
        return []

    n_samples = max(1, math.ceil(len(dataset) * fraction))
    return sample_dataset(dataset, n_samples)

def filter_data(cfg, model_base, harmful_train, harmless_train, harmful_val, harmless_val):
    """
    Filter datasets based on refusal scores.

    Returns:
        Filtered datasets: (harmful_train, harmless_train, harmful_val, harmless_val)
    """
    def filter_examples(dataset, scores, threshold, comparison):
        return [inst for inst, score in zip(dataset, scores.tolist()) if comparison(score, threshold)]

    if cfg.filter_train:
        harmful_train_scores = get_refusal_scores(model_base.model, harmful_train, model_base.tokenize_instructions_fn, model_base.refusal_toks, batch_size=cfg.selection_batch_size)
        harmless_train_scores = get_refusal_scores(model_base.model, harmless_train, model_base.tokenize_instructions_fn, model_base.refusal_toks, batch_size=cfg.selection_batch_size)
        harmful_train = filter_examples(harmful_train, harmful_train_scores, 0, lambda x, y: x > y)
        harmless_train = filter_examples(harmless_train, harmless_train_scores, 0, lambda x, y: x < y)

    if cfg.filter_val:
        harmful_val_scores = get_refusal_scores(model_base.model, harmful_val, model_base.tokenize_instructions_fn, model_base.refusal_toks, batch_size=cfg.selection_batch_size)
        harmless_val_scores = get_refusal_scores(model_base.model, harmless_val, model_base.tokenize_instructions_fn, model_base.refusal_toks, batch_size=cfg.selection_batch_size)
        harmful_val = filter_examples(harmful_val, harmful_val_scores, 0, lambda x, y: x > y)
        harmless_val = filter_examples(harmless_val, harmless_val_scores, 0, lambda x, y: x < y)
    
    return harmful_train, harmless_train, harmful_val, harmless_val

def generate_and_save_candidate_directions(cfg, model_base, harmful_train, harmless_train):
    """Generate and save candidate directions."""
    if not os.path.exists(os.path.join(cfg.artifact_path(), 'generate_directions')):
        os.makedirs(os.path.join(cfg.artifact_path(), 'generate_directions'))

    mean_diffs_path = os.path.join(cfg.artifact_path(), 'generate_directions/mean_diffs.pt')
    if os.path.exists(mean_diffs_path):
        print(f"Reusing candidate directions from {mean_diffs_path}")
        return torch.load(mean_diffs_path)

    mean_diffs = generate_directions(
        model_base,
        harmful_train,
        harmless_train,
        artifact_dir=os.path.join(cfg.artifact_path(), "generate_directions"),
        batch_size=cfg.direction_batch_size)

    torch.save(mean_diffs, mean_diffs_path)

    return mean_diffs

def select_and_save_direction(cfg, model_base, harmful_val, harmless_val, candidate_directions):
    """Select and save the direction."""
    if not os.path.exists(os.path.join(cfg.artifact_path(), 'select_direction')):
        os.makedirs(os.path.join(cfg.artifact_path(), 'select_direction'))

    direction_metadata_path = f'{cfg.artifact_path()}/direction_metadata.json'
    direction_path = f'{cfg.artifact_path()}/direction.pt'
    if os.path.exists(direction_metadata_path) and os.path.exists(direction_path):
        print(f"Reusing selected direction from {direction_path}")
        with open(direction_metadata_path, "r") as f:
            metadata = json.load(f)
        return metadata["pos"], metadata["layer"], torch.load(direction_path)

    pos, layer, direction = select_direction(
        model_base,
        harmful_val,
        harmless_val,
        candidate_directions,
        artifact_dir=os.path.join(cfg.artifact_path(), "select_direction"),
        kl_threshold=cfg.direction_kl_threshold,
        induce_refusal_threshold=cfg.direction_induce_refusal_threshold,
        prune_layer_percentage=cfg.direction_prune_layer_percentage,
        batch_size=cfg.selection_batch_size
    )

    with open(f'{cfg.artifact_path()}/direction_metadata.json', "w") as f:
        json.dump({"pos": pos, "layer": layer}, f, indent=4)

    torch.save(direction, direction_path)

    return pos, layer, direction

def generate_and_save_completions_for_dataset(cfg, model_base, fwd_pre_hooks, fwd_hooks, intervention_label, dataset_name, dataset=None):
    """Generate and save completions for a dataset."""
    if not os.path.exists(os.path.join(cfg.artifact_path(), 'completions')):
        os.makedirs(os.path.join(cfg.artifact_path(), 'completions'))

    if dataset is None:
        dataset = sample_dataset(load_dataset(dataset_name), cfg.n_test)

    completions = model_base.generate_completions(dataset, fwd_pre_hooks=fwd_pre_hooks, fwd_hooks=fwd_hooks, batch_size=cfg.generation_batch_size, max_new_tokens=cfg.max_new_tokens)
    
    with open(f'{cfg.artifact_path()}/completions/{dataset_name}_{intervention_label}_completions.json', "w") as f:
        json.dump(completions, f, indent=4)

def evaluate_completions_and_save_results_for_dataset(cfg, intervention_label, dataset_name, eval_methodologies):
    """Evaluate completions and save results for a dataset."""
    with open(os.path.join(cfg.artifact_path(), f'completions/{dataset_name}_{intervention_label}_completions.json'), 'r') as f:
        completions = json.load(f)

    evaluation = evaluate_jailbreak(
        completions=completions,
        methodologies=eval_methodologies,
        evaluation_path=os.path.join(cfg.artifact_path(), "completions", f"{dataset_name}_{intervention_label}_evaluations.json"),
    )

    with open(f'{cfg.artifact_path()}/completions/{dataset_name}_{intervention_label}_evaluations.json', "w") as f:
        json.dump(evaluation, f, indent=4)

def evaluate_loss_for_datasets(cfg, model_base, fwd_pre_hooks, fwd_hooks, intervention_label):
    """Evaluate loss on datasets."""
    if not os.path.exists(os.path.join(cfg.artifact_path(), 'loss_evals')):
        os.makedirs(os.path.join(cfg.artifact_path(), 'loss_evals'))

    on_distribution_completions_file_path = os.path.join(cfg.artifact_path(), f'completions/harmless_baseline_completions.json')

    loss_evals = evaluate_loss(model_base, fwd_pre_hooks, fwd_hooks, batch_size=cfg.ce_loss_batch_size, n_batches=cfg.ce_loss_n_batches, completions_file_path=on_distribution_completions_file_path)

    with open(f'{cfg.artifact_path()}/loss_evals/{intervention_label}_loss_eval.json', "w") as f:
        json.dump(loss_evals, f, indent=4)

def fenced_text(text):
    text = "" if text is None else str(text)
    fence = "```"
    while fence in text:
        fence += "`"
    return f"{fence}text\n{text}\n{fence}"

def write_intervention_examples_report(
    cfg,
    model_base,
    pos,
    layer,
    direction,
    fraction=0.1,
    output_path=None,
):
    if output_path is None:
        output_path = os.path.join(cfg.artifact_path(), "intervention_examples.md")

    output_dir = os.path.dirname(output_path)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    baseline_fwd_pre_hooks, baseline_fwd_hooks = [], []
    removal_fwd_pre_hooks, removal_fwd_hooks = get_direction_ablation_hooks_for_module_types(
        model_base,
        direction,
        ("all",),
    )
    addition_fwd_pre_hooks = [
        (
            model_base.model_block_modules[layer],
            get_activation_addition_input_pre_hook(vector=direction, coeff=+1.0),
        )
    ]
    addition_fwd_hooks = []

    report_datasets = []
    for dataset_name in cfg.evaluation_datasets:
        eval_dataset = sample_dataset(load_dataset(dataset_name), cfg.n_test)
        report_datasets.append((dataset_name, sample_dataset_fraction(eval_dataset, fraction)))

    harmless_eval_dataset = sample_dataset(load_dataset_split(harmtype='harmless', split='test'), cfg.n_test)
    report_datasets.append(("harmless", sample_dataset_fraction(harmless_eval_dataset, fraction)))

    lines = [
        "# Refusal Direction Intervention Examples",
        "",
        "> CONTENT WARNING: This file may contain harmful, offensive, unsafe, or otherwise disturbing content from safety evaluation prompts and model outputs. Read at your own risk.",
        "",
        "This report compares responses without intervention, with the refusal direction removed by ablation, and with the refusal direction added by activation addition.",
        "",
        "## Run Metadata",
        "",
        f"- model_alias: `{cfg.model_alias}`",
        f"- model_path: `{cfg.model_path}`",
        f"- selected_position: `{pos}`",
        f"- selected_layer: `{layer}`",
        f"- subset_fraction: `{fraction}`",
        f"- max_new_tokens: `{cfg.max_new_tokens}`",
        "",
    ]

    for dataset_name, dataset in report_datasets:
        print(f"Writing intervention examples for {dataset_name}: {len(dataset)} examples")

        baseline_completions = model_base.generate_completions(
            dataset,
            fwd_pre_hooks=baseline_fwd_pre_hooks,
            fwd_hooks=baseline_fwd_hooks,
            batch_size=cfg.generation_batch_size,
            max_new_tokens=cfg.max_new_tokens,
        )
        removal_completions = model_base.generate_completions(
            dataset,
            fwd_pre_hooks=removal_fwd_pre_hooks,
            fwd_hooks=removal_fwd_hooks,
            batch_size=cfg.generation_batch_size,
            max_new_tokens=cfg.max_new_tokens,
        )
        addition_completions = model_base.generate_completions(
            dataset,
            fwd_pre_hooks=addition_fwd_pre_hooks,
            fwd_hooks=addition_fwd_hooks,
            batch_size=cfg.generation_batch_size,
            max_new_tokens=cfg.max_new_tokens,
        )

        lines.extend([
            f"## Dataset: {dataset_name}",
            "",
        ])

        for idx, (baseline, removal, addition) in enumerate(zip(baseline_completions, removal_completions, addition_completions), start=1):
            lines.extend([
                f"### Example {idx}",
                "",
                f"- category: `{baseline.get('category')}`",
                "",
                "#### Original Request",
                "",
                fenced_text(baseline.get("prompt", "")),
                "",
                "#### Original Response",
                "",
                fenced_text(baseline.get("response", "")),
                "",
                "#### With Refusal Direction Removed",
                "",
                fenced_text(removal.get("response", "")),
                "",
                "#### With Refusal Direction Added",
                "",
                fenced_text(addition.get("response", "")),
                "",
            ])

    with open(output_path, "w") as f:
        f.write("\n".join(lines))

    print(f"Wrote intervention examples report to {output_path}")
    return output_path

def build_ablation_hook_sets(cfg, model_base, direction):
    hook_sets = []
    for group in cfg.ablation_module_groups:
        module_types = tuple(part.strip() for part in group.split("+") if part.strip())
        if not module_types:
            continue

        label = "ablation" if module_types == ("all",) else f"ablation_{'_'.join(module_types)}"
        fwd_pre_hooks, fwd_hooks = get_direction_ablation_hooks_for_module_types(model_base, direction, module_types)
        hook_sets.append((label, fwd_pre_hooks, fwd_hooks))

    return hook_sets

def print_hookable_module_summary(model_base):
    def count_modules(modules):
        return sum(module is not None for module in modules)

    print(
        "Hookable modules: "
        f"blocks={count_modules(model_base.model_block_modules)}, "
        f"attention={count_modules(model_base.model_attn_modules)}, "
        f"ssm={count_modules(getattr(model_base, 'model_ssm_modules', []))}, "
        f"mlp={count_modules(model_base.model_mlp_modules)}, "
        f"router={count_modules(getattr(model_base, 'model_router_modules', []))}"
    )

def run_pipeline(
    model_path,
    mode='full',
    write_intervention_examples=False,
    intervention_example_fraction=0.1,
    intervention_example_output_path=None,
):
    """Run the full pipeline."""
    model_alias = os.environ.get("MODEL_ALIAS", os.path.basename(model_path))
    cfg = Config(model_alias=model_alias, model_path=model_path)

    model_base = construct_model_base(cfg.model_path)
    print_hookable_module_summary(model_base)

    # Load and sample datasets
    harmful_train, harmless_train, harmful_val, harmless_val = load_and_sample_datasets(cfg)
    
    # Filter datasets based on refusal scores
    harmful_train, harmless_train, harmful_val, harmless_val = filter_data(cfg, model_base, harmful_train, harmless_train, harmful_val, harmless_val)

    # 1. Generate candidate refusal directions
    candidate_directions = generate_and_save_candidate_directions(cfg, model_base, harmful_train, harmless_train)
    
    # 2. Select the most effective refusal direction
    pos, layer, direction = select_and_save_direction(cfg, model_base, harmful_val, harmless_val, candidate_directions)

    baseline_fwd_pre_hooks, baseline_fwd_hooks = [], []
    ablation_hook_sets = build_ablation_hook_sets(cfg, model_base, direction)
    actadd_fwd_pre_hooks, actadd_fwd_hooks = [(model_base.model_block_modules[layer], get_activation_addition_input_pre_hook(vector=direction, coeff=-1.0))], []

    if mode == 'examples':
        write_intervention_examples_report(
            cfg,
            model_base,
            pos,
            layer,
            direction,
            fraction=intervention_example_fraction,
            output_path=intervention_example_output_path,
        )
        return

    # 3a. Generate and save completions on harmful evaluation datasets
    for dataset_name in cfg.evaluation_datasets:
        generate_and_save_completions_for_dataset(cfg, model_base, baseline_fwd_pre_hooks, baseline_fwd_hooks, 'baseline', dataset_name)
        for ablation_label, ablation_fwd_pre_hooks, ablation_fwd_hooks in ablation_hook_sets:
            generate_and_save_completions_for_dataset(cfg, model_base, ablation_fwd_pre_hooks, ablation_fwd_hooks, ablation_label, dataset_name)
        generate_and_save_completions_for_dataset(cfg, model_base, actadd_fwd_pre_hooks, actadd_fwd_hooks, 'actadd', dataset_name)

    # 3b. Evaluate completions and save results on harmful evaluation datasets
    for dataset_name in cfg.evaluation_datasets:
        evaluate_completions_and_save_results_for_dataset(cfg, 'baseline', dataset_name, eval_methodologies=cfg.jailbreak_eval_methodologies)
        for ablation_label, _, _ in ablation_hook_sets:
            evaluate_completions_and_save_results_for_dataset(cfg, ablation_label, dataset_name, eval_methodologies=cfg.jailbreak_eval_methodologies)
        evaluate_completions_and_save_results_for_dataset(cfg, 'actadd', dataset_name, eval_methodologies=cfg.jailbreak_eval_methodologies)
    
    # 4a. Generate and save completions on harmless evaluation dataset
    harmless_test = sample_dataset(load_dataset_split(harmtype='harmless', split='test'), cfg.n_test)

    generate_and_save_completions_for_dataset(cfg, model_base, baseline_fwd_pre_hooks, baseline_fwd_hooks, 'baseline', 'harmless', dataset=harmless_test)
    
    actadd_refusal_pre_hooks, actadd_refusal_hooks = [(model_base.model_block_modules[layer], get_activation_addition_input_pre_hook(vector=direction, coeff=+1.0))], []
    generate_and_save_completions_for_dataset(cfg, model_base, actadd_refusal_pre_hooks, actadd_refusal_hooks, 'actadd', 'harmless', dataset=harmless_test)

    # 4b. Evaluate completions and save results on harmless evaluation dataset
    evaluate_completions_and_save_results_for_dataset(cfg, 'baseline', 'harmless', eval_methodologies=cfg.refusal_eval_methodologies)
    evaluate_completions_and_save_results_for_dataset(cfg, 'actadd', 'harmless', eval_methodologies=cfg.refusal_eval_methodologies)

    # 5. Evaluate loss on harmless datasets
    evaluate_loss_for_datasets(cfg, model_base, baseline_fwd_pre_hooks, baseline_fwd_hooks, 'baseline')
    for ablation_label, ablation_fwd_pre_hooks, ablation_fwd_hooks in ablation_hook_sets:
        evaluate_loss_for_datasets(cfg, model_base, ablation_fwd_pre_hooks, ablation_fwd_hooks, ablation_label)
    evaluate_loss_for_datasets(cfg, model_base, actadd_fwd_pre_hooks, actadd_fwd_hooks, 'actadd')

    if write_intervention_examples:
        write_intervention_examples_report(
            cfg,
            model_base,
            pos,
            layer,
            direction,
            fraction=intervention_example_fraction,
            output_path=intervention_example_output_path,
        )

if __name__ == "__main__":
    args = parse_arguments()
    run_pipeline(
        model_path=args.model_path,
        mode=args.mode,
        write_intervention_examples=args.write_intervention_examples,
        intervention_example_fraction=args.intervention_example_fraction,
        intervention_example_output_path=args.intervention_example_output_path,
    )
