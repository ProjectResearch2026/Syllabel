# フロントエンド タスクリスト

最終更新: 2026-12-08

完了したタスクの経緯は Git の履歴(PR)と設計書の改訂履歴(`docs/design.md`)に残っているため、ここには**まだ残っている作業と、作業のときに踏みやすい注意**だけを置く。実装上の決まりは [AGENTS.md](AGENTS.md) にある。

---

## 未着手 / 要対応

- [ ] **履修要項が引けないとタグが黙って消える** — `curricula/` は 2023〜2026年度入学の全課程が揃っているため、通常の学生ではタグは出る。ただし対応する履修要項が無い入学年度(例: 2022年度以前の入学で在学中の学生)では `GET /api/curricula` が 404 になり、`lib/useTagMap.ts` の `catch` が握りつぶすため**画面には理由が何も出ない**(`SyllabusProfileNotice` はプロファイルが無いときしか出ない)。理由を画面に出す応急処置は要る

## デプロイ時の注意

- **frontend と backend は揃えて入れ替える**(設計書 §3.3)。frontend だけを入れ替えて、新しい API を持たない古い backend に当たると画面が落ちる(`GET /api/course-targets` の追加時に「シラバスの読み込みに失敗しました」になる事故が実際に起きた)

```bash
podman build -t localhost/syllabel-backend:latest ./backend
podman build -t localhost/syllabel-frontend:latest ./frontend
systemctl --user restart syllabel-backend.service syllabel-frontend.service
```

- `podman build` が全ステップ `Using cache` になるときは、**そのソースで既にビルド済み**ということ。`git pull` を忘れていないか確認する

## backend と同じ規則に保つもの

片方だけ直すと画面と AI の答えが食い違う。直すときは両方を同じ PR で直す。

| 規則 | frontend | backend |
|---|---|---|
| 科目名の突合(NFKC + 空白除去) | `lib/courseTitle.ts` の `normalizeTitle()` | `app/curricula/titles.py` の `normalize_title()` |
| 科目名の検索の照合 | `lib/titleSearch.ts` の `matchesTitle()` | `app/agents/title_search.py` |
| 教員名の組み立て | `lib/instructorName.ts` の `spellInstructorName()` | `app/agents/instructor_name.py` |
| 履修可否の判定(設計書 §6.1.3) | `lib/eligibility.ts` | `app/timetable/offerings.py` の `Catalog.eligibility()` |
| 会話のリクエストの大きさの上限 | `lib/chatApi.ts` の `MAX_MESSAGE_CHARS` ほか | `app/schemas/chat.py` の `MAX_MESSAGE_CHARS` ほか |
