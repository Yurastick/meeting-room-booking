from fastapi import APIRouter, Depends

from app.routers.dependencies import get_auth_service
from app.schemas.auth import TokenRequest, TokenResponse
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/token", response_model=TokenResponse)
async def issue_token(
    data: TokenRequest,
    service: AuthService = Depends(get_auth_service),
):
    token = await service.issue_token(
        username=data.username,
        password=data.password,
    )

    return TokenResponse(access_token=token)
