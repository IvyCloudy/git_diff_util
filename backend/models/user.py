"""用户模型"""
from dataclasses import dataclass


@dataclass
class UserInfo:
    username: str
    user_id: str  # 简短哈希

    @staticmethod
    def from_username(username: str) -> "UserInfo":
        from backend.auth import get_user_id

        return UserInfo(username=username, user_id=get_user_id(username))
