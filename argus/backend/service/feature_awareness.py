from argus.backend.models.learned_feature import UserLearnedFeature
from argus.backend.models.web import User
from argus.backend.service.user import UserService


class FeatureAwarenessService:
    async def get_state(self, user: User) -> dict:
        preferences = await UserService().get_preferences(user)
        learned = await UserLearnedFeature.find(user_id=user.id).all()
        return {
            "show_tutorials": preferences["show_tutorials"],
            "learned": [{"feature_id": row.feature_id, "learned_at": row.learned_at} for row in learned],
        }

    async def mark_learned(self, user: User, feature_ids: list[str]) -> list[str]:
        unique_ids = list(dict.fromkeys(feature_ids))
        for feature_id in unique_ids:
            await UserLearnedFeature(user_id=user.id, feature_id=feature_id).save()
        return unique_ids
