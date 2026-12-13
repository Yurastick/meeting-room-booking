from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db
from app.schemas.auth import TokenRequest, TokenResponse
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/token", response_model=TokenResponse)
async def issue_token(
    data: TokenRequest,
    session: AsyncSession = Depends(get_db),
):
    token = await AuthService(session).issue_token(
        username=data.username,
        password=data.password,
    )

    return TokenResponse(access_token=token)
