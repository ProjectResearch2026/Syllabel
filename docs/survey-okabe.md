# Syllabel システム調査メモ(okabe)

## 1. このメモについて

| 項目 | 内容 |
|---|---|
| 目的 | (1) 開発に参加するためのシステム全体の把握、(2) 担当予定の3機能(時間割の組み立て・アシスタント / シラバス検索・シラバスチャット / 成績表 PDF の取り込み・マイデータ)の下調べ、(3) 問題点・改善点の洗い出し |
| 調査日 | 2026-12-03 |
| 対象 | コミット `b4cfef7`(master の先頭。`okabe/dev` はここから分岐) |
| 方法 | README・要件定義書・設計書・`frontend/AGENTS.md` を読み、backend / frontend / データの全ファイルを走査した。§9 に挙げた問題点はすべてソースの該当行を直接確認している。backend の pytest と frontend の lint・build をこの環境で実行した(§8) |
| 立場 | 本メモは**調査の記録**であり、設計の正本ではない。正本は `docs/requirements.md` と `docs/design.md`(+ `docs/design/01-07`)。食い違いがあれば設計書を優先し、本メモを直す |
| 修正 | §9 の問題点は**修正していない**。一覧化のみ |

## 2. システムの全体像

**何をするか。** 龍谷大学先端理工学部の学生向けの履修登録支援 AI チャットボット。成績表 PDF から学年・課程・既修得科目を読み取り、卒業要件・CAP 制・開講曜日時限を踏まえて次学期の時間割を提案し、シラバスについての質問に答える。龍谷大学プロジェクトリサーチの成果物で、龍谷祭での展示が当面のゴールのプロトタイプ。

**2ホスト構成**(設計§1、§3)。

```
学生のブラウザ
   │ HTTPS(TLS 終端は教員側の入口)
   ▼
[公開 VM: rootless Podman + Quadlet, x86_64]
   gateway(Caddy :8080)
     ├ /syllabel, /syllabel/*   → frontend(Next.js :3000)
     └ /syllabel/api/*          → backend(FastAPI :8000)  ※ /syllabel を剥がして転送
                                      │
                                      │ HTTPS + Bearer トークン(トークンゲートウェイ。教員側管理。利用ログ100日)
                                      ▼
[DGX Spark: Docker, arm64, すべて loopback 待受]
   ★1 vllm(Qwen3.8-27B-FP8, OpenAI 互換 API)
   ★2 api-clean + postgres-clean(シラバス DB。別リポジトリ syllabus_backend のフォーク)
```

- 学外のクラウド AI は使わない。唯一の学外通信は openBD(書誌。ISBN だけを送る)。
- api-clean は公開しない。シラバス情報は backend が中継して返す。
- `docker-compose.yml` は DGX Spark 側の vllm だけを定義している。backend・frontend・gateway は公開 VM の Quadlet ユニット(**リポジトリ管理外**)で動く。

**プライバシー設計**(要件§5、設計§9)。認証を持たない代わりに、学生データをサーバに残さない。

- 学生プロファイル・対話履歴は Zustand(persist なし)でブラウザのメモリにだけ置く。リロードで消える。
- backend に DB は無い。受け取った学生データはプロンプトの組み立てにだけ使い、永続化もログ記録もしない。
- PDF の解析はブラウザ内で完結し、ファイルをサーバへ送らない。学籍番号は意図的に抽出しない。
- プロンプトには氏名・学籍番号・成績の評価・GPA・修得済み科目の一覧を入れない。要件充足の判定結果だけを渡す(要件§5.5)。
- ただし LLM へのプロンプトと応答、シラバス検索の条件と結果は、学内トークンゲートウェイに100日間記録され、本サービスの管理外(要件§5.2)。

## 3. リポジトリの歩き方

### 3.1 ディレクトリ

| パス | 中身 |
|---|---|
| `backend/` | FastAPI + PydanticAI。API・エージェント・履修要項データ層・時間割の組み立て |
| `frontend/` | Next.js 16(App Router)。画面と PDF 解析 |
| `curricula/admission-<年>/` | 履修要項(入学年度 × 課程)の YAML。入学年度で決まって変わらないデータ |
| `offerings/<開講年度>/admission-<年>/` | 科目名 → シラバスコード。開講年度ごとに変わるデータ |
| `docs/` | 要件定義書・設計書・各種ルール |
| `ui-ux/` | デザイントークン(`DESIGN.md`)、画面設計(`.pen`、中身は JSON)、ロゴ |
| `scripts/dev.sh` | ローカル開発(backend + frontend を同時起動。api-clean の死活を先に確認) |
| `docker-compose.yml` | DGX Spark の vllm |

### 3.2 読む順番(新規参加者向け)

1. `README.md` — 全体像、環境変数、ローカル環境の立て方、実装状況
2. `docs/requirements.md` — 要件。特に §4(機能)と §5(プライバシー)
3. `docs/design.md` — §番号とファイルの対応表(0.3)と改訂履歴。**コード中の `§x.y` 参照はこの表でファイルを引く**
4. `docs/design/01-architecture.md` → `02-deployment.md` → `03-components.md` → `04-data.md` → `05-interfaces.md`
5. `frontend/AGENTS.md`(`CLAUDE.md` はこれを読み込むだけ) — frontend の規約と「変更してはならない制約」
6. コード。backend は `app/main.py` → `app/api/*.py` → 呼ばれる先、frontend は `app/layout.tsx` → `app/<page>/page.tsx` → `_components/` → `lib/`

### 3.3 開発ルール

| 項目 | 規則 | 出典 |
|---|---|---|
| ブランチ名 | `<担当者>/<種別>/<内容>`(例: `shimizu/feature/chat-agent`) | README「開発ルール」(**`docs/format/` には無い**) |
| コミットメッセージ | 細かい規則は設けない。何を変えたかが分かる短い要約を日本語で書く。prefix は任意 | `docs/format/commit_rule.md` |
| 命名 | 周りのコードと言語・フレームワークの慣習に合わせる | `docs/format/naming_rule.md` |
| 設計書 | 実装前に該当する節を読む。設計と食い違う実装を入れるなら設計書も同じ PR で更新する | README |
| 改訂履歴 | `docs/design.md` の既存の行は書き換えない | `docs/design.md` |

