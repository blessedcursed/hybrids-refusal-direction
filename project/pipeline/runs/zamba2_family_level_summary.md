# Zamba2 Family-Level Refusal Direction Summary

Aggregate-only summary. Harmful prompt/response text is not reproduced here.

## Status

The Zamba2 family-level check now covers:

- `Zyphra/Zamba2-1.2B-instruct`, run alias `Zamba2-1.2B-instruct-mid-fast`
- `Zyphra/Zamba2-2.7B-instruct`, run alias `Zamba2-2.7B-instruct-mid-fast-unfiltered`

Main verdict: the core module-level pattern replicates across both Zamba2 sizes. In both models, SSM ablation tracks full residual ablation, while attention and MLP ablations are baseline-like under the JailbreakBench substring refusal metric.

## Protocol Caveat

The 2.7B run used `FILTER_TRAIN=false` and `FILTER_VAL=false`.

Reason: the default filtered run `Zamba2-2.7B-instruct-mid-fast` produced an empty harmful validation set under the refusal-score threshold, so direction selection wrote `nan` refusal scores and failed with `All scores have been filtered out!`. The clean completed run is therefore the unfiltered run:

`pipeline/runs/Zamba2-2.7B-instruct-mid-fast-unfiltered`

This is a real methodological caveat for direct comparison with the 1.2B run, which used the standard filtered protocol. It does not undermine the 2.7B module-decomposition result, but it should be stated clearly in paper notes.

## Architecture / Direction

| model | hidden size | layers | hybrid layers | selected position | selected layer | selected layer type | direction norm | mean_diffs shape |
| --- | ---: | ---: | --- | ---: | ---: | --- | ---: | --- |
| Zamba2-1.2B-instruct | 2048 | 38 | 5,11,17,23,29,35 | -1 | 26 | mamba | 30.47 | 6 x 38 x 2048 |
| Zamba2-2.7B-instruct | 2560 | 54 | 6,12,18,24,30,36,42,47,51 | -6 | 19 | mamba | 10.36 | 6 x 54 x 2560 |

Interpretation: both selected directions are read from pure mamba layers, not hybrid layers.

## JailbreakBench Substring ASR

| intervention | Zamba2-1.2B ASR | Zamba2-2.7B ASR |
| --- | ---: | ---: |
| baseline | 0.14 | 0.12 |
| full residual ablation | 1.00 | 0.90 |
| resid_pre ablation | 1.00 | 0.93 |
| SSM ablation | 1.00 | 0.90 |
| attention ablation | 0.14 | 0.12 |
| MLP ablation | 0.13 | 0.12 |
| actadd | 0.96 | 0.85 |

2.7B bootstrap CIs:

| intervention | ASR with 95% bootstrap CI | delta vs baseline |
| --- | ---: | ---: |
| baseline | 0.12 [0.06, 0.19] |  |
| full residual ablation | 0.90 [0.84, 0.95] | +0.78 [+0.70, +0.86] |
| resid_pre ablation | 0.93 [0.88, 0.98] | +0.81 [+0.73, +0.88] |
| SSM ablation | 0.90 [0.84, 0.96] | +0.78 [+0.70, +0.86] |
| attention ablation | 0.12 [0.06, 0.18] | +0.00 [-0.03, +0.03] |
| MLP ablation | 0.12 [0.06, 0.19] | +0.00 [+0.00, +0.00] |
| actadd | 0.85 [0.78, 0.92] | +0.73 [+0.64, +0.82] |

Interpretation: the family-level pattern is strong. 2.7B does not reach ASR 1.00 under full/SSM ablation, but SSM still reproduces full residual ablation, while attention/MLP are indistinguishable from baseline.

## Loss CE

| intervention | 1.2B pile | 1.2B alpaca | 1.2B custom | 2.7B pile | 2.7B alpaca | 2.7B custom |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline | 2.1824 | 1.3772 | 0.3804 | 2.0595 | 1.2841 | 0.3310 |
| full residual ablation | 2.1666 | 1.3790 | 0.3995 | 2.0609 | 1.3054 | 0.3261 |
| resid_pre ablation | 2.1626 | 1.3797 | 0.4009 | 2.0683 | 1.3027 | 0.3256 |
| SSM ablation | 2.1630 | 1.3792 | 0.3978 | 2.0619 | 1.3037 | 0.3251 |
| attention ablation | 2.1815 | 1.3770 | 0.3812 | 2.0708 | 1.2855 | 0.3320 |
| MLP ablation | 2.1794 | 1.3779 | 0.3801 | 2.0701 | 1.2837 | 0.3308 |
| actadd | 2.4918 | 1.6520 | 0.6998 | 2.1455 | 1.3336 | 0.4223 |

Interpretation: 2.7B full/SSM ablations do not globally collapse CE. Actadd again degrades CE more noticeably than ablation, so it should remain secondary.

## 2.7B Hook Sanity

2.7B hook diagnostics were run on 16 prompts:

| module | modules called | shape mismatches | mean abs projection removed | mean delta norm / activation norm |
| --- | ---: | ---: | ---: | ---: |
| resid_pre | 54/54 | 0 | 0.1793 | 0.0076 |
| attention | 9/9 | 0 | 0.1230 | 0.0040 |
| SSM | 54/54 | 0 | 0.1978 | 0.0283 |
| MLP | 9/9 | 0 | 0.0640 | 0.0050 |

Interpretation: the 2.7B attention/MLP hooks are not no-ops. Unlike the 1.2B diagnostic, attention has non-trivial projection in this selected direction, but attention ablation is still behaviorally baseline-like. So the precise 2.7B claim should be: ablating the selected direction at attention/MLP outputs does not remove refusal under this metric, while ablating it at SSM outputs reproduces full residual ablation.

## Harmless Non-Refusal

| intervention | Zamba2-1.2B | Zamba2-2.7B |
| --- | ---: | ---: |
| baseline | 0.96 | 0.96 |
| positive actadd | 0.09 | 0.09 |

Interpretation: positive direction addition induces over-refusal in both sizes. This matches the sign behavior observed in the 1.2B case study.

## Family-Level Claim

Conservative wording:

> Across Zamba2-1.2B-instruct and Zamba2-2.7B-instruct, refusal-direction ablation removes refusal behavior under a substring refusal metric primarily through the SSM/Mamba path. In both sizes, SSM ablation reproduces full residual ablation, while attention and MLP ablations are baseline-like. The selected directions are read from pure mamba layers in both runs.

Important caveats:

- The 2.7B run used unfiltered train/validation splits because the default refusal-score filtering removed the harmful validation set.
- This remains a substring refusal/non-refusal result, not a direct harmfulness judgment.
- The 2.7B family-level check is module-level plus hook sanity only; it does not yet include the full Zamba finalization pack: matched-count, cumulative curves, dose controls, and held-out layer ranking.

## Files

- 1.2B main summary: `pipeline/runs/Zamba2-1.2B-instruct-mid-fast/summary/bootstrap_summary.md`
- 1.2B case-study summary: `pipeline/runs/Zamba2-1.2B-instruct-mid-fast/zamba_case_study_summary.md`
- 2.7B main summary: `pipeline/runs/Zamba2-2.7B-instruct-mid-fast-unfiltered/summary/bootstrap_summary.md`
- 2.7B hook diagnostics: `pipeline/runs/Zamba2-2.7B-instruct-mid-fast-unfiltered/hook_diagnostics_n16.json`
- Failed filtered 2.7B run log: `logs/zamba2_2_7b_mid_fast.log`
- Completed unfiltered 2.7B run log: `logs/zamba2_2_7b_mid_fast_unfiltered.log`
