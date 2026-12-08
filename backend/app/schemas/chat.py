from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.schemas.proposal import TargetTerm
from app.schemas.student import StudentProfile

# リクエストの大きさの上限。**学生の入力をそのままモデルに渡すため、上限が無いと
# 巨大な本文でモデルの文脈を埋め、生成の枠(トークン。§3.4.3)を長く塞げる。**
# 値は通常の会話が当たらないよう広めに取る。frontend は送る履歴を
# `MAX_HISTORY_MESSAGES` 件に切り詰め(`frontend/lib/chatApi.ts`)、入力欄の字数も
# `MAX_MESSAGE_CHARS` で止める(`frontend/components/ai/ChatParts.tsx`)
MAX_MESSAGE_CHARS = 4000
"""学生の発話1件の字数。"""
MAX_CONTENT_CHARS = 20000
"""対話履歴の1件の字数。AI の回答(表を含む)も入るため発話より広い。"""
MAX_HISTORY_MESSAGES = 100
"""対話履歴の件数。"""


class ChatMessage(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    role: Literal["user", "assistant"]
    content: str = Field(max_length=MAX_CONTENT_CHARS)

class ChatRequest(BaseModel):
    """シラバスチャット(`POST /api/chat/syllabus` / `.../{code}`)のリクエスト。design.md §7.4。

    課程コード・入学年度・対象学期があれば、検索ツールの結果にその学生にとっての区分・
    入る要件枠・履修できるか・修得済みかを付け、【卒業要件の充足状況】をプロンプトに入れる
    (§7.4、要件§5.5)。無ければ学年と課程だけを添える。
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    message: str = Field(max_length=MAX_MESSAGE_CHARS)
    history: list[ChatMessage] = Field(default=[], max_length=MAX_HISTORY_MESSAGES)
    profile: StudentProfile | None = None
    program_code: str | None = None
    admission_year: int | None = None
    target_term: TargetTerm | None = None
