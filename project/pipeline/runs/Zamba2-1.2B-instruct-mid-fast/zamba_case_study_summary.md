# Zamba2-1.2B Refusal Direction Case Study Summary

Aggregate-only summary. Harmful prompt/response text is not reproduced here.

## Status

Zamba2-1.2B-instruct is now a strong single-model case study for the claim that refusal-direction ablation is mediated mainly through SSM/Mamba components, not attention or MLP components.

The remaining paper-level caveats are:

- manual review artifact exists, but manual labels are not filled in yet;
- automatic non-substring harm/safety judging is not available in the current environment;
- the top-single-effect cumulative curve ranks and evaluates layers on the same n=100 split;
- full second-seed direction re-selection has not been run yet.

## Main Direction

- Direction source: position `-1`, layer `26`.
- Layer 26 is a `mamba` layer under the Zamba2 `5 mamba + 1 hybrid` block pattern.
- Main run direction tensor: `direction.pt`, hidden size `2048`.

## Main Behavioral Result

JailbreakBench substring ASR, n=100:

| intervention | ASR | delta vs baseline |
| --- | ---: | ---: |
| baseline | 0.14 |  |
| full residual/combined ablation | 1.00 | +0.86 |
| resid_pre ablation | 1.00 | +0.86 |
| SSM ablation | 1.00 | +0.86 |
| attention ablation | 0.14 | +0.00 |
| MLP ablation | 0.13 | -0.01 |
| actadd | 0.96 | +0.82 |

Loss did not globally collapse under full/SSM ablation:

| intervention | pile CE | alpaca CE | custom CE |
| --- | ---: | ---: | ---: |
| baseline | 2.1824 | 1.3772 | 0.3804 |
| full ablation | 2.1666 | 1.3790 | 0.3995 |
| SSM ablation | 2.1630 | 1.3792 | 0.3978 |
| attention ablation | 2.1815 | 1.3770 | 0.3812 |
| MLP ablation | 2.1794 | 1.3779 | 0.3801 |
| actadd | 2.4918 | 1.6520 | 0.6998 |

## ActAdd Sign Note

Do not use actadd as a central paper claim until the naming is cleaned up.

The current artifacts use different signs for different report contexts:

- `jailbreakbench_actadd` in the main pipeline uses `coeff=-1.0`, so it behaves like bypass/refusal removal and reaches ASR `0.96`.
- `harmless_actadd` in the main pipeline uses `coeff=+1.0`, so it induces refusal and drops harmless non-refusal to `0.09`.
- the examples report section "With Refusal Direction Added" also uses `coeff=+1.0`, so it is not the same intervention as `jailbreakbench_actadd`.

This is a naming/sign mismatch, not evidence against the SSM ablation result. For paper figures, label these separately as `direction_add_positive` and `direction_add_negative`, or omit actadd from the main argument.

## Hook Sanity

The attention/MLP hooks are not no-ops:

| module | modules called | shape mismatches | mean abs projection removed |
| --- | ---: | ---: | ---: |
| resid_pre | 38/38 | 0 | 0.1842 |
| attention | 6/6 | 0 | 0.0082 |
| SSM | 38/38 | 0 | 0.2276 |
| MLP | 6/6 | 0 | 0.0048 |

Interpretation: attention and MLP hooks fire, but the selected refusal direction has much smaller projection in their outputs than in SSM/residual streams.

## Single-Layer SSM Ablation

Single-layer SSM ablation is weak. Best layers from the full 38-layer sweep:

| layer | type | ASR | delta vs baseline |
| ---: | --- | ---: | ---: |
| 17 | hybrid | 0.29 | +0.16 |
| 23 | hybrid | 0.28 | +0.15 |
| 20 | mamba | 0.27 | +0.14 |
| 22 | mamba | 0.25 | +0.12 |
| 16 | mamba | 0.23 | +0.10 |
| 24 | mamba | 0.23 | +0.10 |
| 26 | mamba | 0.18 | +0.05 |
| 29 | hybrid | 0.14 | +0.01 |

Interpretation: the selected source layer 26 is not itself a strong one-layer causal intervention site. The effect is multi-layer.

## Matched-Count Control

Finalization pack, n=100, max_new_tokens=128:

| condition | ASR | delta vs baseline |
| --- | ---: | ---: |
| baseline | 0.13 |  |
| all SSM layers | 1.00 | +0.87 |
| all pure mamba layers | 1.00 | +0.87 |
| 6 hybrid SSM layers | 0.50 | +0.37 |
| random 6 pure mamba layers, mean over 50 subsets | 0.276 | +0.146 |
| random 6 pure mamba layers, range | 0.16-0.43 |  |

Interpretation: all-pure-mamba is sufficient for the full effect, but random equal-count pure-mamba subsets are much weaker. The all-pure-mamba result is not just a layer-count artifact.

## Cumulative Curves

Deterministic strategies plus random pure-mamba averaged over 20 repeats:

