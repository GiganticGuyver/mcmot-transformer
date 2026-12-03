# 음성 업무보고 자동 메일러 (voice_work_report)

말로 길게 풀어놓은 업무 내용을 **제목 / 요점 / 상세업무내역**으로 정리해 지정된 메일 주소로 자동 발송합니다.

## 1. 데이터 흐름

```
[마이크 녹음 / 오디오 파일 / 텍스트]
        │
        ▼
 ① STT: faster-whisper (로컬 실행, 음성 원본은 외부로 전송되지 않음)
        │  transcript(텍스트)
        ▼
 ② 요약: Claude API (claude-opus-5-5, 구조화 출력 → WorkReport 스키마로 검증)
        │  {title, key_points[], details[{task, description, status}]}
        ▼
 ③ 로컬 보관: reports/report_YYYYMMDD_HHMMSS.json (권한 600, 발송 실패 대비)
        │
        ▼
 ④ 메일: SMTP (STARTTLS 587 / SSL 465) → 텍스트 + HTML 본문
```

| 모듈 | 역할 |
|---|---|
| `recorder.py` | 마이크 녹음 (Enter로 종료, 최대 30분) |
| `transcriber.py` | 음성 → 텍스트 (한국어, VAD로 무음 제거) |
| `summarizer.py` | Claude 호출, Pydantic 스키마 검증, 거절/잘림/API 오류 처리 |
| `mailer.py` | 메일 본문 렌더링(HTML 이스케이프), SMTP 발송 |
| `config.py` | 환경변수 로딩·검증 (비밀번호는 repr/로그에 노출 안 됨) |
| `__main__.py` | CLI |

## 2. 설치

```bash
cd voice_work_report
pip install -r requirements.txt
cp .env.example .env      # 값 입력 (절대 커밋 금지, .gitignore 처리됨)
```

- **Claude 인증**: `ant auth login` (브라우저 로그인) 또는 `.env`에 `ANTHROPIC_API_KEY` 설정
- **Gmail 사용 시**: 구글 계정 2단계 인증 → "앱 비밀번호" 발급 → `SMTP_PASSWORD`에 입력
  (회사 메일은 사내 SMTP 서버 주소/포트로 변경)
- 마이크 녹음 기능은 OS에 PortAudio가 필요할 수 있습니다 (Ubuntu: `apt install libportaudio2`).

## 3. 사용법 (저장소 루트에서 실행)

```bash
# 마이크로 바로 말하고 Enter → 요약 확인 → y 입력 시 발송
python -m voice_work_report --record

# 휴대폰 녹음 파일 사용
python -m voice_work_report --audio 오늘업무.m4a

# 발송 없이 결과만 확인 (처음 설정 시 권장)
python -m voice_work_report --audio 오늘업무.m4a --dry-run

# 수신자 임시 변경, 확인 없이 즉시 발송 (스케줄러/자동화용)
python -m voice_work_report --audio memo.m4a --to boss@company.com -y

# 텍스트 입력 (STT 생략)
echo "오늘은 A사 제안서를 마무리했고..." | python -m voice_work_report --text - --dry-run
```

종료 코드: `0` 성공, `1` 사용자가 발송 취소, `2` 설정/STT/요약/메일 오류, `130` 중단.

### 메일 예시

```
제목: [업무보고] 2026-12-03 A사 제안서 제출 및 서버 이전 진행

■ 요점
  1. A사 제안서 최종본 제출 완료
  2. 서버 이전 작업 70% 진행, 금요일 완료 예정
■ 상세 업무 내역
  1. [완료] A사 제안서 - 가격표 수정 반영 후 최종본 제출함
  2. [진행중] 서버 이전 - DB 마이그레이션 완료, 애플리케이션 이전 진행 중
```

## 4. 아키텍처 검토 (성능 · 보안 · 확장성 · 비용)

| 관점 | 설계 내용 |
|---|---|
| **성능** | STT는 로컬 실행(CPU에서 `small` 모델 기준 5분 음성 ≈ 1~2분, GPU 시 수 초). 정확도가 더 필요하면 `WHISPER_MODEL=medium`/`large-v3`. 요약은 1회 API 호출(수 초~수십 초). |
| **보안** | 음성 원본은 외부 전송 없음. 모든 비밀값은 환경변수. 메일 헤더 인젝션 차단(수신자·제목 개행 제거/거부), HTML 본문 전부 이스케이프(XSS 방지), TLS 인증서 검증, 녹음 임시파일 자동 삭제, 보관 파일 권한 600. 프롬프트 인젝션 대비 transcript를 태그로 격리하고 지시문 무시 규칙 적용. |
| **확장성** | 모듈 분리로 STT 엔진(사내 STT, 클라우드 STT)이나 발송 채널(Slack, Teams, 그룹웨어 API) 교체가 쉬움. `-y` 옵션으로 cron/작업 스케줄러에 연결 가능. |
| **비용** | STT 무료(로컬). Claude Opus 5.5 기준 5분 분량 보고 1건당 약 $0.03~0.08 (입력 $4 / 출력 $20 per 1M 토큰). 하루 1건 × 20일 ≈ 월 $1~2 수준. 비용을 더 줄이려면 `CLAUDE_MODEL=claude-sonnet-5-5`로 변경 후 품질 확인. |

## 5. 테스트

```bash
python -m pytest voice_work_report/tests -q
```

외부 API·SMTP는 mock 처리되어 있어 인증 정보 없이 실행됩니다.

## 6. 운영 시 유의사항

- 업무 내용이 Anthropic API로 전송됩니다. 사내 보안 정책(기밀 등급 정보 포함 여부)을 사전에 확인하세요.
- AI 요약이므로 처음 몇 주는 `--dry-run` 또는 발송 전 확인 프롬프트로 내용을 검토하는 것을 권장합니다.
- 발송에 실패해도 결과는 `reports/`에 보관되므로 재작성 없이 복구할 수 있습니다.