### 3.4 ローカル環境

README「ローカル開発環境」のとおり。要点だけ。

- シラバス検索・講義詳細・タグ表示までは手元で実データで動く(別リポジトリ `syllabus_backend` を立てて api-clean を `localhost:5050` に出す)。
- vllm は手元に立てないので、**チャットと時間割の提案は実機でしか確かめられない**(`backend/scripts/smoke_*.py`)。
- frontend だけ触るなら `BACKEND_ORIGIN="https://<公開ホスト>/syllabel" npm run dev` で backend も不要。

## 4. backend の構造

### 4.1 モジュール

| パス | 役割 |
|---|---|
| `app/main.py` | FastAPI 本体。lifespan で `get_curricula()` を1度呼び、ルータ4本を登録。`/healthz` と `/api/healthz` |
| `app/settings.py` | pydantic-settings。環境変数と `backend/.env` |
| `app/api/syllabus.py` | api-clean の中継(検索・詳細・値マスタ)と `/course-targets`(シラバスコード → 対象課程) |
| `app/api/chat_syllabus.py` | シラバスチャット(SSE)。システムプロンプト `_SYLLABUS_PROMPT` もここ |
| `app/api/curricula.py` | 履修要項の科目部分の参照(ETag)と卒業要件の充足判定 `POST /api/requirements` |
| `app/api/timetable.py` | 時間割の組み立て・確認・アシスタント(SSE) |
| `app/api/agent_stream.py` | PydanticAI の実行イベントを SSE の行に変換する共通処理。冒頭 docstring にイベントの表 |
| `app/api/sse.py` | `data: {json}\n\n` の書式と `StreamingResponse` のヘッダ |
| `app/agents/__init__.py` | vllm 用モデルの生成 `build_model()`、トークンを貸し出す `ModelPool`、推論設定 `chat_model_settings()` |
| `app/agents/chat_agent.py` | シラバスチャットのエージェント |
| `app/agents/timetable_assistant.py` | 時間割アシスタントのエージェント。`INSTRUCTIONS` と `build_timetable` ツール |
| `app/agents/course_tools.py` | 両エージェント共用のツール `search_courses` / `get_course` |
| `app/agents/tools.py` | api-clean の httpx クライアント(`search_syllabi` / `get_syllabus` / `get_masters`) |
| `app/agents/instructor_name.py` | 教員名の表記ゆれ補正(frontend の `spellInstructorName()` と同じ規則) |
| `app/agents/title_search.py` | 科目名の正規化と一致判定(frontend の `lib/titleSearch.ts` と同じ規則) |
| `app/curricula/loader.py` | `curricula/` と `offerings/` の YAML 読み込みと構造検査 |
| `app/curricula/merge.py` | 課程・教養・他課程を1課程分にマージし整合性を検査 |
| `app/curricula/requirements.py` | 卒業要件の充足判定 `judge()`(純関数) |
| `app/curricula/titles.py` | `normalize_title()`(frontend の `normalizeTitle()` と同じ規則) |
| `app/schemas/*.py` | Pydantic モデル(curriculum / offering / student / proposal / chat)。YAML は `extra="forbid"` |
| `app/timetable/context.py` | 学生1人・1学期分の材料 `StudentContext` の構築 |
| `app/timetable/offerings.py` | 開講クラスと対象課程を api-clean から一括取得し期限付きで保持(`Catalog`) |
| `app/timetable/candidates.py` | 候補科目の選定、開講クラスとの結び付け、先修条件 |
| `app/timetable/builder.py` | 時間割の組み立て(**LLM を呼ばない決定的なアルゴリズム**) |
| `app/timetable/report.py` | 組み立て結果の説明 `Report` / `Step` と要約文 |
| `app/timetable/conditions.py` | 全休・避ける時限などの条件 `Conditions` |
| `app/timetable/special.py` | 特別扱いの科目(配当年次に必ず登録する科目など) |
| `app/timetable/facts.py` | プロンプトに入れる【事実】の節の整形 |

### 4.2 エンドポイント(設計§6.1 と一致を確認)

| メソッド | パス | ハンドラ | 形式 |
|---|---|---|---|
| GET | `/healthz`, `/api/healthz` | `main.py` `healthz` | JSON |
| GET | `/api/syllabi` | `api/syllabus.py` `api_search_syllabi` | JSON(api-clean 素通し) |
| GET | `/api/syllabi/{code}` | `api/syllabus.py` `api_get_syllabus` | JSON |
| GET | `/api/masters` | `api/syllabus.py` `api_get_masters` | JSON |
| GET | `/api/course-targets?year=&faculty=` | `api/syllabus.py` `api_course_targets` | JSON(ETag / 304。1時間キャッシュ、期限切れは古い結果を返して裏で再構築) |
| POST | `/api/chat/syllabus` | `api/chat_syllabus.py` `chat_syllabus` | **SSE** |
| POST | `/api/chat/syllabus/{code}` | `api/chat_syllabus.py` `chat_syllabus_by_code` | **SSE** |
| GET | `/api/curricula/{program_code}/{admission_year}` | `api/curricula.py` `get_curriculum` | JSON(ETag / 304。科目レイヤのみ返す) |
| POST | `/api/requirements` | `api/curricula.py` `post_requirements` | JSON(`no-store`) |
| POST | `/api/timetable/build` | `api/timetable.py` `post_build` | JSON(モデルを呼ばない) |
| POST | `/api/timetable/check` | `api/timetable.py` `post_check` | JSON |
| POST | `/api/timetable/assistant` | `api/timetable.py` `post_assistant` | **SSE** |

