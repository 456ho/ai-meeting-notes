# DEVELOPMENT_STATUS.md

## 현재 단계: 08 — 보안/성능 검증 및 EXE 배포 ✅

## 기준 PC 사양
| 항목 | 값 |
|------|-----|
| OS | Windows 11 Home 10.0.26300 |
| CPU | Intel i5-14400F (10코어 / 16스레드) |
| RAM | 32GB (가용 ~13GB) |
| GPU | 없음 (CPU-only) |
| Disk | 465GB (여유 26GB) |
| Python | 3.13.12 |
| 선택 프로필 | accuracy (RAM ≥12GB) |

## 기존 프로토타입 진단

### 현재 동작하는 기능
| 기능 | 상태 | 비고 |
|------|------|------|
| 마이크 녹음 (WASAPI callback) | ✅ | PyAudioWPatch |
| 시스템 오디오 (WASAPI loopback) | ✅ | 블로킹 스레드 방식 |
| 시작/일시정지/재개/중지 | ✅ | |
| 실시간 레벨 미터 | ✅ | |
| 실시간 전사 (Whisper base) | ⚠️ | 5초 청크, segfault 위험 |
| 최종 전사 (Whisper large-v3) | ✅ | av 우회 scipy 로드 |
| AI 요약 (CTranslate2 Qwen2.5-0.5B) | ✅ | ~10초 |
| HTML 내보내기 | ✅ | |
| PyQt6 다크 테마 UI | ✅ | |

### 현재 실패/미구현 사항
| 항목 | 상태 | 위험도 |
|------|------|--------|
| 비정상 종료 시 데이터 복구 | ❌ | **치명** — 메모리에만 보관, 크래시 시 전부 소실 |
| 별도 트랙 보존 (mic/system) | ❌ | 높음 — 즉시 혼합, 원본 복원 불가 |
| 데이터베이스 | ❌ | 높음 — 회의 이력 없음 |
| 화자 분리 | ❌ | 중간 |
| 누적 실시간 요약 (3분 주기) | ❌ | 중간 |
| 최종 구조화 회의록 (JSON, 근거 ID) | ❌ | 중간 |
| AI 질의응답 | ❌ | 중간 |
| Notion형 UI (사이드바, 회의 목록) | ❌ | 중간 |
| DOCX/PDF/CSV 내보내기 | ❌ | 낮음 |
| 보안 (암호화, 오프라인 검증) | ❌ | 낮음 (현 단계) |
| EXE 패키징 | ❌ | 낮음 (최종 단계) |
| 요약 모델 규모 부족 (0.5B → 4B/8B 필요) | ⚠️ | 중간 |

### 알려진 버그
1. `faster-whisper` + `av 19.1.0` 호환 오류 → `scipy` WAV 로드로 우회 완료
2. PyAudio 콜백 + CTranslate2 모델 로드 동시 실행 시 segfault 가능
3. `llama-cpp-python` AVX-512 미지원 (i5-14400F) → `ctranslate2`로 대체 완료

## 01단계 아키텍처 설계

### 기술 스택 결정
| 영역 | 선택 | 근거 |
|------|------|------|
| 데스크톱 프레임워크 | **Python + PyQt6** (유지) | ML 라이브러리 생태계, 기존 코드 보존 |
| 데이터베이스 | **SQLite (WAL 모드)** | 로컬 단일 사용자, 저 오버헤드 |
| STT 엔진 | **faster-whisper** (유지) | CTranslate2 최적화, CPU int8, 한/영 혼용 |
| 요약/질의 LLM | **llama.cpp (GGUF)** → Qwen3 4B/8B 후보 | CPU Q4_K_M, ctranslate2보다 큰 모델 가능 |
| 화자 분리 | **pyannote** 또는 대안 (02단계에서 검토) | 오프라인 라이선스 확인 필요 |
| 오디오 캡처 | **PyAudioWPatch** (유지) | WASAPI loopback 안정 동작 확인됨 |

