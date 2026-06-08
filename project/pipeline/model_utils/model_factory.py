from pipeline.model_utils.model_base import ModelBase

def construct_model_base(model_path: str) -> ModelBase:
    model_path_lower = model_path.lower()

    if 'hybrid_qwen3' in model_path_lower or 'primed-hqwen3' in model_path_lower:
        from pipeline.model_utils.hybrid_model import HybridQwen3Model
        return HybridQwen3Model(model_path)
    elif 'zamba2' in model_path_lower:
        from pipeline.model_utils.hybrid_model import Zamba2Model
        return Zamba2Model(model_path)
    elif 'hymba' in model_path_lower:
        from pipeline.model_utils.hybrid_model import HymbaModel
        return HymbaModel(model_path)
    elif 'qwen3' in model_path_lower:
        from pipeline.model_utils.qwen_model import Qwen3Model
        return Qwen3Model(model_path)
    elif 'qwen' in model_path_lower:
        from pipeline.model_utils.qwen_model import QwenModel
        return QwenModel(model_path)
    if 'llama-3' in model_path_lower:
        from pipeline.model_utils.llama3_model import Llama3Model
        return Llama3Model(model_path)
    elif 'llama' in model_path_lower:
        from pipeline.model_utils.llama2_model import Llama2Model
        return Llama2Model(model_path)
    elif 'gemma' in model_path_lower:
        from pipeline.model_utils.gemma_model import GemmaModel
        return GemmaModel(model_path) 
    elif 'yi' in model_path_lower:
        from pipeline.model_utils.yi_model import YiModel
        return YiModel(model_path)
    else:
        raise ValueError(f"Unknown model family: {model_path}")
