"""빠른 추출형 요약 엔진 — 로컬 전용, API 불필요, 멀티 워커 병렬 처리.

1시간 분량도 2-5초 내에 요약 완료.
"""

import re
import math
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed


# 한국어 불용어
_STOPWORDS = set(
    "이 그 저 것 수 등 들 및 더 를 에 의 가 은 는 도 로 으로 에서 과 와 한 할 하는 했 있 없 "
    "되 된 않 말 좀 잘 그냥 뭐 네 예 아 어 음 근데 그래서 그런데 그리고 하지만 그러니까 "
    "진짜 너무 많이 되게 약간 거의 사실 일단 혹시 아까 여기 거기 저기 이제 그때 지금 오늘 "
    "내일 어제 나 너 우리 저희 얘 걔 이거 저거 그거 이것 저것 그것 뭔가 어떤 왜 어떻게 "
    "때문 정도 위해 대한 통해 처럼 같이 보다 까지 부터 만큼 밖에 대로 만 중 후 전 위 아래 "
    "안 밖 속 간 때 곳 쪽 편 점 번 개 명 원 건 줄 말씀 얘기 이야기 생각 느낌 기분 거든요 "
    "입니다 합니다 습니다 됩니다 있습니다 없습니다 했습니다 같습니다 봅니다 "
    "거든 잖아 잖아요 거야 건데 텐데 셈 거예요 거에요 나요 래요 대요 겠죠 겠어요".split()
)

_SENTENCE_SPLIT = re.compile(r'(?<=[.!?。])\s+|(?<=다[.!?])\s*|(?<=요[.!?])\s*')
_TIMESTAMP_RE = re.compile(r'^\[?\d{1,2}:\d{2}(?::\d{2})?\]?\s*')


def _tokenize(text):
    text = _TIMESTAMP_RE.sub('', text)
    tokens = re.findall(r'[가-힣]{2,}|[a-zA-Z]{2,}|[0-9]+(?:\.[0-9]+)?', text)
    return [t for t in tokens if t not in _STOPWORDS and len(t) >= 2]


def _split_sentences(text):
    text = _TIMESTAMP_RE.sub('', text).strip()
    if not text:
        return []
    sents = _SENTENCE_SPLIT.split(text)
    result = []
    for s in sents:
        s = s.strip()
        if len(s) >= 8:
            result.append(s)
    if not result and text:
        result = [text]
    return result


