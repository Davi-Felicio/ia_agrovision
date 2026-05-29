from typing import List, Literal, Optional
from pydantic import BaseModel, field_validator


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]  # impede injeção de role "system" via histórico
    content: str


class ChatRequest(BaseModel):
    message: str
    history: Optional[List[ChatMessage]] = []

    @field_validator("message")
    @classmethod
    def message_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("message não pode ser vazio")
        if len(v) > 2000:
            raise ValueError("message não pode exceder 2000 caracteres")
        return v
