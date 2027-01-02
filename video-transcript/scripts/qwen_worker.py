"""Executed by the isolated Qwen interpreter. No project imports under -I."""
import json
from pathlib import Path
import sys


def main(model_dir, aligner_dir, wav, lang, device, output):
    import torch
    from qwen_asr import Qwen3ASRModel

    dtype = torch.float32 if device == "cpu" else torch.float16
    if device == "cuda" and torch.cuda.is_bf16_supported():
        dtype = torch.bfloat16
    options = dict(device_map="cuda:0" if device == "cuda" else device,
                   dtype=dtype, local_files_only=True)
    model = Qwen3ASRModel.from_pretrained(
        model_dir, forced_aligner=aligner_dir, forced_aligner_kwargs=options,
        max_inference_batch_size=1, max_new_tokens=4096, **options,
    )
    language = {"auto": None, "zh": "Chinese", "en": "English", "ja": "Japanese", "ko": "Korean"}
    # The official API splits long audio at quiet points and restores offsets.
    result, = model.transcribe(audio=wav, language=language[lang], return_time_stamps=True)
    items = result.time_stamps.items if result.time_stamps is not None else []
    data = dict(device=model.device.type, text=result.text,
                words=[(item.text, item.start_time, item.end_time) for item in items])
    Path(output).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