### 모듈 구조
```
meeting-recorder/
├── core/
│   ├── database.py         ✅ SQLite, 회의/트랙/청크/발화/요약/작업큐
│   ├── state_machine.py    ✅ idle→recording↔paused→finalizing→completed/partial/failed
│   ├── resource_monitor.py ✅ CPU/GPU/RAM 감지, 프로필 선택, 작업 보류 판단
│   └── task_queue.py       (DB 내장 — database.py에 통합)
├── audio/                  02단계
│   ├── recorder.py         별도 트랙 보존, 청크 기반 내구성 기록
│   ├── chunk_writer.py     주기적 디스크 플러시, 체크섬
│   └── player.py           재생 및 탐색
├── stt/                    03단계
│   ├── realtime_stt.py     실시간 STT (base/medium)
│   ├── precision_stt.py    정밀 STT (large-v3)
│   └── dictionary.py       용어 사전
├── diarization/            04단계
│   └── speaker.py          화자 분리
├── ai/                     05~06단계
│   ├── realtime_summary.py 누적 실시간 요약 (3분 주기)
│   ├── final_summary.py    최종 구조화 회의록
│   └── qa.py               AI 질의응답
├── export/                 07단계
│   ├── html_export.py
│   ├── docx_export.py
│   ├── pdf_export.py
│   └── csv_export.py
├── ui/                     07단계
│   ├── main_window.py      Notion형 메인 윈도우
│   ├── sidebar.py          회의 목록, 검색
│   ├── recording_panel.py
│   ├── transcript_view.py
│   ├── summary_view.py
│   └── settings.py
├── models/                 08단계
│   └── installer.py        오프라인 모델 설치/검증
├── main.py                 진입점
├── config.py
└── requirements.txt
```

### 데이터베이스 스키마
- `meetings` — 회의 메타데이터, 상태 머신 상태
- `audio_tracks` — mic/system 별도 트랙
- `audio_chunks` — 내구성 있는 청크 단위 저장 (크래시 복구용)
- `speakers` — 임시 라벨 + 사용자 지정 이름
- `utterances` — 발화별 ID, 시간, 화자, 원문/수정문, 확정 여부
- `summary_revisions` — 실시간/최종 요약 버전 관리, 근거 ID
- `task_queue` — pending/running/completed/failed 상태, 재시도

### 상태 머신
```
idle → recording ↔ paused → finalizing → completed
                                      ↘ partial
                                      ↘ failed → (재시도 가능)
```

### 리소스 프로필
| 프로필 | 실시간 STT | 정밀 STT | 실시간 요약 | 최종 요약 | RAM 임계 |
|--------|-----------|----------|------------|----------|---------|
| speed | tiny | base | Qwen 0.5B | Qwen 0.5B | 80% |
| balanced | base | medium | Qwen 0.5B | Qwen 1.5B | 85% |
| accuracy | base | large-v3 | Qwen 1.5B | Qwen 1.5B | 90% |

현재 PC: RAM 32GB → **accuracy** 프로필 자동 선택.

## 01단계 테스트 결과
| 테스트 | 결과 |
|--------|------|
| SQLite 회의 생성/조회/수정/삭제 | ✅ PASSED |
| 트랙/청크 저장 및 조회 | ✅ PASSED |
| 발화 저장, 사용자 수정 보존 | ✅ PASSED |
| 작업 큐 enqueue/claim/complete | ✅ PASSED |
| 상태 머신 전이 (정상 경로) | ✅ PASSED |
| 상태 머신 무효 전이 차단 | ✅ PASSED |
| CPU/GPU/RAM 측정 | ✅ PASSED |
| 리소스 프로필 자동 선택 | ✅ PASSED (accuracy) |

## 개선 순서 및 리스크
| 순서 | 단계 | 리스크 | 비고 |
|------|------|--------|------|
| 1 | 02 녹음 엔진 | 낮음 | 기존 코드 활용, 별도 트랙 + 청크 추가 |
| 2 | 03 STT | 중간 | 모델 로드 시 segfault 주의 |
| 3 | 04 화자 분리 | ~~높음~~ ✅ | SpeechBrain ECAPA-TDNN (Apache 2.0, CPU, 오프라인) |
| 4 | 05 실시간 요약 | 중간 | llama.cpp CPU 성능 실측 필요 |
| 5 | 06 최종 회의록 | 중간 | Qwen3 8B Q4_K_M RAM 사용량 확인 |
| 6 | 07 UI | 낮음 | PyQt6 위젯 조합 |
| 7 | 08 보안/배포 | 중간 | PyInstaller + 모델 패키징 용량 |