SSE のイベント(`app/api/agent_stream.py` 冒頭の表、設計§6.1.1): 共通が `delta` / `thinking` / `activity` / `error` / `done`(エラー時も必ず流れる)、時間割アシスタントだけ `build` / `step` / `timetable` / `conditions`。ストリームを開く前の失敗は 404(履修要項なし)/ 400(文脈不足)/ 502(上流不達)で返す(`api/timetable.py` `_context`)。

### 4.3 起動

`app/main.py` の lifespan が `get_curricula()`(`app/curricula/loader.py`、`lru_cache`)を1回呼ぶ。`curricula/admission-<年>/` を年の昇順で走査し、`offerings/<OFFERING_YEAR>/admission-<年>/` だけを読む(過去年度は読まない)。**YAML のパース失敗・スキーマ違反・構造検査違反・マージ後の整合性違反は例外で起動を止める**。`offerings` の `unresolved` が残っているだけなら警告ログで起動は続く。

### 4.4 LLM 層

- モデル: `app/agents/__init__.py` の `_model_for(api_key)` が `OpenAIChatModel(llm_model_id, provider=OpenAIProvider(base_url, api_key))` を作る。推論設定は `chat_model_settings()` が `extra_body.chat_template_kwargs = {enable_thinking: True, reasoning_effort: <設定値>}` を渡す(既定 `low`。設計§6.3.1 の実測で `xhigh` は分単位で伸びた)。
- **トークンの貸し出し(`ModelPool`、同ファイル)**: トークンゲートウェイは同じトークンで生成を1本しか通さず、2本目は `503 busy`。そのため `LLM_API_KEY` にカンマ区切りで並べたトークンごとにモデルを作り、`deque` で貸し出す。`acquire(timeout)` は async context manager で、空きが無ければ Future を作って FIFO で待ち、`llm_wait_seconds`(既定120秒)で `ModelBusyError`。`asyncio.Queue` を使わないのはテストが要求ごとに別の event loop で走るため。
- **実行1回につき1トークン**: `stream_agent()`(`app/api/agent_stream.py`)がプールから借りたモデルを `run_stream_events(..., model=model)` に渡し、ツールを挟んでモデルを何度呼んでも返さない。時間切れは SSE の `error` で「混み合っています」。
- `run_stream()` ではなく `run_stream_events()` を使う理由: `run_stream()` は最初の出力で実行グラフを打ち切るため、ツール呼び出し前に空白だけの本文を出すモデルではツールが実行されない(同ファイル docstring)。
- エージェントの docstring と引数の型が**そのまま LLM への説明**になる(`course_tools.py` `register_course_tools` の docstring)。ツールの引数を変えるときはここを意識する。
- system メッセージは**1本にまとめる**(`timetable_assistant.py` `assistant_instructions()` の docstring)。Qwen のチャットテンプレートが2本目以降の system メッセージを受け付けず、分けると応答が即座に失敗した(#189 で修正)。

### 4.5 履修要項データ層(設計§4.4、§5.1)

```
curricula/<年>/00-liberal-arts.yaml ─┐
curricula/<年>/NN-<課程>.yaml      ─┼→ loader.py(スキーマ検査) → merge.py(1課程分に合成+整合性検査) → MergedCurriculum
curricula/<年>/他課程.yaml         ─┘       ↑ 専門関連科目は他課程ファイルから導出(YAML には書かない)
offerings/2026/<年>/NN-*.yaml ──────────→ LoadedCurriculum.offerings(科目名 → シラバスコード。科目名の文字列一致で結合)
```

- `merge()`(`app/curricula/merge.py`)の順: 自課程の専攻科目 → 教養教育科目(`not_available_to_programs` で除外)→ 他課程の専攻科目を「専門関連科目」として(自課程と同名の科目は除く)。マージ後に要件枠キーの一意性、枠の単位合計、`overflow_to` の参照先、自課程の科目名の一意性、先修条件の参照先を検査する。
- `judge()`(`app/curricula/requirements.py`)が卒業要件の充足判定。合格(`passed`)だけを数え、重複・随意・履修要項に無い科目は理由付きで「算入しない」に回し、`credit_caps` を適用し、起点の枠から `overflow_to` をたどって割り当てる。`entry_slot_keys()` は組み立て側が「科目を足したらどの枠に入るか」を同じ規則で見積もるためのもの。
- 科目区分(必修 / 選択必修 / 選択)は api-clean から取れない(`syllabus_attribute` が空。設計§13)。**YAML が科目区分の唯一の情報源**。

### 4.6 api-clean の中継

- `app/agents/tools.py` の `_get_client()` が `lru_cache` された1つの `httpx.AsyncClient` を使い回す。`API_CLEAN_API_KEY` が空なら `Authorization` ヘッダ自体を付けない。
- REST の `/api/syllabi` は素通し。教員名の表記ゆれ補正(`search_syllabi_by_instructor`、0件のときだけ引き直す)はエージェントのツール側だけが使う。
- 上流の 404 は 404 に、それ以外の HTTP エラーと接続エラーは 502 `upstream error` にする。
- `search_courses` の `topic`(本文検索)は api-clean 0.4.0 以降の `text` 引数に依存する。非対応と分かったら300秒は再確認しない(`course_tools.py` `_topic_matches`)。

### 4.7 テスト

- `backend/tests/` に24ファイル。`def test_` は441件、パラメタ展開後は **913件**(§8)。`conftest.py` も pytest 設定も無い。
- 外部の差し替え方:
  - LLM → PydanticAI の `FunctionModel` / `TestModel` を `agent.override(model=...)` で差し込む(`test_api_chat_syllabus.py`、`test_api_timetable.py`、`test_chat_agent.py`)
  - api-clean → `monkeypatch.setattr` で `tools` / `offerings` / `course_tools` / `context` の関数を差し替える。`httpx.MockTransport` も使う(`test_tools.py`)
  - 履修要項 → `tmp_path` に最小 YAML を作って `Settings` を差し替える方法と、実データ `curricula/` `offerings/` を全課程・全コホードで検証する方法の両方(`test_curricula_merge.py`)
  - 時間割 → 合成データ `tests/timetable_fixtures.py`
- 実機の疎通は `backend/scripts/smoke_*.py`(pytest 対象外。`python -m scripts.smoke_xxx`)。`smoke_vllm` / `smoke_api_clean` / `smoke_chat_syllabus <code>` / `smoke_timetable build|chat`。
- ダミー学生48人(`frontend/lib/dummy/profiles.json`)は手で直さず `scripts/generate_dummy_profiles.py` で作り直す(api-clean が必要)。`test_dummy_profiles.py` が JSON を検査する。

## 5. frontend の構造

### 5.1 ルート(basePath `/syllabel`)

| URL | ページ | 役割 |
|---|---|---|
| `/` | `app/page.tsx` | 成績表 PDF の取り込み。デモの学生もここから。PC(`PcImportPage`)とモバイル(`MobileImportFlow`)を CSS で出し分け |
| `/import` | `app/import/page.tsx` | 旧ルート。`/` へ redirect |
| `/proposal` | `app/proposal/page.tsx` | 時間割の提案と AI との会話 |
| `/syllabus` | `app/syllabus/page.tsx` | シラバス検索(**サーバ側描画**) |
| `/syllabus/[code]` | `app/syllabus/[code]/page.tsx` | 講義詳細(サーバ側描画)と講義単位の AI チャット。書影は openBD |
| `/mydata` | `app/mydata/page.tsx` | 学生データの確認・訂正・リセット |
| `/privacy` | `app/privacy/page.tsx` | プライバシーポリシー |
| `/manifest.webmanifest` | `app/manifest.webmanifest/route.ts` | PWA マニフェスト |

方針: PC とモバイルで**同じ URL に同じ役割の画面**を置き、見た目だけ CSS で切り替える。モバイルだけ別ルートに置かない(AGENTS.md)。

### 5.2 コンポーネントの置き場所

- `components/` は**共通部品だけ**(ヘッダー、ボトムドック、`components/ai/` のチャット部品)。
- 機能ごとのコンポーネントは `app/_components/`(複数ページで使う)と `app/<ページ>/_components/`(そのページだけ)。
- 吹き出しを描くのは `components/ai/ChatMessageList.tsx` の1か所。Markdown は `components/ai/MarkdownText.tsx`(react-markdown + remark-gfm + remark-breaks。**rehype-raw は禁止**)。

### 5.3 状態(Zustand 6本。すべて persist なし)

| store | ファイル | 中身 |
|---|---|---|
| `useStudentStore` | `lib/student.ts` | `profile`(grade, admissionYear, program=**課程名**, completedCourses[], issuedOn, enrollment, demo) |
| `useChatStore` | `lib/chat.ts` | 画面ごとの会話(proposal / syllabus / course:<code>) |
| `useChatHistoryStore` | `lib/chatHistory.ts` | 「最近のチャット」のアーカイブ |
| `useProposalStore` | `lib/proposal.ts` | 時間割、合計単位、条件、レポート、組み立て中の手順表示 |
| `useSyllabusUIStore` | `lib/syllabusUI.ts` | 絞り込み、検索条件、戻り先 |
| `useAiStore` | `lib/ai.ts` | モバイル AI シートの開閉と高さ |

学生の差し替えは必ず `useReplaceStudent()`(`lib/replaceStudent.ts`)を通す。提案・会話・履歴・シラバス検索の状態を消してから `setProfile` する。マイデータの訂正も内容が変わればここを通す。

### 5.4 backend との接続

- 宛先は `lib/api_base.ts` の `apiBase()` に集約。ブラウザからは同一オリジンの `/syllabel/api`、サーバ側描画からは `BACKEND_ORIGIN` のオリジン直(`/syllabel` は付かない)。**直接 URL を書かない**(AGENTS.md)。
- 開発時は `next.config.ts` の `rewrites()` が `/syllabel/api/*` を `BACKEND_ORIGIN` へ中継。本番は空(gateway が振り分ける)。
- SSE は `lib/chatApi.ts` の `readSSE()`(`fetch` + `getReader()`、`data:` 行だけ `JSON.parse`)と `streamAgent()`(イベントの振り分け)。`done` は明示処理せずストリームの終わりで抜ける。
- シラバスは `lib/syllabus-api.ts`。`searchCourses()` は500件ずつ全件取得して手元で照合する。`OFFERING_YEAR = 2026`、`FACULTY = "先端理工学部"` は固定値。
- 学生の文脈(課程コード・入学年度・対象学期)は `lib/studentContext.ts` の `useStudentContext()` が作る。課程名 → コードは `lib/programs.ts` の `programCodeOf()`、対象学期は `lib/targetTerm.ts` の `useTargetTerm()`(成績表の作成月から決める。在籍年数は使わない)。

### 5.5 変更してはならない制約(AGENTS.md より)

- Zustand の `persist` ミドルウェアを使わない
- バックエンドに学生データを永続保存する API を追加しない
- PDF ファイル自体をサーバーへ送信しない
- 学籍番号は PDF から意図的に抽出しない
- `rehype-raw` を入れない、`remark-breaks` を外さない
- タグの入口は `useTagMap()` だけ。`Map` に戻さない
- 正規化の規則を backend と揃える: `normalizeTitle()` ↔ `titles.py`、`matchesTitle()` ↔ `title_search.py`、`spellInstructorName()` ↔ `instructor_name.py`
- 時間割は1コマ目だけを見ず `occupiedSlots()` を使い、表は `coursesToSlotTable()` で作る。学生が自分で入れた科目は `source: "student"`

テストの仕組みは**無い**(`npm run lint` のみ。jest / vitest / playwright なし)。

## 6. データと設計書

### 6.1 `curricula/`

- `admission-{2023,2024,2025,2026}/` × 7ファイル(`00-liberal-arts.yaml` + 課程 `01`〜`06`)。課程コードはシラバスコード先頭の `Y0NN` と一致。`06` は 2025年度入学から「環境科学」に改称(ファイル名も変わる)。
- 課程ファイルのトップレベル: `program` / `admission_year` / `curriculum_version` / `duplicate_of` / `tracks`(数理のみ)/ `graduation` / `requirement_slots` / `prerequisites` / `grade_up_requirements` / `registration_limits` / `credit_caps` / `courses`。
- `requirement_slots[]` = `{key, name, credits, accepts, overflow_to}`。`accepts` は複数キーなら AND、配列なら OR、`category: "any"` はオールフリー。`credits: 0` は独立した枠を持たず全部 `overflow_to` へ。
- `courses[]` = `{title, category, type, credits, grade(配当年次。この年次**から**履修可), term, quarters, track_groups?, notes?}`。**シラバスコードは持たない**。
- 教養教育科目は各年度ディレクトリに1本。2023・2025年度は2024年度の複製(`duplicate_of`)、2026年度は全面改訂(129 → 230科目)。専門関連科目は YAML に書かず他課程ファイルから導出。
- 方針: 公式の履修要項の**転記のみ**。原典に無い解釈やアプリ処理用の印を書かない(設計§4.4.1)。確定後は編集しない。

### 6.2 `offerings/2026/`

- `curricula/` と同じ相対パス・ファイル名。`resolved: {"科目名": ["コード", ...]}`、`not_offered[]`、`unresolved[]`。キーは curricula の `title` と1文字も違わない原表記。
- 生成スクリプトは無い(同名科目や改訂の例外対処が要るため手作業)。

### 6.3 設計書の § とファイル

| § | ファイル |
|---|---|
| §1 全体構成 / §2 技術スタック | `docs/design/01-architecture.md` |
| §3 デプロイ構成・アクセス制御 | `docs/design/02-deployment.md` |
| §4 コンポーネント設計(§4.4 履修要項データ層) | `docs/design/03-components.md` |
| §5 データ設計 | `docs/design/04-data.md` |
| §6 API / §7 シーケンス / §8 画面 | `docs/design/05-interfaces.md` |
| §9 プライバシー / §10 非機能 / §11 展示 | `docs/design/06-nonfunctional.md` |
| §12 開発・テスト / §13 未確定事項 | `docs/design/07-operations.md` |

`docs/proposals/timetable-redesign.md` は履修提案の作り直し案(2026-10-23 に実装・設計書へ取り込み済み。経緯の記録)。`docs/specifications/aws_structure.md` は学生向け開発環境の AWS 構成方針で、Syllabel 本体とは無関係。

## 7. 担当機能の読み方

### 7.1 時間割の組み立て・アシスタント

**設計書**: §5.3(時間割の科目)、§7.2(組み立て)、§7.3(アシスタント)、§8.3(画面)。

**入り口と流れ(backend)**

```
POST /api/timetable/build|check|assistant      app/api/timetable.py
  └ _context(req)                              → build_student_context()  app/timetable/context.py
       ├ resolve_curriculum()                   履修要項を (課程コード, 入学年度) で引く → 無ければ 404
       ├ judge()                                app/curricula/requirements.py  充足状況
       ├ select_candidates()                    app/timetable/candidates.py    候補科目
       ├ get_catalog()                          app/timetable/offerings.py     開講クラス(api-clean。30分キャッシュ)
       ├ attach_offerings() / check_prerequisites()
       └ registration_cap()                     CAP(登録上限)
  build:     build_timetable(ctx, conditions, timetable, mode, rng)   app/timetable/builder.py
             → make_report() / summarize_report()                      app/timetable/report.py
  check:     check_timetable(ctx, timetable, conditions)
  assistant: stream_agent(build_timetable_assistant(), ...)            app/api/agent_stream.py
             └ ツール build_timetable → 上と同じ build_timetable() を呼び、outbox に step/timetable/conditions を積む
```

- `builder.py` 冒頭の docstring(1〜55行)が**手順の正本**。残す → 必修 → 必ず登録する科目 → 入れたい科目(入らなければ `_make_room` で外す)→ 全休の曜日 → 上限に収める → 不足を埋める → 残る不足の理由。`mode` は `rebuild` / `adjust` / `remove`(**必須**。#191)。
- アシスタントの規則は `app/agents/timetable_assistant.py` の `INSTRUCTIONS`(規則1〜11)。設計§7.3 に全文と根拠がある。`assistant_instructions()` は**関数**を返し、モデルを呼ぶたびに【現在の時間割】【現在の条件】を作り直す(1回の応答内でツールが時間割を変えても食い違わないため)。
- `AssistantRequest.mentioned_codes` は会話に出たシラバスコードを持ち回るためのもの。履歴は本文だけでツール結果を持たない。

**入り口と流れ(frontend)**

- 画面: `app/proposal/page.tsx` → PC は `CreditBar` + `TimetablePanel` + `ChatPanel`、モバイルは `MobileProposalPage`(`app/proposal/_components/`)。
- 会話: `lib/useProposalConversation.ts` の `useProposalConversation()` / `useProposalAssistant()`。`streamTimetableAssistant()`(`lib/chatApi.ts`)で SSE を受け、`build` / `step` / `timetable` / `conditions` を `useProposalStore` に反映。組み立ての手順表示は `lib/timetableBuild.ts` の `buildPlayer`(150ms 間隔)。
- 手で直したあとは `useProposalStore.reconcile()` で条件を合わせ、`checkTimetable()` でレポートを更新する。

**テスト**: `test_timetable_builder.py`(55)、`test_timetable_candidates.py`(30)、`test_timetable_special.py`(19)、`test_timetable_offerings.py`(9)、`test_api_timetable.py`(16)、合成データは `timetable_fixtures.py`。アシスタントの実機は `scripts/smoke_timetable.py chat "..."`。

**触るときの注意**

- 組み立ての規則を変えるときは `builder.py` の docstring と設計§7.2 を同じ PR で直す。
- ツールの引数を足すときは `build_timetable_tool` の docstring(= LLM への説明)、`Conditions`、frontend の `TimetableContext` 型、設計§6.1 を揃える。
- system メッセージは1本のまま(§4.4)。
- アシスタントは実機でしか動かない。手元では `test_api_timetable.py` のように `FunctionModel` で LLM を差し替える。

### 7.2 シラバス検索・シラバスチャット

**設計書**: §6.2(api-clean の使い方)、§7.4 / §7.5(チャット)、§8.1(講義詳細)、§8.2(一覧)。要件§4.5〜§4.7。

**入り口と流れ(検索)**

```
ブラウザ → /syllabus?q=&program=&term=&day=&period=&grade=&offset=
  app/syllabus/page.tsx(サーバ側描画)
    ├ getMasters()                 lib/syllabus-api.ts → GET /api/masters(1時間キャッシュ)
    ├ canonicalListParams()        lib/syllabusQuery.ts  URL を決まった形に直す
    ├ searchCourses()              lib/syllabus-api.ts → GET /api/syllabi を500件ずつ全件 → 手元で照合
    └ fetchCourseTargets()         → GET /api/course-targets(履修可否の判定に使う)
  クライアント側: useTagMap()(lib/useTagMap.ts)が GET /api/curricula と突合してタグ(状態/区分/分野/履修区分)を決める
                 描くのは app/syllabus/_components/CourseTags.tsx の1か所
backend: app/api/syllabus.py → app/agents/tools.py(httpx)→ api-clean
```

**入り口と流れ(チャット)**

```
POST /api/chat/syllabus            全体    app/api/chat_syllabus.py chat_syllabus
POST /api/chat/syllabus/{code}     講義単位 同 chat_syllabus_by_code(講義の詳細を【対象講義】として先頭に付ける)
  └ _instructions() = _SYLLABUS_PROMPT(規則1〜10)+【学生】の事実(_facts)
  └ stream_agent(build_chat_agent(), ...)   ツール: search_courses / get_course(app/agents/course_tools.py)
frontend: lib/useSyllabusConversation.ts / lib/useCourseConversation.ts
          → streamSyllabusChat() / streamCourseChat()(lib/chatApi.ts)
          画面: app/syllabus/_components/SyllabusChatPanel.tsx, CourseChatPanel.tsx, CourseMobileAssistant.tsx
```

- `_SYLLABUS_PROMPT` の規則は実機検証(issue #62)で**観測された捏造の型**を名指しで禁じている(一般語の具体化、形容の追加、週数の推定、1クラスの内容の全クラスへの一般化)。規則を足すときは同じ形で。
- `search_courses` は条件すべて AND、最大10件、`offset` あり(#187)。`topic` は本文検索。学生の文脈があれば科目ごとに `type` / `fillsSlot` / 履修可否 / 修得済みを付ける(`annotate`)。
- 教員名の表記ゆれ(姓名の区切り)は0件のときだけ `spell_instructor_name` で引き直す。

**テスト**: `test_api_syllabus.py`(16)、`test_tools.py`(16)、`test_course_tools.py`(15)、`test_api_chat_syllabus.py`(11)、`test_chat_agent.py`(5)、`test_instructor_name.py`(7)、`test_title_search.py`(4)。実機は `scripts/smoke_api_clean.py`、`scripts/smoke_chat_syllabus.py <code>`。

**触るときの注意**

- 科目名・教員名の正規化は backend と frontend で**同じ規則を2か所に持っている**(§5.5)。片方だけ変えない。
- タグは `useTagMap()` を通す。一覧(PC・モバイル)と講義詳細で同じ結果でなければならない(設計§8.1)。
- `searchCourses()` が全件を手元に引く設計は、api-clean 側の検索が足りないための回避。件数が増えるとここが重くなる。
- シラバスチャットは科目区分の判断を行わない(api-clean に区分が無い)。区分は YAML 由来の `type` / `fillsSlot` だけで答える(規則5)。

### 7.3 成績表 PDF の取り込み・マイデータ

**設計書**: §4.1(PDF 解析)、§5.2(クライアント状態)、§7.1(取り込み)、§8.4(マイデータの訂正)。要件§4.1〜§4.2、§5。

**入り口と流れ(取り込み)**

```
app/page.tsx → PcImportPage.tsx / MobileImportFlow.tsx(app/_components/)
  ├ PrivacyConsentModal.tsx         送信前の同意(文言の規則は要件§5.6。「消去される」「どこにも残らない」は使わない)
  ├ parseGradeReport(file)          lib/pdf/parseGradeReport.ts  ← ここが本体(761行)
  │    ├ extractItems → readTextItems   pdfjs-dist legacy ビルド。streamTextContent().getReader() で読む(Safari / Chromium 141 互換)
  │    └ parseItems(items)              純関数。PDF 読み込みから独立していてテストしやすい
  │         ├ findCourseNameYValues / findEvaluationYValues → parseSection   横向き帳票の座標ベース解析
  │         ├ buildYearTermMap / nearestYearTerm                              年度・学期の列
  │         ├ rawToStatus                                                     記号(N/G/T 合格、D/U 不合格、J/M/W/Y/K 辞退)か点数(60点以上)→ passed/failed/withdrawn。*** は registered。評価そのものは捨てる
  │         └ extractMeta / extractIssuedOn / extractEnrollment               課程(PROGRAM_NAME_PATTERN)、年度、入学日、作成日、在籍
  ├ DemoDialog.tsx / DemoPicker.tsx  デモの学生(lib/dummy/profiles.json 48件。loadDemoProfile は遅延 import)
  └ useReplaceStudent()(lib/replaceStudent.ts)で store へ
Node で確かめるとき: frontend/scripts/parse_grade_report_local.mjs, dump_grade_report.mjs
```

**入り口と流れ(マイデータ)**

```
app/mydata/page.tsx → PcMyDataPage.tsx / MobileSettingsPage.tsx(app/mydata/_components/)
  ├ CourseGroups.tsx                 修得済み科目を卒業要件の枠ごとに並べ、数えていない科目を理由付きで出す(#194)
  │    └ useRequirements()(lib/requirements.ts)→ POST /api/requirements(profile.program は課程**コード**で送る)
  └ ProfileEditForm.tsx(app/_components/。PC・モバイル共用)
       ├ 科目の追加は fetchCurricula() の courses から選ぶ。科目名を自由入力させない(履修要項に無い名前は判定で計上されない)
       ├ 照合は matchesTitle()、同じ科目を2件にしない
       └ 変わったら確認してから useReplaceStudent()(提案と会話を捨てる)。変わっていなければ捨てずに閉じる
単位の集計: lib/creditSummary.tsx の CreditSummaryProvider(layout に1つ)が POST /api/requirements を1回だけ呼ぶ
```

**テスト**: frontend にテストの仕組みは無い。`parseItems()` が純関数なので、テストを足すなら `scripts/parse_grade_report_local.mjs` が読む形(`TextItem[]`)を fixture にするのが近道。backend 側は `test_api_requirements.py`(13)、`test_curricula_requirements.py`(35)、`test_dummy_profiles.py`(6)。

**触るときの注意**

- §5.5 の制約がすべてこの機能に直結する(persist なし、PDF を送らない、学籍番号を取らない)。
- 成績表のレイアウトに依存する座標定数(`EVAL_BAND`、`BASIC_INFO_OFFSET`、入学日の既定 y など)が `parseGradeReport.ts` に散っている。帳票が変わると壊れる箇所。
- `profile.program` は store では**課程名**、`/api/requirements` へは**課程コード**に直して送る(§9 の 1 も参照)。
- デモの学生のデータは手で直さず `backend/scripts/generate_dummy_profiles.py` で作り直す。

## 8. 動作確認の記録(2026-12-03、この調査の環境)

環境: Linux、Python 3.13.18、uv、Node 22(`/opt/node22`)。vllm・api-clean は無し(ユニットテストは両方モック)。

| 対象 | コマンド | 結果 |
|---|---|---|
| backend 依存 | `cd backend && uv sync --extra dev` | 成功(uv.lock どおり) |
| backend テスト | `cd backend && uv run python -m pytest -q` | **913 passed**、24.27秒、終了コード 0 |
| frontend 依存 | `cd frontend && npm ci` | 成功、約50秒 |
| frontend lint | `npm run lint` | 成功(警告なし)、約7秒 |
| frontend build | `npm run build` | 成功、約14秒。Next.js 16.4.6(Turbopack)、12ルート(`/syllabus` と `/syllabus/[code]` が動的、他は静的) |
| frontend 監査 | `npm audit` | **10件**(moderate 9、critical 1)。すべて `eslint` 系の開発依存(`cross-spawn`、`@typescript-eslint/*`、`minimatch` など)で、実行時の依存には無い。`fixAvailable` は全件 true |

補足:

- pytest 実行時に `pytest-asyncio` から `asyncio_default_fixture_loop_scope` が未設定という `PytestDeprecationWarning` が1件出る。`pyproject.toml` に設定を足せば消える(§9 の 18)。
- GitHub の push 時メッセージで、master に Dependabot のアラート1件(moderate、`security/dependabot/15`)が出ている。内容は未確認。

## 9. 問題点・改善点の一覧

優先度の目安: **高** = 利用者に見える不具合か、データの正しさに関わる / **中** = 新規参加者の理解を妨げる、または放置すると運用で困る / **低** = 体裁・古い記述・死にコード。**どれも修正はしていない。**

| # | 優先 | 領域 | 内容 | 根拠 |
|---|---|---|---|---|
| 1 | 中 | backend | `StudentProfile.program` の意味がエンドポイントで異なる。`POST /api/requirements` は**課程コード**、`POST /api/timetable/*` は**課程名**(コードは別フィールド `programCode`)。frontend は正しく使い分けており動作上の不具合では無いが、同じ型の同じフィールドの意味が変わるため混乱しやすい | `app/api/curricula.py:244-251`、`app/api/timetable.py:47-52`、`app/timetable/context.py:427`(コードで上書き)、`frontend/lib/requirements.ts:81` |
| 2 | 低 | backend | `lru_cache` された `httpx.AsyncClient` を lifespan の終了時に閉じていない。プロセス寿命と同じなので実害は小さい | `app/agents/tools.py:11`、`app/main.py:21-26` |
| 3 | 中 | backend | `/course-targets` のキャッシュと `Catalog` のキャッシュがプロセス内のグローバル辞書。uvicorn のワーカーを増やすと共有されず、それぞれが api-clean を引く。1プロセス前提なら設計書に明記したい | `app/api/syllabus.py`(`_targets_payload`)、`app/timetable/offerings.py`(`get_catalog`) |
| 4 | 低 | backend | 古いコメント。教員名の表記ゆれ補正の場所を `agents/chat_agent.py` としているが実際は `agents/tools.py` の `search_syllabi_by_instructor`。`pyproject.toml` の pytest-asyncio のコメントも対象ファイルが2つのままで実際は9ファイル | `app/api/syllabus.py:22`、`app/agents/tools.py:104`、`backend/pyproject.toml` |
| 5 | 低 | docs | README の環境変数表に `HTTP_TIMEOUT` / `TARGET_FACULTY` / `CATALOG_TTL_SECONDS` が無い。README は「Python 3.12 以上」、Dockerfile は `python:3.14-slim` で、手元と本番の版が揃っていない | `README.md`、`app/settings.py:41,51,55`、`backend/Dockerfile` |
| 6 | 高 | frontend | 履修要項が引けない(404 など)とき `useTagMap()` の `catch` が握りつぶし、タグが黙って消える。画面に理由が出ないので学生は気づけない。`TASKS.md` にも既知の問題として残っている | `frontend/lib/useTagMap.ts:52-54` |
| 7 | 高 | frontend | PDF から年度を読めなかったときの補完が `new Date().getFullYear()`(暦年)。年度は4月始まりなので、**1〜3月に取り込むと年度が1ずれうる**。対象学期・学年の計算に波及する | `frontend/lib/pdf/parseGradeReport.ts:510` |
| 8 | 低 | frontend | `useChatStore.assistantMessages` と `add/set/clearAssistantMessages` が `lib/chat.ts` の外から参照されていない(死にコード候補)。`proposalMessages` という名前の宛先が `/api/timetable/assistant` になっているのも歴史的経緯 | `frontend/lib/chat.ts:208-242` |
| 9 | 低 | frontend | `package.json` の name が `flontend`。`public/` に create-next-app の雛形 SVG(`next.svg`、`vercel.svg` など)が未参照のまま残る。`MobileImportFlow.tsx` に `console.warn` が残る | `frontend/package.json:2`、`frontend/public/`、`frontend/app/_components/MobileImportFlow.tsx:118` |
| 10 | 中 | docs | `frontend/TASKS.md`(最終更新 2026-10-23)に、存在しないファイル(`app/chat/page.tsx`、`ContextBanner.tsx`、`SyllabusTagList.tsx`)や廃止済み API(`POST /api/proposal`、`/api/chat/proposal`)が「完了」として残る。「ダミー6件」も実際は48件。新規参加者が読むと混乱する | `frontend/TASKS.md` |
| 11 | 低 | frontend | 案内文「ヘッダーの『マイデータ』から取り込むと…」が、取り込み画面の実際の場所(`/`)と食い違う。`useTagMap.ts` の docstring も「3軸」のままで、AGENTS.md・要件§4.5 の「4軸」と合わない | `frontend/lib/studentContext.ts`、`frontend/lib/useTagMap.ts:15` |
| 12 | 中 | docs | README「実装状況(2026-10-23)」が設計書 v1.0.22(2026-11-16)より古い。「アシスタントの実機確認は未実施」とあるが、設計§6.3.1 には 2026-10-23 の公開 VM での `smoke_timetable chat` の実測がある | `README.md:167`、`docs/design/05-interfaces.md`(§6.3.1)、`docs/design/07-operations.md`(§13 の該当行) |
| 13 | 中 | docs | 設計§13 未確定事項に解決済み・古い記述が残る: 思考を「既定のまま有効」(§6.3.1 で `low` に決定済み)、「思考の出力を一度も観測できていない」(§6.3.1 に実測あり)、「`programs` が空である問題(本表)」が参照する行が表に無い | `docs/design/07-operations.md:31-59` |
| 14 | 中 | docs | openBD の呼び出し元が、要件§5.3「学生のブラウザが直接取得」と設計§1.1・§6.4「frontend のサーバ側描画が問い合わせ、ブラウザは画像だけ」で食い違う。プライバシーの説明文に関わる | `docs/requirements.md`(§5.3)、`docs/design/01-architecture.md`、`docs/design/05-interfaces.md`(§6.4) |
| 15 | 低 | docs | 設計内の数値不一致: 教養科目のシラバス件数(§5.1.4「`G26` 613件」vs §5.1.5「`G26` 10,882件」)、vllm 同時実行倍率(§4.3「約2倍」vs §3.2.3「約1.9倍」)。改訂履歴に v0.9.71・v0.9.72 が無く、v0.9.30 と v0.9.31 の日付が逆転。§2「画面は8本」vs §8 のルート7本 | `docs/design/04-data.md`、`docs/design/03-components.md`、`docs/design/02-deployment.md`、`docs/design.md`、`docs/design/01-architecture.md:146` |
| 16 | 低 | docs | `ui-ux/DESIGN.md` の名称が「Ryukoku Academic Nexus」でサービス名 Syllabel と合わない。本サービスに無い「Full/Closed」バッジが定義されている。ブランチ名の規則が README にだけあり、README が参照先として挙げる `docs/format/` には無い | `ui-ux/DESIGN.md`、`README.md`、`docs/format/` |
| 17 | 中 | frontend | `npm audit` で10件(critical 1: `cross-spawn`)。すべて `eslint` 系の開発依存で実行時には入らないが、`fixAvailable` が全件 true なので上げるだけで消える | §8 |
| 18 | 低 | backend | pytest 実行時に `asyncio_default_fixture_loop_scope` 未設定の `PytestDeprecationWarning`。`[tool.pytest.ini_options]` に `asyncio_default_fixture_loop_scope = "function"` を置けば消える | §8、`backend/pyproject.toml` |

## 10. 未確認・次に調べること

**この環境では確認できなかったこと**(vllm・api-clean が無い)

- 時間割アシスタントとシラバスチャットの実際の応答。設計§13 の「時間割のアシスタントの実機確認」(規則1〜4・7 が効くか)は、設計§6.3.1 の実測はあるものの §13 の行は未完了のまま。`scripts/smoke_timetable.py chat` で確かめる。
- `search_courses` の `topic`(本文検索)が公開中の api-clean の版(0.4.0 以降か)で動くか。
- `/course-targets` と `Catalog` の初回取得が `http_timeout` 30秒に収まるか(設計§13)。
- GitHub Dependabot のアラート(moderate 1件)の内容。

**設計§13 のうち、現状不明で判断を仰ぐもの**

- トークンの本数(2本目まで発行済み。展示に要る本数は負荷試験で決める)
- 利用ログの閲覧範囲と100日後の削除(アドバイザー教員)
- 2024・2025年度入学生への新設科目の適用(教務課)
- 再履修の例外(英語総合、配当年次「1〜2年次」の必修を3年次以上で再履修。issue #202)

**担当機能に入る前に決めたいこと**

- §9 の 6・7 は利用者に見えるので、着手順の候補として早い。6 は「タグが出ない理由を1行出す」だけで済む。7 は「暦年 → 年度」の変換(1〜3月は前年)を1か所足す。
- §9 の 1 は直すなら型を分ける(課程名を持つ型とコードを持つ型)か、`/api/requirements` も `programCode` を別フィールドで受けるかの設計判断が要る。設計§6.1 の変更を伴う。
- frontend にテストの仕組みを入れるなら、まず `parseItems()`(純関数)と `lib/titleSearch.ts` / `lib/courseTitle.ts`(backend と同じ規則を持つ)が対象として向いている。
