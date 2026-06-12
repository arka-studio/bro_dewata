from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from app.core.config import settings
from app.core.security import decode_access_token
import logging

logger = logging.getLogger(__name__)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/driver/auth/login")

def get_current_driver(token: str = Depends(oauth2_scheme)) -> dict:
    """
    Validates a JWT bearer token from the Authorization header.
    Ensures the user has the 'driver' role.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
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