class FastSummarizer:
    def __init__(self, num_workers=4):
        self.num_workers = num_workers

    def summarize(self, utterances, on_progress=None):
        """utterances: [(timestamp, speaker, text), ...] or [(ts, spk, text, status, color), ...]
        Returns structured summary dict."""
        if not utterances:
            return {"overview": "", "topics": [], "key_points": [], "action_items": []}

        lines = []
        for u in utterances:
            ts = u[0] if len(u) >= 1 else ""
            text = u[2] if len(u) >= 3 else str(u)
            if text and text.strip():
                lines.append((ts, text.strip()))

        if not lines:
            return {"overview": "", "topics": [], "key_points": [], "action_items": []}

        if on_progress:
            on_progress("텍스트 분석 중...")

        # 1. 전체 텍스트에서 단어 빈도 계산 (TF-IDF 기반)
        all_tokens = []
        line_tokens = []
        for _, text in lines:
            tokens = _tokenize(text)
            all_tokens.extend(tokens)
            line_tokens.append(tokens)

        word_freq = Counter(all_tokens)
        total_words = len(all_tokens) or 1
        num_lines = len(lines) or 1

        # DF (Document Frequency) 계산
        df = defaultdict(int)
        for tokens in line_tokens:
            seen = set(tokens)
            for w in seen:
                df[w] += 1

        # TF-IDF 점수
        tfidf = {}
        for w, freq in word_freq.items():
            tf = freq / total_words
            idf = math.log(num_lines / (1 + df[w]))
            tfidf[w] = tf * idf

        if on_progress:
            on_progress("핵심 문장 추출 중...")

        # 2. 청크로 나누고 병렬 처리
        chunk_size = max(10, len(lines) // self.num_workers)
        chunks = []
        for i in range(0, len(lines), chunk_size):
            chunks.append(lines[i:i+chunk_size])

        chunk_results = [None] * len(chunks)

        def _process_chunk(idx, chunk):
            scored = []
            for ts, text in chunk:
                sents = _split_sentences(text)
                for sent in sents:
                    tokens = _tokenize(sent)
                    if not tokens:
                        continue
                    score = sum(tfidf.get(t, 0) for t in tokens) / (len(tokens) ** 0.5)
                    # 긴 문장에 보너스
                    if len(sent) > 30:
                        score *= 1.2
                    if len(sent) > 60:
                        score *= 1.1
                    # 숫자가 포함된 문장 (데이터 중요)
                    if re.search(r'\d+', sent):
                        score *= 1.3
                    # 결정/행동 키워드
                    action_kw = ['결정', '확정', '합의', '진행', '완료', '해야', '필요', '예정',
                                 '담당', '마감', '목표', '계획', '방안', '제안', '승인']
                    if any(kw in sent for kw in action_kw):
                        score *= 1.5
                    scored.append((score, ts, sent))
            scored.sort(key=lambda x: -x[0])
            chunk_results[idx] = scored

        with ThreadPoolExecutor(max_workers=self.num_workers) as pool:
            futures = []
            for i, chunk in enumerate(chunks):
                futures.append(pool.submit(_process_chunk, i, chunk))
            for f in as_completed(futures):
                f.result()

        if on_progress:
            on_progress("요약 구성 중...")

        # 3. 모든 청크 결과 합치고 상위 문장 추출
        all_scored = []
        for cr in chunk_results:
            if cr:
                all_scored.extend(cr)
        all_scored.sort(key=lambda x: -x[0])

        # 중복 제거 (70% 이상 겹치면 스킵)
        selected = []
        seen_set = set()
        for score, ts, sent in all_scored:
            key = re.sub(r'\s+', '', sent)
            is_dup = False
            for s in seen_set:
                shorter = min(len(key), len(s))
                if shorter < 5:
                    continue
                overlap = sum(1 for a, b in zip(key, s) if a == b)
                if overlap / shorter > 0.7:
                    is_dup = True
                    break
            if not is_dup:
                selected.append((score, ts, sent))
                seen_set.add(key)
            if len(selected) >= 30:
                break

        # 4. 주제 클러스터링 (간단한 키워드 기반)
        topics = self._extract_topics(lines, tfidf, word_freq)

        # 5. 액션 아이템 추출
        action_items = self._extract_actions(lines)

        # 6. 개요 생성
        top_sents = selected[:5]
        top_sents.sort(key=lambda x: x[1])  # 타임스탬프 순
        overview = " ".join(s[2] for s in top_sents)

        # 7. 핵심 포인트 (상위 15개, 타임스탬프 순)
        key_points = selected[:15]
        key_points.sort(key=lambda x: x[1])
        key_points_list = [{"time": ts, "text": sent} for _, ts, sent in key_points]

        # 8. 전체 시간 범위
        duration = ""
        if lines:
            duration = f"{lines[0][0]} ~ {lines[-1][0]}"

        if on_progress:
            on_progress("요약 완료")

        return {
            "overview": overview,
            "duration": duration,
            "total_lines": len(lines),
            "topics": topics,
            "key_points": key_points_list,
            "action_items": action_items,
        }

    def _extract_topics(self, lines, tfidf, word_freq):
        """시간순으로 주제 변화를 감지하여 토픽 추출."""
        window = max(5, len(lines) // 8)
        topics = []
        prev_keywords = set()

        for i in range(0, len(lines), window):
            chunk = lines[i:i+window]
            chunk_tokens = []
            for _, text in chunk:
                chunk_tokens.extend(_tokenize(text))
            if not chunk_tokens:
                continue

            chunk_freq = Counter(chunk_tokens)
            # 이 청크에서 가장 중요한 키워드
            scored_words = []
            for w, cnt in chunk_freq.items():
                score = cnt * tfidf.get(w, 0)
                scored_words.append((score, w))
            scored_words.sort(key=lambda x: -x[0])

            top_kw = [w for _, w in scored_words[:5]]
            new_kw = set(top_kw) - prev_keywords

            if new_kw or not topics:
                ts_start = chunk[0][0]
                ts_end = chunk[-1][0]
                # 대표 문장 (가장 높은 점수)
                best_sent = ""
                best_score = -1
                for _, text in chunk:
                    sents = _split_sentences(text)
                    for s in sents:
                        tokens = _tokenize(s)
                        sc = sum(tfidf.get(t, 0) for t in tokens)
                        if sc > best_score:
                            best_score = sc
                            best_sent = s

                topics.append({
                    "time_range": f"{ts_start} ~ {ts_end}",
                    "keywords": top_kw[:3],
                    "summary": best_sent[:100] if best_sent else " ".join(top_kw[:3]),
                })
            prev_keywords = set(top_kw)

        return topics

    def _extract_actions(self, lines):
        """할 일, 결정사항 등 추출."""
        action_patterns = [
            (r'([\w가-힣]+)(?:님|씨)?\s*(?:이|가)\s*(.+?)(?:해야|할\s*(?:예정|계획|것))', 'task'),
            (r'(.+?)\s*(?:하기로|하자고)\s*(?:했|합의|결정|확정)', 'decision'),
            (r'(.+?)\s*(?:까지|마감|기한)', 'deadline'),
            (r'(?:다음|차후|향후)\s*(.+?)(?:하겠|할\s*예정|진행)', 'next'),
        ]
        actions = []
        for _, text in lines:
            for pattern, atype in action_patterns:
                m = re.search(pattern, text)
                if m:
                    actions.append({
                        "type": atype,
                        "text": text.strip()[:120],
                    })
                    break
        # 중복 제거
        seen = set()
        unique = []
        for a in actions:
            key = a["text"][:30]
            if key not in seen:
                seen.add(key)
                unique.append(a)
        return unique[:10]

    def to_html(self, result):
        """요약 결과를 HTML로 변환."""
        font = "font-family: Pretendard, Apple SD Gothic Neo, Malgun Gothic, sans-serif;"
        parts = []

        if result.get("duration"):
            parts.append(
                f'<div style="{font} color: rgba(255,255,255,0.3); font-size: 11px; margin-bottom: 16px;">'
                f'{result["duration"]} · {result.get("total_lines", 0)}줄</div>'
            )

        # 개요
        if result.get("overview"):
            parts.append(
                f'<div style="{font} margin-bottom: 20px;">'
                f'<div style="color: rgba(255,255,255,0.9); font-size: 15px; font-weight: 600; margin-bottom: 8px;">개요</div>'
                f'<div style="color: rgba(255,255,255,0.75); font-size: 14px; line-height: 1.7;">{result["overview"]}</div>'
                f'</div>'
            )

        # 주제별 정리
        topics = result.get("topics", [])
        if topics:
            parts.append(
                f'<div style="{font} margin-bottom: 20px;">'
                f'<div style="color: rgba(255,255,255,0.9); font-size: 15px; font-weight: 600; margin-bottom: 10px;">주제별 정리</div>'
            )
            for t in topics:
                kw_html = " ".join(
                    f'<span style="background: rgba(35,131,226,0.12); color: rgba(35,131,226,0.85); '
                    f'font-size: 11px; padding: 2px 6px; border-radius: 3px; margin-right: 4px;">{k}</span>'
                    for k in t.get("keywords", [])
                )
                parts.append(
                    f'<div style="margin-bottom: 10px; padding: 10px 12px; '
                    f'background: rgba(255,255,255,0.02); border-radius: 6px; '
                    f'border-left: 2px solid rgba(35,131,226,0.3);">'
                    f'<div style="color: rgba(255,255,255,0.3); font-size: 11px; margin-bottom: 4px;">'
                    f'{t.get("time_range", "")}</div>'
                    f'<div style="margin-bottom: 6px;">{kw_html}</div>'
                    f'<div style="color: rgba(255,255,255,0.7); font-size: 13px; line-height: 1.6;">'
                    f'{t.get("summary", "")}</div>'
                    f'</div>'
                )
            parts.append('</div>')

        # 핵심 포인트
        key_points = result.get("key_points", [])
        if key_points:
            parts.append(
                f'<div style="{font} margin-bottom: 20px;">'
                f'<div style="color: rgba(255,255,255,0.9); font-size: 15px; font-weight: 600; margin-bottom: 10px;">핵심 포인트</div>'
                f'<ul style="margin: 0; padding-left: 18px;">'
            )
            for kp in key_points:
                ts_html = (
                    f'<span style="color: rgba(255,255,255,0.3); font-size: 11px; '
                    f'font-family: SF Mono, Consolas, monospace;">[{kp["time"]}]</span> '
                )
                parts.append(
                    f'<li style="color: rgba(255,255,255,0.75); font-size: 13px; '
                    f'margin-bottom: 5px; line-height: 1.6;">{ts_html}{kp["text"]}</li>'
                )
            parts.append('</ul></div>')

        # 액션 아이템
        actions = result.get("action_items", [])
        if actions:
            type_labels = {"task": "할 일", "decision": "결정", "deadline": "기한", "next": "후속"}
            parts.append(
                f'<div style="{font} margin-bottom: 20px;">'
                f'<div style="color: rgba(255,255,255,0.9); font-size: 15px; font-weight: 600; margin-bottom: 10px;">결정사항 / 후속 조치</div>'
            )
            for a in actions:
                label = type_labels.get(a.get("type", ""), "기타")
                parts.append(
                    f'<div style="margin-bottom: 6px; padding: 6px 10px; '
                    f'background: rgba(232,163,23,0.06); border-radius: 4px;">'
                    f'<span style="color: #e8a317; font-size: 11px; font-weight: 600; '
                    f'margin-right: 6px;">{label}</span>'
                    f'<span style="color: rgba(255,255,255,0.7); font-size: 13px;">{a["text"]}</span>'
                    f'</div>'
                )
            parts.append('</div>')

        if not parts:
            parts.append(
                f'<div style="{font} color: rgba(255,255,255,0.3); font-size: 14px; text-align: center; padding: 40px;">'
                f'요약할 내용이 없습니다.</div>'
            )

        return "".join(parts)

    def to_text(self, result):
        """요약 결과를 텍스트로 변환."""
        parts = []

        if result.get("duration"):
            parts.append(f"[{result['duration']}] 총 {result.get('total_lines', 0)}줄\n")

        if result.get("overview"):
            parts.append(f"## 개요\n{result['overview']}\n")

        topics = result.get("topics", [])
        if topics:
            parts.append("## 주제별 정리")
            for t in topics:
                kw = ", ".join(t.get("keywords", []))
                parts.append(f"  [{t.get('time_range', '')}] {kw}")
                parts.append(f"  {t.get('summary', '')}")
            parts.append("")

        key_points = result.get("key_points", [])
        if key_points:
            parts.append("## 핵심 포인트")
            for kp in key_points:
                parts.append(f"  [{kp['time']}] {kp['text']}")
            parts.append("")

        actions = result.get("action_items", [])
        if actions:
            parts.append("## 결정사항 / 후속 조치")
            for a in actions:
                parts.append(f"  - {a['text']}")

        return "\n".join(parts)
