"""FR-01: registration with email verification, sign-in with two-factor for staff, lockout,
token refresh, logout and password reset."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session, object_session

from .. import audit, crypto, mailer, mfa
from ..config import get_settings
from ..db import DB
from ..deps import get_current_user, load_access, user_from_token
from ..models import ConsentRecord, OtpCode, RevokedToken, Role, User
from ..schemas import (
    ChangePassword,
    CitizenRegister,
    ForgotPassword,
    ForgotPasswordOut,
    LoginRequest,
    LogoutRequest,
    Message,
    MfaChallenge,
    MfaCodeIn,
    MfaDisableIn,
    MfaEnabledOut,
    MfaResendOut,
    MfaSetupOut,
    MfaTokenIn,
    OtpResend,
    OtpVerify,
    PasswordChanged,
    PushTokenIn,
    RefreshRequest,
    RegisterResponse,
    ResetPasswordWithCode,
    TokenPair,
    UserOut,
)
from ..security import (
    create_access_token,
    create_media_token,
    create_mfa_token,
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
VERIFY_PURPOSES = ("verify_phone", "verify_account")   # verify_phone: codes issued before email delivery
RESET_PURPOSE = "reset_password"
LOGIN_PURPOSE = "login"
_DUMMY_HASH: str | None = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def mask_email(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}{'*' * max(len(name) - 1, 2)}@{domain}"


def needs_mfa(u: User) -> bool:
    return u.role != Role.CITIZEN and (u.totp_enabled or u.role.value in get_settings().mfa_roles)


def user_out(u: User, *, reveal_pii: bool = False) -> UserOut:
    phone = crypto.decrypt(u.phone_enc) if u.phone_enc else None
    cnic = crypto.decrypt(u.cnic_enc) if u.cnic_enc else None
    staff = u.role != Role.CITIZEN
    if staff:
        load_access(object_session(u), u)
    locked = u.locked_until if u.locked_until and u.locked_until > _now() else None
    return UserOut(
        id=u.id, name=u.name, email=u.email, role=u.role, zone_id=u.zone_id, society_id=u.society_id,
        zone_ids=sorted(u.zone_ids) if staff and u.zone_ids is not None else None,
        gate_ids=sorted(u.gate_ids) if staff and u.gate_ids is not None else None,
        permissions=sorted(u.permissions) if staff else [], is_active=u.is_active,
        is_verified=u.is_verified, created_at=u.created_at, last_login_at=u.last_login_at,
        phone=phone if reveal_pii else crypto.mask_phone(phone),
        cnic=cnic if reveal_pii else crypto.mask_cnic(cnic),
        mfa_enabled=bool(u.totp_enabled), mfa_required=needs_mfa(u) and u.role.value in get_settings().mfa_roles,
        locked_until=locked,
    )


def _issue_otp(db: Session, user: User, purpose: str = "verify_account") -> str:
    """New code; earlier unused codes for the same purpose stop working."""
    purposes = VERIFY_PURPOSES if purpose in VERIFY_PURPOSES else (purpose,)
    db.execute(update(OtpCode).where(OtpCode.user_id == user.id, OtpCode.purpose.in_(purposes),
                                     OtpCode.used.is_(False)).values(used=True))
    code = generate_otp()
    db.add(OtpCode(user_id=user.id, code_hash=hash_otp(code), purpose=purpose,
                   expires_at=_now() + timedelta(minutes=get_settings().otp_ttl_minutes)))
    if get_settings().otp_dev_mode:
        log.info("dev mode: %s code for user %s is %s", purpose, user.id, code)
    return code


def _check_code(db: Session, user: User, purposes: tuple[str, ...], code: str) -> OtpCode:
    otp = db.scalars(select(OtpCode).where(OtpCode.user_id == user.id, OtpCode.used.is_(False),
                                           OtpCode.purpose.in_(purposes))
                     .order_by(OtpCode.created_at.desc())).first()
    if otp is None or otp.expires_at < _now():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code expired. Request a new one.")
    if otp.attempts >= MAX_OTP_ATTEMPTS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Request a new code.")
    if otp.code_hash != hash_otp(code):
        otp.attempts += 1
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Incorrect code")
    return otp


def _tokens(user: User) -> TokenPair:
    access, a_exp = create_access_token(user.id, user.role.value, user.zone_id)
    refresh, r_exp = create_refresh_token(user.id, user.role.value)
    return TokenPair(access_token=access, refresh_token=refresh, access_expires_at=a_exp,
                     refresh_expires_at=r_exp, user=user_out(user, reveal_pii=True),
                     media_token=create_media_token(user.id, user.role.value))


# ------------------------------------------------------------------ lockout
def _lock_error(user: User) -> HTTPException:
    secs = max(1, int((user.locked_until - _now()).total_seconds()))
    mins = (secs + 59) // 60
    return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                         f"Account locked after too many failed attempts. Try again in {mins} minute{'s' if mins != 1 else ''}.",
                         headers={"Retry-After": str(secs)})


def _ensure_unlocked(user: User) -> None:
    if user.locked_until and user.locked_until > _now():
        raise _lock_error(user)


def _failed(db: Session, user: User, request: Request, action: str) -> None:
    """Count a wrong password or code; lock the account once the limit is reached."""
    s = get_settings()
    user.failed_logins = (user.failed_logins or 0) + 1
    audit.record(db, action, actor=user, resource_type="user", resource_id=user.id, request=request,
                 details={"failures": user.failed_logins})
    if user.failed_logins >= s.login_max_failures:
        user.locked_until = _now() + timedelta(minutes=s.login_lockout_minutes)
        user.failed_logins = 0
        audit.record(db, "auth.account_locked", actor=user, resource_type="user", resource_id=user.id,
                     request=request, details={"minutes": s.login_lockout_minutes})
    db.commit()


def _signed_in(db: Session, user: User, request: Request, method: str) -> TokenPair:
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = _now()
    audit.record(db, "auth.login", actor=user, resource_type="user", resource_id=user.id, request=request,
                 details={"method": method})
    db.commit()
    return _tokens(user)


def _revoke(db: Session, payload: dict) -> None:
    if db.get(RevokedToken, payload["jti"]) is None:
        db.add(RevokedToken(jti=payload["jti"], expires_at=datetime.fromtimestamp(payload["exp"], timezone.utc)))


# ------------------------------------------------------------------ registration (citizens)
@router.post("/register", response_model=RegisterResponse, status_code=201,
             summary="Citizen self-registration (emails a verification code)")
def register(body: CitizenRegister, request: Request, db: Session = DB):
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
    try:
        mailer.send_verification_code(email, user.name, code)
    except mailer.MailError:
        db.rollback()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "We could not send the verification email. Please try again in a few minutes.")
    audit.record(db, "auth.register", actor=user, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return RegisterResponse(user_id=user.id, otp_sent_to=mask_email(email),
                            dev_otp=code if get_settings().otp_dev_mode else None)


@router.post("/verify-otp", response_model=TokenPair, summary="Verify the emailed code and sign in")
def verify_otp(body: OtpVerify, request: Request, db: Session = DB):
    user = db.get(User, body.user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    otp = _check_code(db, user, VERIFY_PURPOSES, body.code)
    otp.used = True
    user.is_verified = True
    audit.record(db, "auth.otp_verified", actor=user, resource_type="user", resource_id=user.id, request=request)
    return _signed_in(db, user, request, "email_code")


@router.post("/resend-otp", response_model=RegisterResponse, summary="Email a new verification code")
def resend_otp(body: OtpResend, db: Session = DB):
    user = db.get(User, body.user_id)
    if user is None or user.is_verified:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Nothing to verify for this account")
    recent = db.scalar(select(OtpCode.created_at).where(OtpCode.user_id == user.id)
                       .order_by(OtpCode.created_at.desc()))
    if recent and recent > _now() - timedelta(seconds=30):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Please wait 30 seconds before requesting a new code")
    code = _issue_otp(db, user)
    try:
        mailer.send_verification_code(user.email, user.name, code)
    except mailer.MailError:
        db.rollback()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "We could not send the email. Please try again shortly.")
    db.commit()
    return RegisterResponse(user_id=user.id, otp_sent_to=mask_email(user.email),
                            dev_otp=code if get_settings().otp_dev_mode else None)


# ------------------------------------------------------------------ sign-in
@router.post("/login", response_model=TokenPair | MfaChallenge,
             summary="Email + password sign-in. Staff with two-factor get an MfaChallenge instead of tokens")
def login(body: LoginRequest, request: Request, db: Session = DB):
    global _DUMMY_HASH
    email = body.email.lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        _ensure_unlocked(user)
    if user is None:
        # same work as a real check, so response time does not reveal which emails exist
        _DUMMY_HASH = _DUMMY_HASH or hash_password("not-a-real-password-1")
        verify_password(body.password, _DUMMY_HASH)
        audit.record(db, "auth.login_failed", details={"email": email}, request=request, actor_role="anonymous")
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if not verify_password(body.password, user.password_hash):
        _failed(db, user, request, "auth.login_failed")
        if user.locked_until and user.locked_until > _now():
            raise _lock_error(user)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is disabled")
    if user.role == Role.CITIZEN and (not user.is_verified or get_settings().citizen_login_code):
        return _email_challenge(db, user)
    if needs_mfa(user):
        stage = "verify" if user.totp_enabled else "setup"
        token, exp = create_mfa_token(user.id, user.role.value, stage)
        user.failed_logins = 0
        db.commit()
        return MfaChallenge(mfa_setup=stage == "setup", mfa_token=token, expires_at=exp, name=user.name)
    return _signed_in(db, user, request, "password")


def _email_challenge(db: Session, user: User) -> MfaChallenge:
    """Citizen two-step sign-in: email a code. For an unverified account the code also verifies it."""
    purpose = LOGIN_PURPOSE if user.is_verified else "verify_account"
    code = _issue_otp(db, user, purpose)
    try:
        (mailer.send_login_code if user.is_verified else mailer.send_verification_code)(user.email, user.name, code)
    except mailer.MailError:
        db.rollback()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "We could not send your sign-in code. Please try again in a few minutes.")
    token, exp = create_mfa_token(user.id, user.role.value, "email")
    user.failed_logins = 0
    db.commit()
    return MfaChallenge(mfa_setup=False, mfa_token=token, expires_at=exp, name=user.name, method="email",
                        sent_to=mask_email(user.email), dev_otp=code if get_settings().otp_dev_mode else None)


def _mfa_subject(db: Session, request: Request, mfa_token: str | None, stage: str | None = None) -> tuple[User, dict | None]:
    """The user behind an mfa_token (mid sign-in) or, without one, the signed-in user."""
    if mfa_token:
        user, payload = user_from_token(db, mfa_token, expected_type="mfa")
        if stage and payload.get("stage") != stage:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This sign-in step does not apply. Please sign in again.")
        return user, payload
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    user, _ = user_from_token(db, auth.split(" ", 1)[1])
    return user, None


@router.post("/mfa/setup", response_model=MfaSetupOut,
             summary="Start adding an authenticator app: returns the secret and a QR-code link")
def mfa_setup(body: MfaTokenIn, request: Request, db: Session = DB):
    user, _ = _mfa_subject(db, request, body.mfa_token, stage="setup")
    if user.role == Role.CITIZEN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Two-factor sign-in is for staff accounts")
    if user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-factor sign-in is already on for this account")
    secret = mfa.new_secret()
    user.totp_secret_enc = crypto.encrypt(secret)
    db.commit()
    return MfaSetupOut(secret=secret, otpauth_uri=mfa.provisioning_uri(secret, user.email), account=user.email,
                       issuer="IVVSP")


@router.post("/mfa/enable", response_model=MfaEnabledOut,
             summary="Confirm the app's first code; turns two-factor on and returns recovery codes")
def mfa_enable(body: MfaCodeIn, request: Request, db: Session = DB):
    user, payload = _mfa_subject(db, request, body.mfa_token, stage="setup")
    _ensure_unlocked(user)
    if user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-factor sign-in is already on for this account")
    secret = crypto.decrypt(user.totp_secret_enc) if user.totp_secret_enc else None
    if not secret:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Start the setup first")
    step = mfa.verify(secret, body.code)
    if step is None:
        _failed(db, user, request, "auth.mfa_failed")
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Incorrect code. Check that the phone's time is set automatically and try the newest code.")
    codes, hashes = mfa.new_recovery_codes()
    user.totp_enabled = True
    user.totp_last_step = step
    user.recovery_codes = hashes
    audit.record(db, "auth.mfa_enabled", actor=user, resource_type="user", resource_id=user.id, request=request)
    session = None
    if payload is not None:
        _revoke(db, payload)
        session = _signed_in(db, user, request, "password+totp")
    else:
        db.commit()
    return MfaEnabledOut(recovery_codes=codes, session=session)


@router.post("/mfa/verify", response_model=TokenPair,
             summary="Second sign-in step: the authenticator app's code (or a recovery code)")
def mfa_verify(body: MfaCodeIn, request: Request, db: Session = DB):
    if not body.mfa_token:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "mfa_token is required")
    user, payload = _mfa_subject(db, request, body.mfa_token)
    if payload.get("stage") == "email":
        _ensure_unlocked(user)
        otp = _check_code(db, user, VERIFY_PURPOSES + (LOGIN_PURPOSE,), body.code)
        otp.used = True
        user.is_verified = True          # the code proves the email address belongs to them
        _revoke(db, payload)
        return _signed_in(db, user, request, "password+email_code")
    if payload.get("stage") != "verify":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This sign-in step does not apply. Please sign in again.")
    _ensure_unlocked(user)
    secret = crypto.decrypt(user.totp_secret_enc) if user.totp_secret_enc else None
    if not user.totp_enabled or not secret:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Two-factor sign-in is not set up. Please sign in again.")
    step = mfa.verify(secret, body.code, user.totp_last_step)
    method = "password+totp"
    if step is not None:
        user.totp_last_step = step
    else:
        remaining = mfa.use_recovery(user.recovery_codes, body.code)
        if remaining is None:
            _failed(db, user, request, "auth.mfa_failed")
            if user.locked_until and user.locked_until > _now():
                raise _lock_error(user)
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Incorrect code")
        user.recovery_codes = remaining
        method = "password+recovery_code"
        audit.record(db, "auth.recovery_code_used", actor=user, resource_type="user", resource_id=user.id,
                     request=request, details={"remaining": len(remaining)})
    _revoke(db, payload)
    return _signed_in(db, user, request, method)


@router.post("/mfa/resend", response_model=MfaResendOut, summary="Email a new sign-in code (citizen two-step sign-in)")
def mfa_resend(body: MfaTokenIn, request: Request, db: Session = DB):
    if not body.mfa_token:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "mfa_token is required")
    user, _ = _mfa_subject(db, request, body.mfa_token, stage="email")
    _ensure_unlocked(user)
    recent = db.scalar(select(OtpCode.created_at).where(OtpCode.user_id == user.id)
                       .order_by(OtpCode.created_at.desc()))
    if recent and recent > _now() - timedelta(seconds=30):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Please wait 30 seconds before requesting a new code")
    purpose = LOGIN_PURPOSE if user.is_verified else "verify_account"
    code = _issue_otp(db, user, purpose)
    try:
        (mailer.send_login_code if user.is_verified else mailer.send_verification_code)(user.email, user.name, code)
    except mailer.MailError:
        db.rollback()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "We could not send the email. Please try again shortly.")
    db.commit()
    return MfaResendOut(sent_to=mask_email(user.email), dev_otp=code if get_settings().otp_dev_mode else None)


def _check_second_factor(db: Session, user: User, request: Request, code: str) -> None:
    secret = crypto.decrypt(user.totp_secret_enc) if user.totp_secret_enc else None
    step = mfa.verify(secret, code, user.totp_last_step) if secret else None
    if step is not None:
        user.totp_last_step = step
        return
    remaining = mfa.use_recovery(user.recovery_codes, code)
    if remaining is None:
        _failed(db, user, request, "auth.mfa_failed")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Incorrect code")
    user.recovery_codes = remaining


@router.post("/mfa/recovery-codes", response_model=MfaEnabledOut,
             summary="Replace the recovery codes (needs a current app code)")
def mfa_new_recovery_codes(body: MfaCodeIn, request: Request, user: User = Depends(get_current_user), db: Session = DB):
    _ensure_unlocked(user)
    if not user.totp_enabled:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Two-factor sign-in is not on")
    _check_second_factor(db, user, request, body.code)
    codes, hashes = mfa.new_recovery_codes()
    user.recovery_codes = hashes
    audit.record(db, "auth.mfa_recovery_codes_replaced", actor=user, resource_type="user", resource_id=user.id,
                 request=request)
    db.commit()
    return MfaEnabledOut(recovery_codes=codes)


@router.post("/mfa/disable", response_model=Message, summary="Turn two-factor off (only where the role allows it)")
def mfa_disable(body: MfaDisableIn, request: Request, user: User = Depends(get_current_user), db: Session = DB):
    _ensure_unlocked(user)
    if user.role.value in get_settings().mfa_roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Two-factor sign-in is required for your role")
    if not user.totp_enabled:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Two-factor sign-in is not on")
    if not verify_password(body.password, user.password_hash):
        _failed(db, user, request, "auth.mfa_failed")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Password is incorrect")
    _check_second_factor(db, user, request, body.code)
    user.totp_enabled = False
    user.totp_secret_enc = None
    user.totp_last_step = None
    user.recovery_codes = []
    audit.record(db, "auth.mfa_disabled", actor=user, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return Message(detail="Two-factor sign-in turned off")


# ------------------------------------------------------------------ passwords
@router.post("/forgot-password", response_model=ForgotPasswordOut,
             summary="Email a password-reset code (same answer whether or not the account exists)")
def forgot_password(body: ForgotPassword, request: Request, db: Session = DB):
    email = body.email.lower()
    answer = ForgotPasswordOut(detail="If an account exists for this email, a reset code has been sent.")
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active:
        return answer
    recent = db.scalar(select(OtpCode.created_at).where(OtpCode.user_id == user.id, OtpCode.purpose == RESET_PURPOSE)
                       .order_by(OtpCode.created_at.desc()))
    if recent and recent > _now() - timedelta(seconds=60):
        return answer
    code = _issue_otp(db, user, RESET_PURPOSE)
    try:
        mailer.send_reset_code(email, user.name, code)
    except mailer.MailError:
        db.rollback()
        log.error("password reset email to user %s failed", user.id)
        return answer
    audit.record(db, "auth.password_reset_requested", actor=user, resource_type="user", resource_id=user.id,
                 request=request)
    db.commit()
    if get_settings().otp_dev_mode:
        answer.dev_otp = code
    return answer


@router.post("/reset-password", response_model=Message, summary="Set a new password with the emailed code")
def reset_password(body: ResetPasswordWithCode, request: Request, db: Session = DB):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code expired. Request a new one.")
    otp = _check_code(db, user, (RESET_PURPOSE,), body.code)
    otp.used = True
    user.password_hash = hash_password(body.new_password)
    user.tokens_valid_after = _now()
    user.failed_logins = 0
    user.locked_until = None
    if user.role == Role.CITIZEN:
        user.is_verified = True      # the code proves the email address belongs to them
    audit.record(db, "auth.password_reset", actor=user, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return Message(detail="Password changed. Sign in with the new password.")


@router.post("/change-password", response_model=PasswordChanged,
             summary="Change your password; other devices are signed out and this one gets new tokens")
def change_password(body: ChangePassword, request: Request, user: User = Depends(get_current_user),
                    db: Session = DB):
    _ensure_unlocked(user)
    if not verify_password(body.current_password, user.password_hash):
        _failed(db, user, request, "auth.password_change_failed")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    user.tokens_valid_after = _now()
    audit.record(db, "auth.password_changed", actor=user, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return PasswordChanged(detail="Password changed", session=_tokens(user))


@router.post("/refresh", response_model=TokenPair, summary="Exchange a refresh token for a new token pair")
def refresh(body: RefreshRequest, db: Session = DB):
    user, payload = user_from_token(db, body.refresh_token, expected_type="refresh")
    # Rotate: the used refresh token is revoked so it cannot be replayed.
    db.add(RevokedToken(jti=payload["jti"], expires_at=datetime.fromtimestamp(payload["exp"], timezone.utc)))
    db.commit()
    return _tokens(user)


@router.post("/logout", response_model=Message, summary="Revoke the current access token (and refresh token)")
def logout(body: LogoutRequest, request: Request, user: User = Depends(get_current_user),
           db: Session = DB):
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
    user.push_token = None                                 # this phone stops receiving the account's notifications
    audit.record(db, "auth.logout", actor=user, resource_type="user", resource_id=user.id, request=request)
    db.commit()
    return Message(detail="Logged out")


@router.get("/me", response_model=UserOut, summary="Current user profile")
def me(user: User = Depends(get_current_user)):
    return user_out(user, reveal_pii=True)


@router.put("/push-token", response_model=Message, summary="Register this phone for notifications (null turns them off)")
def set_push_token(body: PushTokenIn, user: User = Depends(get_current_user), db: Session = DB):
    if body.push_token:                                    # a shared phone belongs to whoever signed in last
        db.execute(update(User).where(User.push_token == body.push_token, User.id != user.id).values(push_token=None))
    user.push_token = body.push_token
    db.commit()
    return Message(detail="Push token saved" if body.push_token else "Notifications turned off")