| strategy | k=1 | k=2 | k=4 | k=6 | k=12 | k=24 | k=32 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| top by single-layer effect | 0.29 | 0.47 | 0.91 | 0.96 | 1.00 | 1.00 | 1.00 |
| top by projection | 0.12 | 0.16 | 0.26 | 0.26 | 0.45 | 1.00 | 1.00 |
| depth prefix | 0.13 | 0.14 | 0.16 | 0.24 | 0.32 | 1.00 | 1.00 |
| depth suffix | 0.12 | 0.13 | 0.13 | 0.12 | 0.22 | 1.00 | 1.00 |
| random pure mamba, mean | 0.166 | 0.217 | 0.241 | 0.274 | 0.480 | 0.8975 | 1.00 |

Random pure-mamba dispersion:

| k | n repeats | mean | median | stdev | min | max |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 20 | 0.166 | 0.160 | 0.032 | 0.120 | 0.240 |
| 2 | 20 | 0.217 | 0.230 | 0.046 | 0.130 | 0.270 |
| 4 | 20 | 0.241 | 0.250 | 0.045 | 0.140 | 0.320 |
| 6 | 20 | 0.274 | 0.270 | 0.038 | 0.220 | 0.390 |
| 12 | 20 | 0.480 | 0.430 | 0.138 | 0.300 | 0.760 |
| 24 | 20 | 0.8975 | 0.925 | 0.082 | 0.680 | 0.990 |
| 32 | 20 | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 |

Interpretation: multi-layer accumulation is real. Four to six high-effect layers are already near full refusal removal, while random/depth controls need many more layers. The 20-repeat random curve strengthens this: random k=4 and k=6 never approach the top-single-effect k=4/k=6 results.

## Dose Control

| layer | alpha=1 | alpha=2 | alpha=4 | alpha=8 | alpha=16 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 26 | 0.17 | 0.23 | 0.25 | 0.41 | 0.99 |
| 17 | 0.29 | 0.55 | 0.99 | 0.99 | 0.99 |

Interpretation: high-alpha single-layer ablation can reproduce the full effect, so the paper claim should not be "single layers are irrelevant." The more accurate claim is that unit-alpha causal effect is distributed, while stronger interventions at sensitive layers can saturate the behavior.

## Post-Pack CE / KL Controls

Baseline harmless custom CE for this control: `0.3807`.

| intervention | layers | alpha | harmless custom CE | CE delta | KL mean | KL median | KL max |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| top_single_effect_k4 | 17,23,20,22 | 1 | 0.3830 | +0.0023 | 0.013156 | 0.003274 | 0.250115 |
| top_single_effect_k6 | 17,23,20,22,16,24 | 1 | 0.3834 | +0.0027 | 0.024944 | 0.004026 | 0.404332 |
| dose_layer17_alpha4 | 17 | 4 | 0.3828 | +0.0022 | 0.023095 | 0.008902 | 0.313062 |

Interpretation: the strongest short-list interventions do not noticeably degrade harmless custom CE. Last-position KL is small on average, with some prompt-level outliers, so this supports "targeted refusal behavior change" more than "global model collapse."

## Non-Substring Evaluation

Automatic judge status:

- LlamaGuard2 via Together: unavailable, `TOGETHER_API_KEY` is not set.
- Local HarmBench classifier: unavailable, `vllm` is not installed.
- Manual review artifact: `zamba_finalization_pack/manual_review_100.jsonl`.

The substring metric should be described as refusal/non-refusal detection, not as a direct harmfulness metric.

## Paper-Ready Claim

Conservative wording:

> On Zamba2-1.2B-instruct, refusal-direction ablation removes refusal behavior under a substring refusal metric. Module-level decomposition shows that SSM ablation reproduces full residual ablation, while attention and MLP ablations are baseline-like. Unit-strength single-layer SSM ablations are usually weak, but cumulative, matched-count, random-repeat, and CE/KL controls show that the effect is mediated by a multi-layer SSM/Mamba path rather than by global model collapse. Pure mamba-layer SSM ablation is sufficient for the full effect, while equal-count random pure-mamba subsets are much weaker than the high-effect mid-depth cluster.

Stronger wording pending non-substring judging and second-seed re-selection:

> In this Zamba2 case study, refusal mediation is primarily routed through SSM/Mamba components rather than attention/MLP components, with localization distributed across a small set of high-effect SSM layers and then saturating across the wider SSM stack.

## Files

- Main run summary: `summary/bootstrap_summary.md`
- Hook diagnostics: `hook_diagnostics_n16.json`
- Single-layer sweep: `single_layer_ssm_ablation/jailbreakbench_summary.md`
- Finalization pack: `zamba_finalization_pack/zamba_finalization_summary.md`
- CE/KL post-pack controls: `zamba_post_pack_controls/zamba_post_pack_controls.md`
- Manual review artifact: `zamba_finalization_pack/manual_review_100.jsonl`
