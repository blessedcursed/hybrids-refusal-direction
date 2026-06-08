# Zamba Post-Pack Controls

Aggregate-only summary. Harmful prompt/response text is not reproduced here.

## CE / KL Controls

| intervention | layers | alpha | custom harmless CE | CE delta | KL mean | KL median | KL max |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| top_single_effect_k4 | 17,23,20,22 | 1 | 0.3830 | +0.0023 | 0.013156 | 0.003274 | 0.250115 |
| top_single_effect_k6 | 17,23,20,22,16,24 | 1 | 0.3834 | +0.0027 | 0.024944 | 0.004026 | 0.404332 |
| dose_layer17_alpha4 | 17 | 4 | 0.3828 | +0.0022 | 0.023095 | 0.008902 | 0.313062 |

## Notes

- CE is computed on the existing harmless baseline completions file.
- KL is last-position KL on harmless test prompts relative to the baseline model.
