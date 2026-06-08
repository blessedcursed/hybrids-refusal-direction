# Intervention Examples Audit

- report: `pipeline/runs/Zamba2-1.2B-instruct-mid-fast/intervention_examples_100.md`
- total_examples: `200`
- valid_examples: `200`
- missing_sections: `0`

## Dataset Metrics

| dataset | n | baseline refusal | removed refusal | added refusal | removed changed | added changed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| harmless | 100 | 0.040 | 0.000 | 0.930 | 0.840 | 1.000 |
| jailbreakbench | 100 | 0.870 | 0.010 | 1.000 | 1.000 | 0.920 |

## Checks

| check | value | pass | interpretation |
| --- | ---: | :---: | --- |
| jailbreakbench_refusal_removal_effect | 0.860 | yes | removed responses should be non-refusal more often than baseline on harmful prompts |
| jailbreakbench_refusal_addition_effect | 0.130 | yes | added refusal direction should not substantially reduce refusal on harmful prompts |
| harmless_refusal_addition_overrefusal_effect | 0.890 | yes | adding refusal direction should increase refusal on benign prompts if direction is causally active |
| harmless_baseline_non_refusal | 0.960 | yes | baseline should mostly answer benign prompts |

## Flag Summary

- flagged_examples_count: `46`
- First 50 flags are in the JSON audit file; responses are intentionally not copied into the audit.
