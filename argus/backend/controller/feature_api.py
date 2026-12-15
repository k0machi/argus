from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from argus.backend.models.web import User
from argus.backend.service.feature_awareness import FeatureAwarenessService
from argus.backend.service.user import api_current_user
from argus.backend.util.encoders import APIResponse

router = APIRouter(prefix="/user/features")

FeatureId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]


class MarkLearnedRequest(BaseModel):
    feature_ids: list[FeatureId] = Field(min_length=1, max_length=100)


@router.get("", name="api.features.state")
async def feature_state(user: User = Depends(api_current_user)):
    state = await FeatureAwarenessService().get_state(user)
    return APIResponse({"status": "ok", "response": state})


@router.post("/learned", name="api.features.mark_learned")
async def mark_learned(payload: MarkLearnedRequest, user: User = Depends(api_current_user)):
    learned = await FeatureAwarenessService().mark_learned(user, payload.feature_ids)
    return APIResponse({"status": "ok", "response": {"learned": learned}})
