"""Login, logout, password change and "who am I".

A session is a random token in an HttpOnly, Secure, SameSite=Strict cookie; the database keeps only
its hash (app.session). It ends after IDLE_TIMEOUT without a request, ABSOLUTE_TIMEOUT after the
login, at logout, or when the password changes. A temporary password (a new or reset account) must
be changed before anything else (require_user).
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from api.auth import User, check_origin, client_ip, current_user, log_access, login_blocked, pools, settings
from api.config import MARGIN_ROLES, SESSION_COOKIE
from api.models import LoginIn, PasswordIn, UserOut
from api.security import hash_password, needs_rehash, new_token, password_problem, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_out(row) -> UserOut:
    return UserOut(username=row["username"], display_name=row["display_name"], role=row["role"],
                   sees_margin=row["role"] in MARGIN_ROLES, must_change_password=row["must_change_password"])


def _start_session(conn, request: Request, response: Response, user_id: int) -> None:
    token, hashed = new_token()
    now = settings(request).clock()
    conn.execute("insert into app.session (token_hash, user_id, created_at, last_seen_at) values (%s, %s, %s, %s)",
                 (hashed, user_id, now, now))
    response.set_cookie(SESSION_COOKIE, token, httponly=True, secure=True, samesite="strict", path="/")


@router.post("/login", response_model=UserOut, dependencies=[Depends(check_origin)],
             summary="Log in; sets the session cookie")
def login(body: LoginIn, request: Request, response: Response) -> UserOut:
    with pools(request).connection("app") as conn:
        row = conn.execute("select * from app.user_account where username = %s",
                           (body.username.strip().lower(),)).fetchone()
        if login_blocked(conn, request, row["user_id"] if row else None):
            raise HTTPException(429, "too_many_attempts")
        active = row is not None and row["is_active"]
        if not verify_password(row["password_hash"] if active else None, body.password):
            conn.execute("insert into app.access_log (at, user_id, action, ip) values (%s, %s, 'login_failed', %s)",
                         (settings(request).clock(), row["user_id"] if row else None, client_ip(request)))
            raise HTTPException(401, "invalid_credentials")
        if needs_rehash(row["password_hash"]):
            conn.execute("update app.user_account set password_hash = %s where user_id = %s",
                         (hash_password(body.password), row["user_id"]))
        _start_session(conn, request, response, row["user_id"])
        conn.execute("update app.user_account set last_login_at = %s where user_id = %s",
                     (settings(request).clock(), row["user_id"]))
    log_access(request, row["user_id"], "login_ok")
    return _user_out(row)


@router.post("/logout", status_code=204, dependencies=[Depends(check_origin)], summary="Log out everywhere this cookie is")
def logout(request: Request, user: Annotated[User, Depends(current_user)]) -> Response:
    with pools(request).connection("app") as conn:
        conn.execute("delete from app.session where token_hash = %s", (user.token_hash,))
    log_access(request, user.user_id, "logout")
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, httponly=True, secure=True, samesite="strict", path="/")
    return response


@router.post("/password", status_code=204, dependencies=[Depends(check_origin)],
             summary="Change the password; ends every other session of the user")
def change_password(body: PasswordIn, request: Request, user: Annotated[User, Depends(current_user)]) -> Response:
    response = Response(status_code=204)
    with pools(request).connection("app") as conn:
        row = conn.execute("select password_hash from app.user_account where user_id = %s", (user.user_id,)).fetchone()
        if not verify_password(row["password_hash"], body.current_password):
            conn.execute("insert into app.access_log (at, user_id, action, ip) values (%s, %s, 'login_failed', %s)",
                         (settings(request).clock(), user.user_id, client_ip(request)))
            raise HTTPException(403, "wrong_password")
        problem = password_problem(body.new_password, user.username, user.display_name, settings(request).blocked_words)
        if problem:
            raise HTTPException(400, problem)
        conn.execute("""update app.user_account set password_hash = %s, must_change_password = false,
                        password_changed_at = %s where user_id = %s""",
                     (hash_password(body.new_password), settings(request).clock(), user.user_id))
        conn.execute("delete from app.session where user_id = %s", (user.user_id,))
        _start_session(conn, request, response, user.user_id)
    log_access(request, user.user_id, "password_changed")
    return response


@router.get("/me", response_model=UserOut, summary="The logged-in user (also with a temporary password)")
def me(request: Request, user: Annotated[User, Depends(current_user)]) -> UserOut:
    return UserOut(username=user.username, display_name=user.display_name, role=user.role,
                   sees_margin=user.sees_margin, must_change_password=user.must_change_password)
