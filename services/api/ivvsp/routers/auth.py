"""FR-01: registration, OTP verification, login, token refresh and logout."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, crypto
from ..config import get_settings
from ..db import get_db
from ..deps import get_current_user, user_from_token
from ..models import ConsentRecord, OtpCode, RevokedToken, Role, User
from ..schemas import (
    ChangePassword,
    CitizenRegister,
    LoginRequest,
    LogoutRequest,
    Message,
    OtpResend,
    OtpVerify,
    PushTokenIn,
    RefreshRequest,
    RegisterResponse,
    TokenPair,
    UserOut,
)
from ..security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_otp,
    hash_otp,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])
log = logging.getLogger("ivvsp.auth")
MAX_OTP_ATTEMPTS = 5


def user_out(u: User, *, reveal_pii: bool = False) -> UserOut:
    phone = crypto.decrypt(u.phone_enc) if u.phone_enc else None
    cnic = crypto.decrypt(u.cnic_enc) if u.cnic_enc else None
    return UserOut(
        id=u.id, name=u.name, email=u.email, role=u.role, zone_id=u.zone_id, is_active=u.is_active,
        is_verified=u.is_verified, created_at=u.created_at, last_login_at=u.last_login_at,
        phone=phone if reveal_pii else crypto.mask_phone(phone),
        cnic=cnic if reveal_pii else crypto.mask_cnic(cnic),
    )


def _issue_otp(db: Session, user: User) -> str:
    code = generate_otp()
    db.add(OtpCode(user_id=user.id, code_hash=hash_otp(code), purpose="verify_phone",
                   expires_at=datetime.now(timezone.utc) + timedelta(minutes=get_settings().otp_ttl_minutes)))
    # No SMS gateway in this deployment: the code is logged (and returned in dev mode).
    log.info("OTP for user %s: %s", user.id, code)
    return code


def _tokens(user: User) -> TokenPair:
    access, a_exp = create_access_token(user.id, user.role.value, user.zone_id)
    refresh, r_exp = create_refresh_token(user.id, user.role.value)
    return TokenPair(access_token=access, refresh_token=refresh, access_expires_at=a_exp,
                     refresh_expires_at=r_exp, user=user_out(user, reveal_pii=True))


@router.post("/register", response_model=RegisterResponse, status_code=201,
             summary="Citizen self-registration (sends an OTP to the phone number)")
def register(body: CitizenRegister, request: Request, db: Session = Depends(get_db)):
    if not body.consent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "You must accept the privacy policy to register")
    email = body.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    if db.scalar(select(User.id).where(User.phone_index == crypto.blind_index(body.phone))):
        raise HTTPException(status.HTTP_409_CONFLICT, "This phone number is already registered")
    if db.scalar(select(User.id).where(User.cnic_index == crypto.blind_index(body.cnic))):
        raise HTTPException(status.HTTP_409_CONFLICT, "This CNIC is already registered")
    cnic = crypto.normalise(body.cnic)
    cnic_fmt = f"{cnic[:5]}-{cnic[5:12]}-{cnic[12]}"
    user = User(
        name=body.name.strip(), email=email, password_hash=hash_password(body.password), role=Role.CITIZEN,
        cnic_enc=crypto.encrypt(cnic_fmt), cnic_index=crypto.blind_index(cnic),
        phone_enc=crypto.encrypt(body.phone), phone_index=crypto.blind_index(body.phone),
        is_verified=False,
    )
    db.add(user)
    db.flush()
    db.add(ConsentRecord(user_id=user.id, consent_type="privacy_policy", granted=True))
    code = _issue_otp(db, user)
    audit.record(db, "auth.register", actor=user, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return RegisterResponse(user_id=user.id, otp_sent_to=crypto.mask_phone(body.phone),
                            dev_otp=code if get_settings().otp_dev_mode else None)


@router.post("/verify-otp", response_model=TokenPair, summary="Verify the phone OTP and sign in")
def verify_otp(body: OtpVerify, request: Request, db: Session = Depends(get_db)):
    user = db.get(User, body.user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    otp = db.scalars(select(OtpCode).where(OtpCode.user_id == user.id, OtpCode.used.is_(False))
                     .order_by(OtpCode.created_at.desc())).first()
    now = datetime.now(timezone.utc)
    if otp is None or otp.expires_at < now:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code expired. Request a new one.")
    if otp.attempts >= MAX_OTP_ATTEMPTS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Request a new code.")
    if otp.code_hash != hash_otp(body.code):
        otp.attempts += 1
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Incorrect code")
    otp.used = True
    user.is_verified = True
    user.last_login_at = now
    audit.record(db, "auth.otp_verified", actor=user, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return _tokens(user)


@router.post("/resend-otp", response_model=RegisterResponse, summary="Send a new OTP")
def resend_otp(body: OtpResend, db: Session = Depends(get_db)):
    user = db.get(User, body.user_id)
    if user is None or user.is_verified:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Nothing to verify for this account")
    recent = db.scalar(select(OtpCode.created_at).where(OtpCode.user_id == user.id)
                       .order_by(OtpCode.created_at.desc()))
    if recent and recent > datetime.now(timezone.utc) - timedelta(seconds=30):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Please wait 30 seconds before requesting a new code")
    code = _issue_otp(db, user)
    db.commit()
    phone = crypto.decrypt(user.phone_enc) if user.phone_enc else ""
    return RegisterResponse(user_id=user.id, otp_sent_to=crypto.mask_phone(phone),
                            dev_otp=code if get_settings().otp_dev_mode else None)


@router.post("/login", response_model=TokenPair, summary="Email + password login (admins and citizens)")
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        audit.record(db, "auth.login_failed", details={"email": body.email.lower()}, request=request,
                     actor_role="anonymous")
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is disabled")
    if user.role == Role.CITIZEN and not user.is_verified:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            detail={"message": "Phone number not verified", "user_id": str(user.id)})
    user.last_login_at = datetime.now(timezone.utc)
    audit.record(db, "auth.login", actor=user, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return _tokens(user)


@router.post("/refresh", response_model=TokenPair, summary="Exchange a refresh token for a new token pair")
def refresh(body: RefreshRequest, db: Session = Depends(get_db)):
    user, payload = user_from_token(db, body.refresh_token, expected_type="refresh")
    # Rotate: the used refresh token is revoked so it cannot be replayed.
    db.add(RevokedToken(jti=payload["jti"], expires_at=datetime.fromtimestamp(payload["exp"], timezone.utc)))
    db.commit()
    return _tokens(user)


@router.post("/logout", response_model=Message, summary="Revoke the current access token (and refresh token)")
def logout(body: LogoutRequest, request: Request, user: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    auth = request.headers.get("authorization", "")
    tokens = [auth.split(" ", 1)[1]] if " " in auth else []
    if body.refresh_token:
        tokens.append(body.refresh_token)
    for t in tokens:
        try:
            p = decode_token(t)
        except Exception:
            continue
        if str(p.get("sub")) == str(user.id) and db.get(RevokedToken, p["jti"]) is None:
            db.add(RevokedToken(jti=p["jti"], expires_at=datetime.fromtimestamp(p["exp"], timezone.utc)))
    audit.record(db, "auth.logout", actor=user, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return Message(detail="Logged out")


@router.get("/me", response_model=UserOut, summary="Current user profile")
def me(user: User = Depends(get_current_user)):
    return user_out(user, reveal_pii=True)


@router.post("/change-password", response_model=Message)
def change_password(body: ChangePassword, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    audit.record(db, "auth.password_changed", actor=user, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return Message(detail="Password changed")


@router.put("/push-token", response_model=Message, summary="Register the Expo push token of this device")
def set_push_token(body: PushTokenIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.push_token = body.push_token
    db.commit()
    return Message(detail="Push token saved")
