import hashlib
import os
import secrets
from datetime import datetime
from typing import Annotated
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.orm import Session

from .database import database, row

router = APIRouter(prefix="/auth", tags=["Authentication"])
DB = Annotated[Session, Depends(database)]
credentials = HTTPBearer(auto_error=False)
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_hex())
issuer = os.getenv("OIDC_ISSUER")
if issuer:
    audience = os.environ["OIDC_AUDIENCE"]
    jwks_url = os.environ["OIDC_JWKS_URL"]
    if not all(url.startswith("https://") for url in (issuer, jwks_url)):
        raise RuntimeError("HTTPS required for OIDC")
    keys = jwt.PyJWKClient(jwks_url, timeout=5)


def deny():
    raise HTTPException(
        401, "invalid_credentials", headers={"WWW-Authenticate": "Bearer"}
    )


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: SecretStr = Field(min_length=1, max_length=512)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


def actor(
    db: DB, auth: Annotated[HTTPAuthorizationCredentials | None, Depends(credentials)]
):
    if not auth:
        deny()
    token = auth.credentials
    if issuer:
        try:
            key = keys.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["RS256"],
                issuer=issuer,
                audience=audience,
                options={"require": ["exp", "sub", "iat"]},
            )
        except jwt.PyJWKClientConnectionError:
            raise HTTPException(503, "identity_provider_unavailable")
        except jwt.PyJWTError:
            deny()
        user = row(
            db,
            "SELECT id FROM users WHERE active AND issuer=:iss AND subject=:sub",
            iss=issuer,
            sub=claims["sub"],
        )
    else:
        user = row(
            db,
            """SELECT u.id FROM sessions s JOIN users u ON u.id=s.user_id
                   WHERE s.digest=:digest AND s.expires_at>now() AND u.active AND u.issuer='local'""",
            digest=digest(token),
        )
    if not user:
        deny()
    return user.id


Actor = Annotated[UUID, Depends(actor)]

if not issuer:

    @router.post("/login", response_model=Token)
    def login(payload: Login, db: DB):
        user = row(
            db,
            "SELECT id,password_hash FROM users WHERE issuer='local' AND subject=:name AND active",
            name=payload.username,
        )
        try:
            hasher.verify(
                user.password_hash if user else dummy,
                payload.password.get_secret_value(),
            )
        except VerifyMismatchError:
            deny()
        if not user:
            deny()
        token = secrets.token_urlsafe(32)
        expiry = row(
            db,
            """INSERT INTO sessions VALUES (:digest,:user,now()+interval '8 hours')
                     RETURNING expires_at""",
            digest=digest(token),
            user=user.id,
        )
        db.commit()
        return Token(access_token=token, expires_at=expiry.expires_at)

    @router.post("/logout", status_code=204)
    def logout(
        db: DB,
        user: Actor,
        auth: Annotated[HTTPAuthorizationCredentials, Depends(credentials)],
    ):
        from sqlalchemy import text

        db.execute(
            text("DELETE FROM sessions WHERE digest=:digest"),
            {"digest": digest(auth.credentials)},
        )
        db.commit()


@router.get("/me")
def me(db: DB, user: Actor):
    from sqlalchemy import text

    memberships = db.execute(
        text("""SELECT w.id,w.name,m.role FROM memberships m
        JOIN workspaces w ON w.id=m.workspace_id WHERE m.user_id=:id ORDER BY w.name"""),
        {"id": user},
    )
    return {"id": user, "workspaces": memberships.mappings().all()}


def scope(db: DB, user: Actor, x_workspace_id: Annotated[UUID, Header()]):
    member = row(
        db,
        "SELECT * FROM memberships WHERE user_id=:u AND workspace_id=:w",
        u=user,
        w=x_workspace_id,
    )
    if not member:
        raise HTTPException(403, "workspace_denied")
    row(
        db,
        "SELECT set_config('rca.workspace',:w,true),set_config('rca.actor',:u,true)",
        w=str(x_workspace_id),
        u=str(user),
    )
    return member


def writer(member=Depends(scope)):
    if member.role != "investigator":
        raise HTTPException(403, "investigator_required")
    return member
