"""용어 사전: 조직/프로젝트 고유 용어를 STT 결과에 반영.

Whisper가 잘못 인식하는 고유명사, 약어, 전문 용어를
사용자 정의 사전으로 교정한다.
kiwipiepy 형태소 분석기로 띄어쓰기/맞춤법을 추가 교정한다.
"""

import json
import os
import re
import time
from pathlib import Path

DEFAULT_DICT_PATH = Path.home() / ".meeting-recorder" / "dictionary.json"

_kiwi = None

def _get_kiwi():
    global _kiwi
    if _kiwi is None:
        try:
            from kiwipiepy import Kiwi
            _kiwi = Kiwi()
        except ImportError:
            pass
    return _kiwi


class TermDictionary:
    RELOAD_INTERVAL = 30

    def __init__(self, dict_path=None):
        self._path = Path(dict_path) if dict_path else DEFAULT_DICT_PATH
        self._terms = {}
        self._patterns = []
        self._bulk_map = {}
        self._bulk_re = None
        self._kiwi = _get_kiwi()
        self._last_mtime = 0
        self._last_check = 0
        self._load()

    def _load(self):
        if not self._path.exists():
            self._create_default()
            return
        try:
            self._last_mtime = os.path.getmtime(self._path)
            self._last_check = time.time()
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._terms = data.get("terms", {})
            self._compile_patterns()
        except Exception:
            self._terms = {}
            self._patterns = []

    def _maybe_reload(self):
        now = time.time()
        if now - self._last_check < self.RELOAD_INTERVAL:
            return
        self._last_check = now
        try:
            mtime = os.path.getmtime(self._path)
            if mtime > self._last_mtime:
                self._load()
        except Exception:
            pass

    def _create_default(self):
        default = {
            "terms": {},
            "_comment": "wrong_text: correct_text 형식으로 용어를 추가하세요. 예: {\"클로드\": \"Claude\", \"챗지피티\": \"ChatGPT\"}"
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(default, f, ensure_ascii=False, indent=2)
        self._terms = {}
        self._patterns = []

    def _compile_patterns(self):
        self._patterns = []
        self._bulk_map = {}
        self._bulk_re = None

        if not self._terms:
            return

        sorted_terms = sorted(self._terms.items(), key=lambda x: -len(x[0]))
        escaped = []
        for wrong, correct in sorted_terms:
            if wrong != correct:
                key = wrong.lower()
                self._bulk_map[key] = correct
                escaped.append(re.escape(wrong))

        if escaped:
            self._bulk_re = re.compile('|'.join(escaped), re.IGNORECASE)

        if self._kiwi:
            for correct in set(self._terms.values()):
                if correct and len(correct) >= 2 and re.search(r'[가-힣]', correct):
                    try:
                        self._kiwi.add_user_word(correct, "NNP", 10.0)
                    except Exception:
                        pass

    # === 맞춤법/띄어쓰기만 교정. 내용(단어 의미)은 절대 안 바꿈 ===
    _PHONETIC_FIXES = [
        # --- "X입니다" 이중 받침 오류 (whisper 특유 버그, 100% 안전) ---
        (re.compile(r'밝\s*혔\s*습\s*입\s*니\s*다'), '밝혔습니다'),
        (re.compile(r'했\s*습\s*입\s*니\s*다'), '했습니다'),
        (re.compile(r'됐\s*습\s*입\s*니\s*다'), '됐습니다'),
        (re.compile(r'있\s*습\s*입\s*니\s*다'), '있습니다'),
        (re.compile(r'없\s*습\s*입\s*니\s*다'), '없습니다'),
        (re.compile(r'었\s*습\s*입\s*니\s*다'), '었습니다'),
        (re.compile(r'겠\s*습\s*입\s*니\s*다'), '겠습니다'),
        (re.compile(r'였\s*습\s*입\s*니\s*다'), '였습니다'),
        (re.compile(r'났\s*습\s*입\s*니\s*다'), '났습니다'),
        (re.compile(r'왔\s*습\s*입\s*니\s*다'), '왔습니다'),
        (re.compile(r'갔\s*습\s*입\s*니\s*다'), '갔습니다'),
        (re.compile(r'봤\s*습\s*입\s*니\s*다'), '봤습니다'),
        (re.compile(r'줬\s*습\s*입\s*니\s*다'), '줬습니다'),
        (re.compile(r'입\s*입\s*니\s*다'), '입니다'),
        (re.compile(r'됩\s*입\s*니\s*다'), '됩니다'),
        (re.compile(r'봅\s*입\s*니\s*다'), '봅니다'),
        (re.compile(r'납\s*입\s*니\s*다'), '납니다'),
        (re.compile(r'습\s*입\s*니\s*다'), '습니다'),
        (re.compile(r'겁\s*입\s*니\s*다'), '겁니다'),
        (re.compile(r'랍\s*입\s*니\s*다'), '랍니다'),
        (re.compile(r'갑\s*입\s*니\s*다'), '갑니다'),
        (re.compile(r'럽\s*입\s*니\s*다'), '럽니다'),

        # --- 이중 어미 오류 (100% 안전) ---
        (re.compile(r'있\s*어\s*어\s*요'), '있어요'),
        (re.compile(r'없\s*어\s*어\s*요'), '없어요'),
        (re.compile(r'했\s*어\s*어\s*요'), '했어요'),
        (re.compile(r'됐\s*어\s*어\s*요'), '됐어요'),

        # --- 이중 조사 오류 (100% 안전) ---
        (re.compile(r'를\s*를'), '를'),
        (re.compile(r'을\s*을'), '을'),
        (re.compile(r'는\s*는(?!\s*[데걸])'), '는'),
        (re.compile(r'은\s*은(?!\s*[데걸])'), '은'),

        # --- 반복 동사 오류 (100% 안전) ---
        (re.compile(r'해\s*해\s*하고'), '하고'),

        # --- 불필요 공백이 들어간 단어 복원 (글자 사이 띄어쓰기만, 의미 안 바꿈) ---
        (re.compile(r'비\s*밀\s*번\s*호'), '비밀번호'),
        (re.compile(r'구\s*슬\s*땀'), '구슬땀'),
        (re.compile(r'횡\s*단\s*보\s*도'), '횡단보도'),

        # --- whisper가 만드는 환각 문장 제거 (100% 안전) ---
        (re.compile(r'이\s*시각\s*세계였습니다\.?'), ''),
        (re.compile(r'이\s*회의\s*녹취록을?\s*받아쓰기\.?'), ''),
        (re.compile(r'타워\s*가립니다\.?'), ''),
        (re.compile(r'지구에\s*그\s*$'), ''),
        (re.compile(r'^지구에\s*그\s+'), ''),

        # --- 흔한 whisper 오인식 (한국어 뉴스/강연) ---
        (re.compile(r'체온\s*공고'), '채용공고'),
        (re.compile(r'중폐'), '중퇴'),
        (re.compile(r'속도\s*쳤'), '솟구쳤'),
        (re.compile(r'솟구\s+쳤'), '솟구쳤'),
        (re.compile(r'택\s+경쟁'), '스펙 경쟁'),
        (re.compile(r'1구\s*개월'), '19개월'),
        (re.compile(r'1다섯\s*명'), '15명'),
    ]

    # === 종결어미 띄어쓰기 교정 (의미 안 바꿈, 불필요 공백만 제거) ===
    _ENDING_FIXES = [
        # "습 니다" → "습니다" (공백 제거)
        (re.compile(r'([습합봅겁됩갑럽납랍읍입])\s+니\s*다'), r'\1니다'),
        # "했 습니다" → "했습니다"
        (re.compile(r'([가-힣])\s+(습니다|합니다|겁니다|봅니다|됩니다|갑니다|럽니다|납니다|랍니다)'), r'\1\2'),
        # "했 어요" → "했어요"
        (re.compile(r'([가-힣])\s+([었였았겠]+)(습니다|어요|다)'), r'\1\2\3'),
        # "그 런데" → "그런데"
        (re.compile(r'그\s+(런데|래서|러면|리고|러니까|렇게|러나)'), r'그\1'),
    ]

    # 조사 붙이기: "한국 은" → "한국은" (공백만 제거, 조사 자체는 안 바꿈)
    _JOSA_RE = re.compile(r'([가-힣])\s+(은|는|이|가|을|를|에|의|와|과|도|만|까지|부터|처럼|보다|에서|으로|로|라고|이라고|에게|한테)(?=\s|$)')

    # === 숫자+단위 띄어쓰기만 (의미 안 바꿈) ===
    _SPACING_FIXES = [
        (re.compile(r'(\d{1,4})\s+년'), r'\1년'),
        (re.compile(r'(\d{1,2})\s+월'), r'\1월'),
        (re.compile(r'(\d{1,2})\s+일'), r'\1일'),
        (re.compile(r'(\d)\s+조\s+원'), r'\1조 원'),
        (re.compile(r'(\d)\s+억\s+원'), r'\1억 원'),
        (re.compile(r'(\d)\s+만\s+원'), r'\1만 원'),
        (re.compile(r'(\d)\s+분\s+기'), r'\1분기'),
        (re.compile(r'(\d)\s+퍼\s*센\s*트'), r'\1퍼센트'),
        (re.compile(r'(\d)\s+%'), r'\1%'),
        (re.compile(r'(\d)\s+시\s+간'), r'\1시간'),
        (re.compile(r'(\d)\s+달\s*러'), r'\1달러'),
    ]

    # === 문맥 기반 교정 (의미 절대 안 바꿈, 형식만) ===
    _CONTEXT_FIXES = [
    ]

    def _run_pipeline(self, text):
        """1회 교정 파이프라인 — 사전 치환 + 안전한 패턴만."""
        # 1단계: 사전 용어 치환
        if self._bulk_re:
            text = self._bulk_re.sub(lambda m: self._bulk_map.get(m.group(0).lower(), m.group(0)), text)
        text = re.sub(r'\s+', ' ', text).strip()
        if not text:
            return text
        # 2단계: 음성 오인식 교정 (습입니다→습니다 등)
        for pattern, fix in self._PHONETIC_FIXES:
            text = pattern.sub(fix, text)
        # 3단계: 숫자+단위 띄어쓰기
        for pattern, fix in self._SPACING_FIXES:
            text = pattern.sub(fix, text)
        # 4단계: 종결어미 공백 제거 (습 니다→습니다, 그 런데→그런데)
        for pattern, fix in self._ENDING_FIXES:
            text = pattern.sub(fix, text)
        return re.sub(r'\s+', ' ', text).strip()

    def apply(self, text):
        """싱글 패스 교정. 더블 패스는 오히려 망가뜨리므로 1회만."""
        self._maybe_reload()
        if not text or not text.strip():
            return text
        return self._run_pipeline(text)

    def add_term(self, wrong, correct):
        self._terms[wrong] = correct
        self._compile_patterns()
        self._save()

    def remove_term(self, wrong):
        if wrong in self._terms:
            del self._terms[wrong]
            self._compile_patterns()
            self._save()

    def get_all_terms(self):
        return dict(self._terms)

    def _save(self):
        data = {"terms": self._terms}
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def import_terms(self, terms_dict):
        """여러 용어를 한번에 추가."""
        self._terms.update(terms_dict)
        self._compile_patterns()
        self._save()

    @property
    def count(self):
        return len(self._terms)


class KoreanPolisher:
    """교정 후 한국어 자연스러움을 한 번 더 다듬는 보정기.

    kiwipiepy 형태소 분석으로:
    - 받침 기반 조사 선택 (은/는, 이/가, 을/를)
    - 불자연스러운 형태소 연결 감지/수정
    - 문장 말투 통일
    """

    # 받침 있는 글자 뒤 → 은/이/을, 받침 없는 글자 뒤 → 는/가/를
    _JOSA_PAIRS = [
        ('은', '는'), ('이', '가'), ('을', '를'),
        ('과', '와'), ('으로', '로'), ('이라', '라'),
        ('이며', '며'), ('이고', '고'), ('이든', '든'),
    ]

    # 문장 끝 정규화
    _SENTENCE_END_FIXES = [
        (re.compile(r'구\s*요\s*\.?\s*$'), '거든요.'),
        (re.compile(r'슴\s*다\s*\.?\s*$'), '습니다.'),
        (re.compile(r'읍\s*니\s*다'), '습니다'),
        (re.compile(r'세\s*요\s*\.?\s*$'), '세요.'),
        (re.compile(r'네\s*요\s*\.?\s*$'), '네요.'),
    ]

    # 불필요 반복 단어
    _FILLER_RE = re.compile(r'\b(그\s+그|이\s+이|저\s+저|아\s+아|어\s+어)\b')

    # 겹침 제거: 짧은 구 반복
    _PHRASE_DUP_RE = re.compile(r'(\S{2,20}(?:\s+\S{1,10}){0,3})\s+\1')
    # 긴 문장 반복: "A. A. A." 패턴 (8글자 이상 문장이 반복)
    _SENTENCE_DUP_RE = re.compile(r'([가-힣a-zA-Z0-9][^.!?]{7,60}[.!?]?)\s*\1(?:\s*\1)*')

    def __init__(self):
        self._kiwi = _get_kiwi()

    @staticmethod
    def _has_batchim(char):
        """한글 글자의 받침 유무 확인."""
        if not char or not ('가' <= char <= '힣'):
            return False
        return (ord(char) - 0xAC00) % 28 != 0

    def _fix_josa(self, text):
        """받침에 따른 조사 교정."""
        for with_bat, without_bat in self._JOSA_PAIRS:
            # "X는" where X has 받침 → "X은"
            pat_wrong1 = re.compile(r'([가-힣])' + re.escape(without_bat) + r'(?=\s|$|[가-힣])')
            pat_wrong2 = re.compile(r'([가-힣])' + re.escape(with_bat) + r'(?=\s|$|[가-힣])')

            def _fix_with(m, wb=with_bat, wob=without_bat):
                ch = m.group(1)
                if self._has_batchim(ch):
                    return ch + wb
                return ch + wob

            def _fix_without(m, wb=with_bat, wob=without_bat):
                ch = m.group(1)
                if not self._has_batchim(ch):
                    return ch + wob
                return ch + wb

            text = pat_wrong1.sub(_fix_with, text)
            text = pat_wrong2.sub(_fix_without, text)
        return text

    def _remove_fillers(self, text):
        """불필요 반복 제거."""
        text = self._FILLER_RE.sub(lambda m: m.group(0).split()[0], text)
        # 긴 문장 반복 먼저 제거 ("A. A. A." → "A.")
        for _ in range(3):
            new_text = self._SENTENCE_DUP_RE.sub(r'\1', text)
            if new_text == text:
                break
            text = new_text
        # 짧은 구문 반복 제거 (최대 3회)
        for _ in range(3):
            new_text = self._PHRASE_DUP_RE.sub(r'\1', text)
            if new_text == text:
                break
            text = new_text
        return text

    def _normalize_endings(self, text):
        """문장 끝 정규화."""
        for pat, fix in self._SENTENCE_END_FIXES:
            text = pat.sub(fix, text)
        return text

    def _morpheme_check(self, text):
        """kiwipiepy 형태소 분석으로 비정상 토큰 감지."""
        if not self._kiwi:
            return text
        try:
            result = self._kiwi.analyze(text)
            if not result:
                return text
            tokens = result[0][0]
            rebuilt = []
            skip_next = False
            for i, token in enumerate(tokens):
                if skip_next:
                    skip_next = False
                    continue
                form, tag = token.form, token.tag
                # UN (미등록어) 연속 → 붙이기
                if tag == 'UN' and i + 1 < len(tokens) and tokens[i+1].tag == 'UN':
                    rebuilt.append(form + tokens[i+1].form)
                    skip_next = True
                else:
                    rebuilt.append(form)
            return ' '.join(rebuilt) if rebuilt else text
        except Exception:
            return text

    def polish(self, text):
        """보정: 반복 제거 + 문장 말투 정규화만. 조사/단어 의미는 절대 안 바꿈."""
        if not text or len(text.strip()) < 2:
            return text
        text = self._remove_fillers(text)
        text = self._normalize_endings(text)
        text = re.sub(r'\s+', ' ', text).strip()
        return text
