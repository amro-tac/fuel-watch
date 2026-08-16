from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ratelimit import login_limiter
from app.core.security import create_access_token, verify_password
from app.database import get_db
from app.deps import get_current_user
from app.models.user import User, UserRole

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str | None
    role: UserRole


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


@router.post("/login", response_model=TokenOut)
async def login(payload: LoginIn, request: Request, db: AsyncSession = Depends(get_db)):
    email = payload.email.lower()
    client = request.client.host if request.client else "unknown"
    keys = [f"ip:{client}", f"user:{email}"]

    wait = login_limiter.retry_after(keys)
    if wait is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed sign-in attempts. Try again shortly.",
            headers={"Retry-After": str(wait)},
        )

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if not user or not verify_password(payload.password, user.hashed_password):
        login_limiter.record_failure(keys)
        # One message for both cases: a different error for an unknown
        # email would hand over a list of who has accounts.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    login_limiter.record_success(keys)
    return TokenOut(
        access_token=create_access_token(
            {"sub": str(user.id), "tv": user.token_version}
        ),
        user=UserOut(
            id=str(user.id), email=user.email, full_name=user.full_name, role=user.role
        ),
    )


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return UserOut(id=str(user.id), email=user.email, full_name=user.full_name, role=user.role)


@router.post("/sign-out-everywhere")
async def sign_out_everywhere(
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
):
    """Invalidate every token this account currently holds.

    Clearing the browser's copy does nothing to a token someone else
    already captured. This bumps the version stamped into all of them, so
    they stop validating on the next request — the thing to reach for
    after a lost phone or a shared laptop.
    """
    user.token_version += 1
    await db.commit()
    return {"status": "ok", "detail": "All existing sessions for this account are now invalid"}