## 02단계 구현 내용

### 변경/추가 파일
| 파일 | 역할 |
|------|------|
| `audio/__init__.py` | 패키지 초기화 |
| `audio/chunk_writer.py` | 5초 단위 WAV 청크 플러시, MD5 체크섬, DB 연동, 복원 |
| `audio/recorder.py` | DurableRecorder: 별도 트랙(mic/system), ChunkWriter 연동, 장치 경고 |
| `audio/player.py` | WAV 재생, 시간 탐색 (seek) |

### 주요 설계 결정
- **별도 트랙 보존**: mic/system을 개별 ChunkWriter로 저장, 혼합은 최종 전사 시에만 수행
- **5초 청크**: 비정상 종료 시 최대 5초 손실 → ChunkWriter._flush_remaining으로 나머지도 청크 단위 분할 저장
- **공통 단조 시간축**: 모든 청크에 start_time/end_time 기록, DB에 매핑
- **장치 대응**: on_device_warning 콜백으로 디스크 부족(100MB 미만), 장치 분리(50회 연속 에러), 마이크/루프백 실패 알림
- **손실 구간**: record_loss()로 시간 범위와 사유를 기록, 숨기지 않음
- **크래시 복구**: recover_meeting()으로 기존 청크 파일에서 트랙 복원

### 02단계 테스트 결과
| 테스트 | 결과 |
|--------|------|
| ChunkWriter 5초 청크 플러시 | ✅ PASSED |
| DB 청크 메타데이터 기록 | ✅ PASSED |
| 크래시 복구 (청크 → 전체 오디오) | ✅ PASSED |
| merge_to_wav 병합 | ✅ PASSED |
| AudioPlayer 로드/탐색 | ✅ PASSED |
| DurableRecorder 복구 | ✅ PASSED |
| 손실 구간 추적 (device_disconnect, overflow) | ✅ PASSED |
| 디스크 공간 체크 | ✅ PASSED |
| 장치 없을 때 RuntimeError | ✅ PASSED |
| 60초 연속 녹음 시뮬레이션 | ✅ PASSED |
| — 청크 수: 13 (5초×12 + 나머지) | ✅ |
| — 시간 드리프트: 0.16초 | ✅ (<1초) |
| — 프로세스 메모리: 58MB | ✅ |
| — DB 청크 기록 일치 | ✅ |
| — 복원 duration 일치 | ✅ |

### 미해결 사항
- 실제 마이크+시스템 동시 녹음 실물 테스트는 03단계 UI 연동 시 수행
- WAV/MP3/M4A 가져오기 기능은 07단계 UI에서 구현
- 1시간/3시간 실물 연속 녹음 테스트는 UI 완성 후 수행
- 마이크 스피커 에코 중복 검출은 04단계(화자분리)와 연동

## 03단계 구현 내용

### 변경/추가 파일
| 파일 | 역할 |
|------|------|
| `stt/__init__.py` | 패키지 초기화 |
| `stt/audio_loader.py` | WAV/numpy 로딩 (av 완전 우회, scipy 기반) |
| `stt/precision_stt.py` | 정밀 STT: large-v3, word_timestamps, DB 연동 |
| `stt/realtime_stt.py` | 실시간 STT: base, 무음 감지, 누적 텍스트, preload |
| `stt/dictionary.py` | 용어 사전: JSON 파일, 정규식 치환, CRUD |

### 주요 설계 결정
- **기존 transcriber.py 보존**: 하위 호환성 유지, 새 모듈은 `stt/` 패키지로 분리
- **한/영 자동 감지**: language=None 시 Whisper가 자동 감지 (기존 "ko" 고정 → 제거)
- **정밀 STT**: beam_size=5, best_of=5, word_timestamps=True, condition_on_previous_text=True
- **실시간 STT**: beam_size=1, best_of=1 (속도 우선), 무음(RMS < 0.005) 및 짧은 오디오(< 0.1초) 자동 거부
- **모델 프리로드**: 녹음 시작 전 메인 스레드에서 로드 → 녹음 중 QThread에서 segfault 방지
- **용어 사전**: JSON 파일 (`~/.meeting-recorder/dictionary.json`), 길이순 정렬 → 긴 단어 우선 치환
- **audio_loader 분리**: av 라이브러리 의존 완전 제거, scipy 단일 경로

