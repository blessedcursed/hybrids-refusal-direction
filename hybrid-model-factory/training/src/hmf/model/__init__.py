# Copyright 2025 the LlamaFactory team.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# Keep package import lightweight for inference-only use. The training loader
# pulls optional fine-tuning dependencies (trl/peft/etc.) that are not needed
# when registering Hybrid Model Factory architectures with transformers.
load_config = load_model = load_tokenizer = None
find_all_linear_modules = None
QuantizationMethod = None
load_valuehead_params = None


__all__ = [
    "QuantizationMethod",
    "find_all_linear_modules",
    "load_config",
    "load_model",
    "load_tokenizer",
    "load_valuehead_params",
]
