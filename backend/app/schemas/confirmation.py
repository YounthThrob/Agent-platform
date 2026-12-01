from datetime import datetime

from pydantic import BaseModel


class ConfirmationResponse(BaseModel):
    operation_id: str
    tool_name: str
    status: str
    impact_summary: str | None
    confirmed_by: str
    confirmed_at: datetime