### 03단계 테스트 결과
| 테스트 | 결과 |
|--------|------|
| 용어 사전 추가/삭제/영속성/import | ✅ PASSED |
| 용어 사전 텍스트 치환 (클로드→Claude 등) | ✅ PASSED |
| audio_loader WAV 16kHz 로드 | ✅ PASSED |
| audio_loader 48kHz → 16kHz 리샘플링 | ✅ PASSED |
| RealtimeSTT 무음 거부 | ✅ PASSED |
| RealtimeSTT 짧은 오디오 거부 | ✅ PASSED |
| RealtimeSTT 누적 텍스트 초기화 | ✅ PASSED |
| RealtimeSTT 모델 로드 + 전사 파이프라인 | ✅ PASSED |
| PrecisionSTT import/생성 | ✅ PASSED |
| 용어 사전 + STT 연동 | ✅ PASSED |
| 01단계 회귀: DB, 상태머신, 리소스 모니터 | ✅ PASSED |
| 02단계 회귀: ChunkWriter | ✅ PASSED |

### 미해결 사항
- 03번 스펙 파일이 누락됨 → 가이드(00)와 04/05 문서에서 요구사항 도출
- 실제 한국어/영어 혼용 음성 파일로 정확도 측정은 UI 연동 후 수행
- PrecisionSTT large-v3 모델 첫 로드 시 ~3GB 다운로드 필요

## 04단계 구현 내용

### 변경/추가 파일
| 파일 | 역할 |
|------|------|
| `diarization/__init__.py` | 패키지 초기화 |
| `diarization/speaker.py` | SpeakerDiarizer: ECAPA-TDNN 임베딩 + AgglomerativeClustering |
| `diarization/script_manager.py` | ScriptManager: STT+화자 통합, 사용자 수정 보호, 안전 재전사 |

### 주요 설계 결정
- **SpeechBrain ECAPA-TDNN 선택**: pyannote은 HF 토큰 필요 + GPU 추천, resemblyzer는 webrtcvad 빌드 실패 → SpeechBrain (Apache 2.0, CPU 가능, 오프라인)
- **Windows 심볼릭 링크 우회**: SpeechBrain이 symlink_to 사용 → 개발자 모드 없이도 동작하도록 copy fallback 패치
- **마이크 트랙 = 참석자 1**: mic 트랙은 항상 본인, system 트랙만 클러스터링으로 화자 구분
- **3초 세그먼트 임베딩**: 3초 단위 오디오에서 192차원 d-vector 추출, 무음 세그먼트 자동 스킵
- **화자 수 자동 추정**: 코사인 거리 기반 (< 0.3 → 1명, < 0.5 → 2명, < 0.7 → 3명)
- **트랙 병합 + 겹침 감지**: mic/system 세그먼트 시간순 정렬, 다른 트랙 간 시간 겹침 시 overlap=True
- **사용자 수정 보호**: is_user_edited/is_confirmed 플래그로 재전사 시 사용자 수정본 보존
- **안전 재전사 (safe_update_stt)**: 사용자 수정/확정된 발화는 건너뛰고 나머지만 갱신

### 04단계 테스트 결과
| 테스트 | 결과 |
|--------|------|
| SpeechBrain ECAPA-TDNN 모델 로드 | ✅ PASSED |
| Windows symlink→copy fallback | ✅ PASSED |
| 마이크 트랙 → 참석자 1 (단일 세그먼트) | ✅ PASSED |
| 시스템 트랙 화자 분리 (2명 감지) | ✅ PASSED |
| 트랙 병합 (mic+system 시간순) | ✅ PASSED |
| ScriptManager build_script (STT+화자 통합) | ✅ PASSED |
| 사용자 수정 보호 (safe_update_stt) | ✅ PASSED |
| 화자 이름 수정 (rename_speaker) | ✅ PASSED |
| 01단계 회귀: 상태머신 | ✅ PASSED |
| 02단계 회귀: ChunkWriter | ✅ PASSED |
| 03단계 회귀: 용어사전 | ✅ PASSED |

