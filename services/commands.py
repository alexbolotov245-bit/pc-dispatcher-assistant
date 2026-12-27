from pydantic import BaseModel, Field
from typing import Literal

class Action(BaseModel):
    op: Literal["add","delete","scenario","start","stop","clear","demo","voice_start","voice_retry","voice_event","voice_assistant_event","voice_timeout","voice_cancel","close_session","resume_voice","phone_prepare","phone_confirm"]
    name: str | None = Field(default=None, max_length=80)
    phone: str | None = Field(default=None, max_length=40)
    scenario: str = "yes"
    id: str | None = None
    ids: list[str] = Field(default_factory=list, max_length=100)
    message: str = Field(default="", max_length=4000)
    phrase: str = Field(default="Да, я буду", min_length=3, max_length=80)
    worker_id: str | None = None
    event_id: str | None = None
    dial_attempts: int = Field(default=3, ge=1, le=10)
    external_dialogue: bool = False
    review_id: str | None = None

