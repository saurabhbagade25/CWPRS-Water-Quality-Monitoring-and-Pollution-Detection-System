import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from .. import config
from ..database import get_db
from ..models import AdminEmailGrant, User
from ..schemas import GoogleLoginIn, LoginIn, RegisterIn, TokenOut, UserOut
from ..security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
    require_admin,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class UserRoleIn(BaseModel):
    role: Literal["ADMIN", "VIEWER"]


class AdminEmailIn(BaseModel):
    email: EmailStr


@router.post("/register", response_model=TokenOut, status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    email = data.email.lower()
    if email in config.ADMIN_EMAILS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This administrator account must be created with verified Google sign-in")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    user = User(
        name=data.name.strip(), email=email, password_hash=hash_password(data.password), role="VIEWER"
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered") from exc
    db.refresh(user)
    return TokenOut(access_token=create_access_token(user.id), user=user)


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return TokenOut(access_token=create_access_token(user.id), user=user)


@router.post("/google", response_model=TokenOut)
def google_login(data: GoogleLoginIn, db: Session = Depends(get_db)):
    if not config.GOOGLE_CLIENT_ID:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Google sign-in is not configured on this server",
        )

    try:
        from google.auth import exceptions as google_auth_exceptions
        from google.auth.transport.requests import Request as GoogleRequest
        from google.oauth2 import id_token
    except ImportError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Google sign-in dependencies are missing; install backend requirements",
        ) from exc

    try:
        claims = id_token.verify_oauth2_token(
            data.credential, GoogleRequest(), audience=config.GOOGLE_CLIENT_ID
        )
    except google_auth_exceptions.TransportError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Could not reach Google's token verification service",
        ) from exc
    except (ValueError, google_auth_exceptions.GoogleAuthError) as exc:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Google sign-in token is invalid or expired",
        ) from exc

    email = str(claims.get("email", "")).strip().lower()
    if not email or claims.get("email_verified") is not True:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Google sign-in requires a verified email address",
        )

    user = db.scalar(select(User).where(User.email == email))
    has_admin_grant = email in config.ADMIN_EMAILS or db.get(AdminEmailGrant, email) is not None
    if user is None:
        name = str(claims.get("name") or email.partition("@")[0]).strip()[:100]
        new_user = User(
            name=name or email,
            email=email,
            # Google-only accounts get a high-entropy password they never receive.
            password_hash=hash_password(secrets.token_urlsafe(48)),
            role="ADMIN" if has_admin_grant else "VIEWER",
            google_email_verified=True,
        )
        db.add(new_user)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "Could not create the Google account; please try again",
                ) from exc
        else:
            db.refresh(new_user)
            user = new_user

    changed = False
    if not user.google_email_verified:
        user.google_email_verified = True
        changed = True
    if has_admin_grant and user.role != "ADMIN":
        user.role = "ADMIN"
        changed = True
    if changed:
        db.commit()
        db.refresh(user)
    return TokenOut(access_token=create_access_token(user.id), user=user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.get("/admin/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return db.scalars(select(User).order_by(User.created_at, User.id)).all()


@router.get("/admin/admin-emails")
def list_admin_emails(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    grants = db.scalars(select(AdminEmailGrant).order_by(AdminEmailGrant.email)).all()
    grant_by_email = {grant.email: grant for grant in grants}
    emails = set(config.ADMIN_EMAILS) | set(grant_by_email)
    users = db.scalars(select(User).where(User.email.in_(emails))).all() if emails else []
    user_by_email = {user.email: user for user in users}

    result = []
    for email in sorted(emails):
        user = user_by_email.get(email)
        grant = grant_by_email.get(email)
        grantor = db.get(User, grant.granted_by_user_id) if grant and grant.granted_by_user_id else None
        result.append({
            "email": email,
            "source": "bootstrap" if email in config.ADMIN_EMAILS else "admin",
            "created_at": grant.created_at if grant else None,
            "granted_by_email": grantor.email if grantor else None,
            "account_registered": user is not None,
            "google_email_verified": bool(user and user.google_email_verified),
            "role": user.role if user else None,
        })
    return result


@router.post("/admin/admin-emails", status_code=status.HTTP_201_CREATED)
def add_admin_email(
    data: AdminEmailIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin),
):
    email = str(data.email).strip().lower()
    if email in config.ADMIN_EMAILS or db.get(AdminEmailGrant, email) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This email is already authorized for Admin access")

    grant = AdminEmailGrant(email=email, granted_by_user_id=actor.id)
    db.add(grant)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This email is already authorized for Admin access") from exc
    return {"email": email, "source": "admin", "account_registered": db.scalar(select(User.id).where(User.email == email)) is not None}


@router.delete("/admin/admin-emails/{email}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def remove_admin_email(
    email: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    normalized_email = email.strip().lower()
    if normalized_email in config.ADMIN_EMAILS:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bootstrap administrator emails are managed in backend/.env")
    grant = db.get(AdminEmailGrant, normalized_email)
    if grant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Authorized Admin email not found")

    target = db.scalar(select(User).where(User.email == normalized_email))
    if target is not None and target.role == "ADMIN":
        admin_count = db.scalar(select(func.count()).select_from(User).where(User.role == "ADMIN")) or 0
        if admin_count <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "You cannot remove the only administrator")
        target.role = "VIEWER"
    db.delete(grant)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/admin/users/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: int,
    data: UserRoleIn,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if data.role == "ADMIN" and not target.google_email_verified:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The user must sign in with their verified Google account before becoming an Admin",
        )
    if data.role == "ADMIN" and target.email not in config.ADMIN_EMAILS and db.get(AdminEmailGrant, target.email) is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Add this Google email to the authorized Admin list first",
        )
    if actor.id == target.id and data.role != "ADMIN":
        admins = db.scalar(select(func.count()).select_from(User).where(User.role == "ADMIN")) or 0
        if admins <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "You cannot remove the only administrator")
    target.role = data.role
    db.commit()
    db.refresh(target)
    return target