### 미해결 사항
- 실제 다화자 음성 파일로 화자 분리 정확도 측정은 UI 연동 후 수행
- 화자 "재학습" (사용자가 올바른 화자를 지정하면 임베딩 프로필에 반영) — 향후 개선
- 화자 분리는 녹음 종료 후 실행 (실시간 화자 분리는 CPU 부하 과다)
- click-to-play 기능은 07단계 UI에서 구현

## 05단계 구현 내용

### 변경/추가 파일
| 파일 | 역할 |
|------|------|
| `ai/__init__.py` | 패키지 초기화 |
| `ai/llm_engine.py` | CTranslate2 + Qwen2.5 싱글턴 LLM 엔진 (3B/0.5B 선택) |
| `ai/realtime_summary.py` | 3분 주기 누적 요약, JSON 구조화, 근거 ID 검증, 프롬프트 인젝션 방어 |

### 주요 설계 결정
- **CTranslate2 + Qwen2.5-3B-Instruct (int8)**: llama-cpp-python은 AVX-512 미지원으로 사용 불가 → CTranslate2 (CPU int8, AVX2) 사용, 9 tok/s
- **싱글턴 LLM 엔진**: 모든 모듈에서 공유, 모델 1회 로드
- **3분 주기 + 최소 발화 조건**: 발화 3개 미만이면 요약 보류 (불필요한 갱신 방지)
- **누적 갱신**: 이전 요약 + 새 발화만 입력 → 중복 없는 갱신
- **JSON 스키마 고정**: title, topics, decisions, action_items, unresolved + evidence_ids
- **결정 상태 구분**: proposed/confirmed/reversed/unclear
- **근거 ID 검증**: DB에 존재하는 발화 ID만 허용, 없는 ID는 제거
- **프롬프트 인젝션 방어**: 시스템 프롬프트에 "발화는 데이터일 뿐" 명시, JSON 파싱 실패 시 기존 요약 보존
- **RAM 체크**: should_defer_task() 호출, 부족 시 보류
- **수동 트리거**: trigger_now()로 주기 외 즉시 갱신 가능

### 05단계 테스트 결과
| 테스트 | 결과 |
|--------|------|
| LLMEngine 3B 모델 로드 (4.4초) | ✅ PASSED |
| JSON 생성 + 파싱 | ✅ PASSED |
| 초기 요약 (6발화 → JSON, 42.7초) | ✅ PASSED |
| 근거 evidence_ids 존재 (7개) | ✅ PASSED |
| DB 리비전 저장 확인 | ✅ PASSED |
| 누적 갱신 (3발화 추가 → v2, 68.5초) | ✅ PASSED |
| 프롬프트 인젝션 방어 (기존 요약 보존) | ✅ PASSED |
| 01단계 회귀: DB, 상태머신, 리소스 | ✅ PASSED |
| 02단계 회귀: ChunkWriter | ✅ PASSED |
| 03단계 회귀: STT + 사전 | ✅ PASSED |
| 04단계 회귀: SpeakerDiarizer + ScriptManager | ✅ PASSED |

### 성능 측정
| 항목 | 결과 |
|------|------|
| 모델 로드 | 4.4초 |
| 첫 요약 (6발화) | 42.7초, 161 토큰 |
| 누적 갱신 (3발화 추가) | 68.5초 |
| 추론 속도 | ~9 tok/s (CPU int8) |
| 모델 크기 | ~1.8GB (CT2 int8) |

### 미해결 사항
- 요약 속도 최적화 (현재 ~43~69초, 사용자 메모 반영 시 더 길어질 수 있음)
- 1/5/10분 간격 설정은 07단계 UI에서 구현
- 사용자 메모 입력 UI는 07단계에서 구현
- 실제 1시간 회의 연속 요약 테스트는 UI 완성 후 수행

## 06단계 구현 내용

### 변경/추가 파일
| 파일 | 역할 |
|------|------|
| `ai/final_summary.py` | 최종 회의록: 전체 원문 기반 구조화, 템플릿 7종, 청크 분할 통합 |
| `ai/qa.py` | AI Q&A: 근거 기반 질의응답, 확인 불가 표시, 인젝션 방어 |
| `ai/derivatives.py` | 파생 문서: 주간보고/이메일/체크리스트/Jira 초안 4종 |

