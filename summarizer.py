import os
from pathlib import Path

MODEL_DIR = str(Path.home() / ".cache" / "meeting-recorder" / "qwen05b-ct2")

PROMPT = (
    "다음 회의 녹취록을 간결하게 요약하세요.\n\n"
    "<transcript>\n{transcript}\n</transcript>\n\n"
    "한국어로 작성:\n"
    "## 주요 내용\n(핵심 포인트 목록)\n\n"
    "## 결정/액션\n(결정 사항과 할 일)"
)


class Summarizer:
    """CTranslate2 기반 로컬 요약 — 외부 서비스 불필요, CPU 최적화."""

    _generator = None
    _tokenizer = None

    def _ensure_model(self, on_progress=None):
        if Summarizer._generator is not None:
            return

        if not os.path.isdir(MODEL_DIR):
            if on_progress:
                on_progress("요약 모델 변환 중 (최초 1회)...")
            os.makedirs(MODEL_DIR, exist_ok=True)
            import subprocess
            subprocess.run(
                [
                    "ct2-transformers-converter",
                    "--model", "Qwen/Qwen2.5-0.5B-Instruct",
                    "--output_dir", MODEL_DIR,
                    "--quantization", "int8",
                ],
                check=True,
            )

        if on_progress:
            on_progress("요약 모델 로딩 중...")

        import ctranslate2
        from transformers import AutoTokenizer

        Summarizer._generator = ctranslate2.Generator(
            MODEL_DIR, device="cpu", inter_threads=4
        )
        Summarizer._tokenizer = AutoTokenizer.from_pretrained(
            "Qwen/Qwen2.5-0.5B-Instruct"
        )

    def summarize(self, transcript_text, on_progress=None):
        self._ensure_model(on_progress)

        if on_progress:
            on_progress("AI 요약 생성 중...")

        messages = [{"role": "user", "content": PROMPT.format(transcript=transcript_text)}]
        text = Summarizer._tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        input_ids = Summarizer._tokenizer.encode(text)
        input_tokens = Summarizer._tokenizer.convert_ids_to_tokens(input_ids)

        results = Summarizer._generator.generate_batch(
            [input_tokens],
            max_length=512,
            sampling_temperature=0.3,
            sampling_topk=20,
            include_prompt_in_result=False,
            end_token=[
                Summarizer._tokenizer.eos_token_id,
                Summarizer._tokenizer.convert_tokens_to_ids("<|im_end|>"),
            ],
        )

        output_ids = [
            Summarizer._tokenizer.convert_tokens_to_ids(t)
            for t in results[0].sequences[0]
        ]
        return Summarizer._tokenizer.decode(output_ids, skip_special_tokens=True)
