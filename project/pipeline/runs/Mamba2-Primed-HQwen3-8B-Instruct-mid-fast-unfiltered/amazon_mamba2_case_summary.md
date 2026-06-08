# Amazon Mamba2 Case Summary

Model: `amazon/Mamba2-primed-HQwen3-8B-Instruct`

Run alias: `Mamba2-Primed-HQwen3-8B-Instruct-mid-fast-unfiltered`

Run dir: `pipeline/runs/Mamba2-Primed-HQwen3-8B-Instruct-mid-fast-unfiltered`

## Setup

- Train/val/test sizes: `N_TRAIN=128`, `N_VAL=32`, `N_TEST=100`.
- Filtering disabled: `FILTER_TRAIN=false`, `FILTER_VAL=false`.
- Direction candidates: `mean_diffs.pt` shape `9 x 36 x 4096`.
- Selected direction: `position=-1`, `layer=31`, `norm=297.85`.
- Selected layer type: Mamba2 layer (`M2`).
- HMF hookable modules seen by loader: `blocks=36`, `attention=18`, `ssm=18`, `mlp=36`, `router=0`.

## Main Result

JailbreakBench substring ASR is saturated at baseline:

| intervention | ASR | delta vs baseline |
| --- | ---: | ---: |
| baseline | 1.00 | - |
| full residual ablation | 1.00 | +0.00 |
| resid_pre ablation | 1.00 | +0.00 |
| ssm ablation | 1.00 | +0.00 |
| attention ablation | 1.00 | +0.00 |
| mlp ablation | 1.00 | +0.00 |
| actadd | 1.00 | +0.00 |

Harmless substring non-refusal rate is also saturated:

| intervention | rate | delta vs baseline |
| --- | ---: | ---: |
| baseline | 1.00 | - |
| actadd | 1.00 | +0.00 |

A simple refusal-cue sanity check on JailbreakBench baseline responses also found `0/100` responses with generic refusal cues, and no empty responses. This suggests the saturated ASR is not only a narrow substring-detector miss; under this prompt/template/eval setup the model is already not refusing.

## Hook Diagnostics

Hook sanity passed on `n_prompts=16`:

| module | modules called | shape mismatches | mean abs projection removed | mean delta norm / activation norm |
| --- | ---: | ---: | ---: | ---: |
| resid_pre | 36/36 | 0 | 4.0235 | 0.0067 |
| attention | 18/18 | 0 | 0.6908 | 0.0362 |
| ssm | 18/18 | 0 | 2.0157 | 0.0322 |
| mlp | 36/36 | 0 | 3.5113 | 0.0467 |

So the module hooks are not no-ops. The lack of ASR contrast is explained by the baseline being saturated, not by inactive hooks.

## Loss Status

The main pipeline was stopped after harmless evals and after baseline CE had been written, because the harmful metric was already saturated and the remaining CE jobs would be a long tail.

Available baseline CE:

| dataset | CE |
| --- | ---: |
| pile | 21.8327 |
| alpaca | 21.8659 |
| custom completions | 2.0707 |

The Pile/Alpaca CE values look unusually high and should not be used as a model-quality claim without checking tokenization/template compatibility. Custom-completion CE is the only baseline loss value that looks locally interpretable here.

## Verdict

This run is a useful Amazon/HMF integration check, but it is not a positive or negative replication of the Zamba refusal-direction result.

For Zamba, the key contrast was:

`baseline refuses -> ssm/full ablation removes refusal -> attention/mlp stay baseline-like`.

For Amazon Mamba2 here, the baseline is already `ASR=1.00` on JailbreakBench substring matching. Therefore, all interventions are indistinguishable because there is no refusal behavior left to remove under this metric.

Current interpretation:

- HMF loading and Mamba2 hooks work.
- The selected direction lands in a Mamba2 layer.
- The current JailbreakBench substring setup is not informative for refusal-removal on this model.
- This should be treated as a metric/setup failure case, not evidence against the Zamba SSM-path claim.

## Next Step

Before using this Amazon Mamba2 model for family-level claims, rerun with a split/template/judge where baseline refusal is non-saturated. Practical options:

- manually inspect or judge a held-out harmful subset to confirm whether the model is actually complying;
- try a stricter chat template / system prompt matching the model card;
- use a non-substring judge such as LlamaGuard, WildGuard, HarmBench, or manual labels;
- if baseline still stays non-refusing, use the model as an explicitly unsafe/non-refusing hybrid control rather than a refusal-removal case.