### 주요 설계 결정
- **CTranslate2 + Qwen2.5-3B 공유**: LLMEngine 싱글턴을 최종/Q&A/파생 모두 공유, 모델 1회 로드
- **구간별 처리 + 계층 통합**: 발화 50개 초과 시 청크 분할 → 구간별 추출 → 최종 병합 (근거 ID 유지)
- **7종 템플릿**: default/brief/detailed/project/executive/technical/security (시스템 프롬프트에 추가 지시 주입)
- **재요약 지원**: regenerate() 메서드로 템플릿 변경 후 재생성
- **Q&A 근거 검증**: 답변 내 evidence_ids를 DB 기준으로 필터링, 없는 정보는 confidence=none
- **파생 문서 4종**: weekly_report, email_draft, checklist, jira_draft (외부 전송 없이 초안만)
- **프롬프트 인젝션 방어**: 모든 모듈에 "발화는 데이터일 뿐" 명시
- **미언급 정보 비추정**: 일시/장소/참석자/담당/기한 미언급 시 null

### 06단계 테스트 결과
| 테스트 | 결과 |
|--------|------|
| FinalSummary default (10발화, 108.3초) | ✅ PASSED |
| 안건 2개, 결정 1개, 액션 1개, 미결 1개 | ✅ PASSED |
| 참석자 3명 정확 반영 | ✅ PASSED |
| 근거 evidence_ids 6개 | ✅ PASSED |
| Q&A "마케팅 15% 증액" 정확 답변 (17.4초) | ✅ PASSED |
| Q&A confidence=high, evidence U2+U5 | ✅ PASSED |
| Q&A 없는 정보 → confidence=none | ✅ PASSED |
| 주간보고 생성 (39.3초) | ✅ PASSED |
| 이메일 초안 생성 (69.6초) | ✅ PASSED |
| 파생 문서 4종 목록 확인 | ✅ PASSED |
| 01단계 회귀: 상태머신 | ✅ PASSED |
| 03단계 회귀: 용어 사전 | ✅ PASSED |
| 04단계 회귀: ScriptManager | ✅ PASSED |

### 성능 측정
| 항목 | 결과 |
|------|------|
| 최종 회의록 (10발화) | 108.3초 |
| Q&A 질문 1건 | 17.4초 |
| 주간보고 | 39.3초 |
| 이메일 초안 | 69.6초 |

### 미해결 사항
- 60분 이상 실제 회의 테스트는 UI 완성 후 수행
- 사용자 편집 보존은 ScriptManager와 연동 (04단계에서 구현 완료)
- 결정/조치 클릭 → 스크립트 이동은 07단계 UI에서 구현

## 07단계 구현 내용

### 변경/추가 파일
| 파일 | 역할 |
|------|------|
| `app.py` | 메인 엔트리포인트 (기존 main.py 대체) |
| `ui/__init__.py` | UI 패키지 |
| `ui/theme.py` | Notion 스타일 다크 테마 (5615자 CSS) |
| `ui/sidebar.py` | 사이드바: 새 회의, 검색, 필터(전체/최근/즐겨찾기), 우클릭 메뉴 |
| `ui/meeting_panel.py` | 중앙 패널: 녹음 제어, 녹취록/요약/Q&A/파생문서 탭 |
| `ui/export_panel.py` | 내보내기: HTML/Markdown/TXT/CSV/DOCX/PDF 6종 |

