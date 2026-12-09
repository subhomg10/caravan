from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=3000)


class AssistantChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    trip_id: str | None = Field(default=None, min_length=36, max_length=36)
    history: list[ChatMessage] = Field(default_factory=list, max_length=10)
