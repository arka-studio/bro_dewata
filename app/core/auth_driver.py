from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.core.security import decode_access_token
import logging

logger = logging.getLogger(__name__)

bearer_scheme = HTTPBearer(
    scheme_name="DriverBearerAuth",
    bearerFormat="JWT",
    description="Paste the driver access_token returned by /api/driver/auth/login.",
    auto_error=False,
)


def get_current_driver(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> dict:
    """
    Validates a JWT bearer token from the Authorization header.
    Ensures the user has the 'driver' role.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not credentials or credentials.scheme.lower() != "bearer":
        raise credentials_exception

    token = credentials.credentials
    try:
        payload = decode_access_token(token)
        role: str = payload.get("role")
        if role != "driver":
            logger.warning(f"Unauthorized access attempt by non-driver role: {role}")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not enough permissions. Must be a driver."
            )
        return payload
    except ValueError as e:
        logger.warning(f"Token decode error: {e}")
        raise credentials_exception

require_driver = get_current_driver