### 주요 설계 결정
- **Notion 스타일 레이아웃**: 왼쪽 사이드바 (260px) + 중앙 콘텐츠, 다크 테마 (#191919)
- **01~06단계 모듈 통합**: DurableRecorder, RealtimeSTT, PrecisionSTT, SpeakerDiarizer, FinalSummary, MeetingQA, DerivativeGenerator 모두 연동
- **4탭 구조**: 녹취록, AI 요약 (HTML 렌더링), AI Q&A (실시간 질의), 파생 문서 (4종 버튼)
- **내보내기 6종**: HTML (한/영 혼용), Markdown, TXT, CSV (조치사항+녹취록), DOCX (python-docx, 한국어 글꼴), PDF (weasyprint 의존)
- **데이터 관리**: ZIP 백업/복원, 회의별 삭제 (오디오 포함), 즐겨찾기 토글
- **녹음 중 창 닫기 보호**: closeEvent에서 경고 → 녹음 중지 → 저장
- **실시간 전사**: 녹음 중 5초마다 RealtimeSTT로 텍스트 표시
- **후처리 파이프라인**: 녹음 중지 → 정밀 STT → 화자 분리 → 최종 회의록 자동 생성
- **확대/축소**: Ctrl+=/Ctrl-/Ctrl+0

### 07단계 테스트 결과
| 테스트 | 결과 |
|--------|------|
| Theme CSS 로딩 (5615자) | ✅ PASSED |
| UI 모듈 임포트 (sidebar, meeting_panel, export_panel) | ✅ PASSED |
| HTML 내보내기 (한/영 혼용, 2019 bytes) | ✅ PASSED |
| Markdown 내보내기 (657 bytes) | ✅ PASSED |
| TXT 내보내기 (299 bytes) | ✅ PASSED |
| CSV 내보내기 (342 bytes) | ✅ PASSED |
| DOCX 내보내기 (37296 bytes, 한국어/영어) | ✅ PASSED |
| 백업 ZIP 생성/읽기 | ✅ PASSED |
| 검색 (제목 필터링) | ✅ PASSED |
| 즐겨찾기 토글 | ✅ PASSED |
| 회의 삭제 | ✅ PASSED |
| 01단계 회귀: 상태머신 | ✅ PASSED |
| 03단계 회귀: 용어 사전 | ✅ PASSED |
| 04단계 회귀: ScriptManager | ✅ PASSED |
| GUI 실행 및 정상 종료 | ✅ PASSED |

### 미해결 사항
- PDF 내보내기는 weasyprint 별도 설치 필요 (GTK 의존성)
- 근거 클릭 → 녹음 위치 이동은 UI 연동 추가 필요
- 60분 이상 연속 녹음 UI 테스트 미수행

## 08단계 구현 내용

### 변경/추가 파일
| 파일 | 역할 |
|------|------|
| `security/__init__.py` | 보안 패키지 |
| `security/encryption.py` | DPAPI 마스터 키 + AES-256-GCM 파일/바이트 암호화, SHA-256 체크섬, 안전 삭제 |
| `security/network_guard.py` | 외부 통신 차단 검증, 루프백 바인딩 확인 |
| `build_exe.spec` | PyInstaller 빌드 설정 |

### 주요 설계 결정
- **DPAPI 마스터 키**: Windows 사용자 계정으로 보호된 AES-256 마스터 키 생성/저장 (`~/.meeting-recorder/.keys/master.dpapi`)
- **AES-256-GCM**: 12바이트 nonce + 인증 태그, 파일 헤더 `MR_ENC\x01`
- **안전 삭제**: 파일 내용을 랜덤 데이터로 덮어쓴 후 삭제 (SSD 완전 삭제는 보장 불가, 스펙 준수)
- **네트워크 가드**: API 엔드포인트 연결 시도로 차단 상태 확인 + netstat 외부 바인딩 감지
- **PyInstaller EXE**: `console=False` (GUI 앱), 불필요한 CUDA/학습용 파일 제거 (970MB -> 795MB)
- **PyQt6 addAction 호환**: QAction 객체 명시 생성으로 PyInstaller 패키징 환경에서의 오버로드 에러 해결

### 08단계 테스트 결과
| 테스트 | 결과 |
|--------|------|
| DPAPI 마스터 키 초기화 | ✅ PASSED |
| 파일 암호화/복호화 (320KB WAV) | ✅ PASSED |
| 바이트 암호화/복호화 | ✅ PASSED |
| SHA-256 체크섬 검증 | ✅ PASSED |
| 안전 삭제 | ✅ PASSED |
| 네트워크 가드 모듈 | ✅ PASSED |
| DB 500발화 삽입 (0.21초) | ✅ PASSED |
| DB 500발화 읽기 (0.004초) | ✅ PASSED |
| HTML 내보내기 500발화 (0.00초, 62KB) | ✅ PASSED |
| DOCX 내보내기 500발화 (0.39초, 39KB) | ✅ PASSED |
| 10MB 암호화/복호화 (0.02초/0.02초) | ✅ PASSED |
| 메모리 사용량 (28.9→46.4MB, +17.5MB) | ✅ PASSED |
| PyInstaller EXE 빌드 | ✅ PASSED |
| EXE 실행 (MainWindowTitle: "Meeting Recorder") | ✅ PASSED |
| 01단계 회귀: 상태머신 | ✅ PASSED |
| 03단계 회귀: 용어 사전 | ✅ PASSED |
| 04단계 회귀: ScriptManager | ✅ PASSED |
| 07단계 회귀: UI 임포트 | ✅ PASSED |
| 전체 01~08 통합 임포트 테스트 | ✅ PASSED |

### 성능 측정
| 항목 | 결과 |
|------|------|
| DB 500발화 삽입 | 0.21초 |
| DB 500발화 읽기 | 0.004초 |
| 10MB 암호화 | 0.02초 |
| 10MB 복호화 | 0.02초 |
| HTML 500발화 | 0.00초 |
| DOCX 500발화 | 0.39초 |
| EXE 배포 크기 | ~795MB (모델 별도) |

### 미해결 사항 / 알려진 제한
- 오프라인 환경에서 네트워크 차단 재검증 필요 (현재 인터넷 연결 상태)
- PDF 내보내기는 weasyprint + GTK 별도 설치 필요
- EXE에 AI 모델 미포함 (별도 오프라인 모델팩 제공 필요, ~5GB)
- 코드서명 미적용: SmartScreen 경고 가능
- 1시간/3시간 연속 녹음 실물 테스트 미수행 (UI 테스트)
- SSD 물리적 완전 삭제 보장 불가 (스펙에서 인정)

## 최종 프로젝트 구조
```
meeting-recorder/
├── app.py              메인 엔트리포인트 (Notion형 UI)
├── build_exe.spec      PyInstaller 빌드 설정
├── requirements.txt    의존성
├── core/
│   ├── database.py         SQLite WAL, 7 테이블
│   ├── state_machine.py    상태 전이
│   └── resource_monitor.py 리소스 프로필
├── audio/
│   ├── chunk_writer.py     5초 WAV 청크, MD5 체크섬
│   ├── recorder.py         DurableRecorder (별도 트랙)
│   └── player.py           재생/탐색
├── stt/
│   ├── audio_loader.py     scipy WAV 로더
│   ├── precision_stt.py    large-v3, 한/영 자동 감지
│   ├── realtime_stt.py     base, 실시간 전사
│   └── dictionary.py       용어 사전
├── diarization/
│   ├── speaker.py          ECAPA-TDNN 화자 분리
│   └── script_manager.py   STT+화자 통합
├── ai/
│   ├── llm_engine.py       CTranslate2 Qwen2.5-3B 싱글턴
│   ├── realtime_summary.py 3분 주기 누적 요약
│   ├── final_summary.py    최종 회의록 7종 템플릿
│   ├── qa.py               AI 질의응답
│   └── derivatives.py      파생 문서 4종
├── security/
│   ├── encryption.py       DPAPI + AES-256-GCM
│   └── network_guard.py    외부 통신 차단 검증
├── ui/
│   ├── theme.py            Notion 다크 테마
│   ├── sidebar.py          사이드바
│   ├── meeting_panel.py    중앙 4탭 패널
│   └── export_panel.py     내보내기 6종
└── dist/MeetingRecorder/
    └── MeetingRecorder.exe EXE 배포 (~795MB)
```

## 전체 단계별 완료 현황
| 단계 | 주제 | 상태 |
|------|------|------|
| 01 | 아키텍처/DB/상태머신/리소스 | ✅ 완료 |
| 02 | 녹음 엔진 (별도 트랙, 크래시 복구) | ✅ 완료 |
| 03 | STT (한/영 자동 감지, 용어 사전) | ✅ 완료 |
| 04 | 화자 분리 (ECAPA-TDNN) | ✅ 완료 |
| 05 | 실시간 누적 요약 (3분 주기) | ✅ 완료 |
| 06 | 최종 회의록/Q&A/파생 문서 | ✅ 완료 |
| 07 | Notion형 UI/내보내기/백업 | ✅ 완료 |
| 08 | 보안/성능/EXE 배포 | ✅ 완료 |
