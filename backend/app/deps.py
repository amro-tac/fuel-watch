from uuid import UUID
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token
from app.database import get_db
from app.models.user import User, UserRole

bearer = HTTPBearer()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
    )
    try:
        payload = decode_token(credentials.credentials)
        user_id: str = payload.get("sub")
        if not user_id:
            raise credentials_error
        token_version = payload.get("tv", 0)
    except JWTError:
        raise credentials_error

    try:
        parsed_id = UUID(user_id)
    except ValueError:
        # A token whose subject isn't a UUID is forged or corrupt; it
        # must not reach the database layer as an exception.
        raise credentials_error

    result = await db.execute(select(User).where(User.id == parsed_id))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise credentials_error
    # Tokens minted before a sign-out-everywhere no longer validate.
    if token_version != user.token_version:
        raise credentials_error
    return user


def require_role(*roles: UserRole):
    """Dependency factory: allow only the given roles (admin always passes)."""

    async def checker(user: User = Depends(get_current_user)) -> User:
        if user.role != UserRole.admin and user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return user

    return checker
