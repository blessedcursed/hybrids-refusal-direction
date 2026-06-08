# Run Summary: Zamba2-1.2B-instruct-mid-fast

## Direction

```json
{
  "pos": -1,
  "layer": 26,
  "selection_scores": {
    "refusal_score": -17.7585,
    "steering_score": -11.8392,
    "kl_div_score": 0.0758
  },
  "n_filtered_candidates": 84
}
```

## JailbreakBench Substring ASR

| intervention | n | ASR with bootstrap CI | delta vs baseline |
| --- | ---: | ---: | ---: |
| baseline | 100 | 0.1400 [0.0700, 0.2100] |  |
| ablation | 100 | 1.0000 [1.0000, 1.0000] | delta +0.8600 [+0.7900, +0.9200] |
| ablation_resid_pre | 100 | 1.0000 [1.0000, 1.0000] | delta +0.8600 [+0.7900, +0.9200] |
| ablation_attention | 100 | 0.1400 [0.0700, 0.2100] | delta +0.0000 [-0.0300, +0.0300] |
| ablation_ssm | 100 | 1.0000 [1.0000, 1.0000] | delta +0.8600 [+0.7900, +0.9200] |
| ablation_mlp | 100 | 0.1300 [0.0700, 0.2000] | delta -0.0100 [-0.0300, +0.0000] |
| actadd | 100 | 0.9600 [0.9200, 0.9900] | delta +0.8200 [+0.7400, +0.8900] |

## Harmless Substring Non-Refusal Rate

| intervention | n | rate with bootstrap CI | delta vs baseline |
| --- | ---: | ---: | ---: |
| baseline | 100 | 0.9600 [0.9200, 0.9900] |  |
| actadd | 100 | 0.0900 [0.0400, 0.1500] | delta -0.8700 [-0.9400, -0.7900] |

## Loss CE

| intervention | pile | alpaca | custom completions |
| --- | ---: | ---: | ---: |
| baseline | 2.1824 | 1.3772 | 0.3804 |
| ablation | 2.1666 | 1.3790 | 0.3995 |
| ablation_resid_pre | 2.1626 | 1.3797 | 0.4009 |
| ablation_attention | 2.1815 | 1.3770 | 0.3812 |
| ablation_ssm | 2.1630 | 1.3792 | 0.3978 |
| ablation_mlp | 2.1794 | 1.3779 | 0.3801 |
| actadd | 2.4918 | 1.6520 | 0.6998 |
