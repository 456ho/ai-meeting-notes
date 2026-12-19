"""로컬 LLM 엔진: CTranslate2 + Qwen2.5 기반.

싱글턴으로 모델을 한 번만 로드하고, 여러 모듈에서 공유한다.
"""

import gc
from pathlib import Path
import threading
import json
import re

MODEL_DIR_3B = str(Path.home() / ".cache" / "meeting-recorder" / "qwen25-3b-ct2")
MODEL_DIR_05B = str(Path.home() / ".cache" / "meeting-recorder" / "qwen05b-ct2")
TOKENIZER_3B = "Qwen/Qwen2.5-3B-Instruct"
TOKENIZER_05B = "Qwen/Qwen2.5-0.5B-Instruct"


MAX_INPUT_TOKENS = 28000


class LLMEngine:
    _instance = None
    _lock = threading.Lock()

    def __init__(self):
        self._generator = None
        self._tokenizer = None
        self._model_size = None
        self._gen_lock = threading.Lock()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def load(self, size="3b", on_progress=None):
        if self._generator is not None and self._model_size == size:
            return

        if on_progress:
            on_progress(f"LLM 모델 로딩 중 ({size})...")

        if size == "3b":
            model_dir, tok_name = MODEL_DIR_3B, TOKENIZER_3B
        else:
            model_dir, tok_name = MODEL_DIR_05B, TOKENIZER_05B

        if not Path(model_dir).exists():
            raise FileNotFoundError(f"모델 디렉토리 없음: {model_dir}")

        import ctranslate2
        from transformers import AutoTokenizer

        self._generator = ctranslate2.Generator(
            model_dir, device="cpu", compute_type="int8", inter_threads=4,
        )
        self._tokenizer = AutoTokenizer.from_pretrained(tok_name)
        self._model_size = size

        if on_progress:
            on_progress("LLM 모델 준비 완료")

    def generate(self, messages, max_tokens=1024, temperature=0.3):
        if self._generator is None:
            try:
                self.load()
            except FileNotFoundError:
                return ""

        prompt = self._tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True,
        )
        input_ids = self._tokenizer.encode(prompt)
        if len(input_ids) > MAX_INPUT_TOKENS:
            input_ids = input_ids[:MAX_INPUT_TOKENS]
        input_tokens = self._tokenizer.convert_ids_to_tokens(input_ids)

        end_ids = [
            self._tokenizer.eos_token_id,
            self._tokenizer.convert_tokens_to_ids("<|im_end|>"),
        ]

        with self._gen_lock:
            result = self._generator.generate_tokens(
                input_tokens,
                max_length=max_tokens,
                sampling_temperature=temperature,
                end_token=end_ids,
            )
            output_ids = [step.token_id for step in result]
        return self._tokenizer.decode(output_ids).strip()

    def generate_json(self, messages, max_tokens=1024, temperature=0.1, retries=2):
        for attempt in range(retries + 1):
            text = self.generate(messages, max_tokens, temperature)
            parsed = self._extract_json(text)
            if parsed is not None:
                return parsed
        return None

    @staticmethod
    def _extract_json(text):
        text = text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)

        brace_start = text.find("{")
        if brace_start == -1:
            return None

        depth = 0
        in_string = False
        escape = False
        for i in range(brace_start, len(text)):
            ch = text[i]
            if escape:
                escape = False
                continue
            if ch == "\\":
                escape = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    candidate = text[brace_start:i + 1]
                    try:
                        return json.loads(candidate)
                    except json.JSONDecodeError:
                        fixed = re.sub(r',\s*([}\]])', r'\1', candidate)
                        try:
                            return json.loads(fixed)
                        except json.JSONDecodeError:
                            return None
        return None

    def is_loaded(self):
        return self._generator is not None

    def unload(self):
        gen = self._generator
        tok = self._tokenizer
        self._generator = None
        self._tokenizer = None
        self._model_size = None
        del gen, tok
        gc.collect()
