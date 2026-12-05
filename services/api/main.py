import base64
import hashlib
import os
import re
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from threading import BoundedSemaphore
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx2
import psycopg
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, FiniteFloat, StringConstraints, field_validator
from starlette.datastructures import Headers, MutableHeaders

from recognition import MAX_IMAGE_BYTES, compress_image, default_servings, infer, make_serving, sum_totals, upload_filename

SESSION_COOKIE = "fruit_session"
SESSION_LIFETIME = timedelta(days=30)
SESSION_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
PASSWORD_WORKERS = BoundedSemaphore(2)
IMAGE_WORKERS = BoundedSemaphore(4)


class RequestGuards:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return

        async def send_private(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        if scope["method"] not in {"POST", "DELETE"}:
            await self.app(scope, receive, send_private)
            return

        headers = Headers(scope=scope)
        try:
            origin = urlsplit(headers["origin"]) if "origin" in headers else None
        except ValueError:
            origin = urlsplit("")
        if headers.get("sec-fetch-site") not in {None, "same-origin", "none"} or (
            origin is not None
            and (origin.scheme not in {"http", "https"} or origin.netloc.casefold() != headers.get("host", "").casefold())
        ):
            await JSONResponse({"detail": "Запрос должен исходить с этого сайта."}, 403)(scope, receive, send_private)
            return

        # Bound actual received bytes before parsing, including requests without Content-Length.
        limit = MAX_IMAGE_BYTES + 65536 if scope["path"] == "/api/analyses" else 16384
        try:
            declared_length = int(headers.get("content-length", "0"))
        except ValueError:
            await JSONResponse({"detail": "Некорректный размер запроса."}, 400)(scope, receive, send_private)
            return
        if declared_length > limit:
            await JSONResponse({"detail": "Запрос слишком большой."}, 413)(scope, receive, send_private)
            return

        chunks = []
        received = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            received += len(chunk)
            if received > limit:
                await JSONResponse({"detail": "Запрос слишком большой."}, 413)(scope, receive, send_private)
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        async def receive_bounded():
            if chunks:
                body = b"".join(chunks)
                chunks.clear()
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, receive_bounded, send_private)


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: Annotated[str, Field(min_length=8, max_length=256)]

    @field_validator("password")
    @classmethod
    def valid_unicode(cls, password):
        try:
            password.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError("Некорректные символы в пароле.") from error
        return password


class RegisterBody(LoginBody):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]

    @field_validator("name")
    @classmethod
    def printable_name(cls, name):
        if not name.isprintable():
            raise ValueError("Некорректные символы в имени.")
        return name


def parse_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Используйте формат даты ГГГГ-ММ-ДД.")
    return date.fromisoformat(value)


DiaryDate = Annotated[date, BeforeValidator(parse_date)]
PortionGrams = Annotated[FiniteFloat, Field(strict=True, ge=0.01, le=50_000)]


class DiaryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis_id: UUID
    date: DiaryDate
    grams_by_class: Annotated[dict[str, PortionGrams], Field(max_length=4)] = Field(default_factory=dict)


class AnalysisForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image: UploadFile
    kind: Literal["photo", "video"]
    time_seconds: Annotated[FiniteFloat | None, Field(ge=0)] = None
    save: bool | None = None


@asynccontextmanager
async def lifespan(app):
    cookie_secure = os.environ.get("COOKIE_SECURE", "false").strip().lower()
    if cookie_secure not in {"true", "false", "1", "0"}:
        raise ValueError("COOKIE_SECURE must be true or false")
    app.state.cookie_secure = cookie_secure in {"true", "1"}
    with ConnectionPool(
        os.environ["DATABASE_URL"],
        min_size=1,
        max_size=8,
        open=False,
        timeout=5,
        check=ConnectionPool.check_connection,
        kwargs={"autocommit": True, "row_factory": dict_row, "connect_timeout": 5, "options": "-c timezone=UTC"},
    ) as pool:
        with pool.connection() as connection, connection.transaction():
            connection.execute("SELECT pg_advisory_xact_lock(828244120)")
            connection.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"), prepare=False)
        app.state.pool = pool
        with httpx2.Client(
            base_url=os.environ.get("VISION_URL", "http://vision:8001").rstrip("/") + "/",
            timeout=httpx2.Timeout(30, connect=3),
            trust_env=False,
        ) as vision:
            app.state.vision = vision
            yield


app = FastAPI(title="FruitLens API", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json",
              redoc_url=None, swagger_ui_oauth2_redirect_url=None)
app.add_middleware(RequestGuards)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request, error):
    return JSONResponse({"detail": [
        {key: issue[key] for key in ("type", "loc", "msg")} for issue in error.errors()
    ]}, status_code=422)


@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(PoolTimeout)
async def unavailable_database(_request, _error):
    return JSONResponse({"detail": "База данных временно недоступна."}, status_code=503)


@app.get("/health", include_in_schema=False)
@app.get("/api/health", include_in_schema=False)
def health(request: Request):
    with request.app.state.pool.connection(timeout=2) as connection:
        connection.execute("SELECT 1")
    return {"status": "ok"}


def password_digest(password, salt):
    if not PASSWORD_WORKERS.acquire(blocking=False):
        raise HTTPException(429, "Попробуйте ещё раз через несколько секунд.")
    try:
        # OWASP scrypt parameters. Each digest uses approximately 32 MiB.
        return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2)
    finally:
        PASSWORD_WORKERS.release()


def session_hash(token):
    if token and SESSION_TOKEN.fullmatch(token):
        return hashlib.sha256(token.encode("ascii")).digest()
    return None


def optional_user(request: Request):
    token_hash = session_hash(request.cookies.get(SESSION_COOKIE))
    if token_hash is None:
        return None
    with request.app.state.pool.connection() as connection:
        return connection.execute(
            """SELECT users.id, users.email, users.name
               FROM sessions JOIN users ON users.id = sessions.user_id
               WHERE token_hash = %s AND expires_at > now()""",
            (token_hash,),
        ).fetchone()


def signed_in(user=Depends(optional_user)):
    if user is None:
        raise HTTPException(401, "Войдите в аккаунт.")
    return user


def start_session(connection, request, response, user_id):
    previous_hash = session_hash(request.cookies.get(SESSION_COOKIE))
    if previous_hash is not None:
        connection.execute("DELETE FROM sessions WHERE token_hash = %s", (previous_hash,))
    connection.execute("DELETE FROM sessions WHERE expires_at <= now()")
    token = secrets.token_urlsafe(32)
    connection.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, now() + %s)",
        (session_hash(token), user_id, SESSION_LIFETIME),
    )
    response.set_cookie(
        SESSION_COOKIE, token, max_age=int(SESSION_LIFETIME.total_seconds()), path="/api",
        secure=request.app.state.cookie_secure, httponly=True, samesite="lax",
    )


@app.get("/api/auth/me")
def me(user=Depends(optional_user)):
    return {"user": user}


@app.post("/api/auth/register", status_code=201)
def register(body: RegisterBody, request: Request, response: Response):
    salt = secrets.token_bytes(16)
    digest = password_digest(body.password, salt)
    try:
        with request.app.state.pool.connection() as connection, connection.transaction():
            user = connection.execute(
                """INSERT INTO users (id, email, name, password_salt, password_hash)
                   VALUES (%s, %s, %s, %s, %s) RETURNING id, email, name""",
                (uuid4(), body.email.casefold(), body.name, salt, digest),
            ).fetchone()
            start_session(connection, request, response, user["id"])
    except psycopg.errors.UniqueViolation as error:
        raise HTTPException(409, "Аккаунт с таким адресом уже существует.") from error
    return {"user": user}


@app.post("/api/auth/login")
def login(body: LoginBody, request: Request, response: Response):
    with request.app.state.pool.connection() as connection:
        user = connection.execute("SELECT * FROM users WHERE email = %s", (body.email.casefold(),)).fetchone()
    # Hash absent accounts too so the normal timing stays comparable.
    salt = user.pop("password_salt") if user else bytes(16)
    digest = password_digest(body.password, salt)
    if user is None or not secrets.compare_digest(user.pop("password_hash"), digest):
        raise HTTPException(401, "Неверная почта или пароль.")
    with request.app.state.pool.connection() as connection, connection.transaction():
        start_session(connection, request, response, user["id"])
    return {"user": user}


@app.post("/api/auth/logout", status_code=204)
def logout(request: Request, response: Response):
    token_hash = session_hash(request.cookies.get(SESSION_COOKIE))
    if token_hash is not None:
        with request.app.state.pool.connection() as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,))
    response.delete_cookie(SESSION_COOKIE, path="/api", secure=request.app.state.cookie_secure, httponly=True)


def analysis_response(row):
    data = row.pop("data")
    return {**row, **data, "image_url": f"/api/history/{row['id']}/image"}


@app.post("/api/analyses")
def analyze(
    request: Request,
    form: Annotated[AnalysisForm, File()],
    user=Depends(optional_user),
):
    image = form.image
    kind = form.kind
    time_seconds = form.time_seconds
    if kind == "photo" and time_seconds is not None:
        raise HTTPException(422, "Время кадра можно указать для видео.")
    if image.size is not None and image.size > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Изображение должно быть не больше 12 МБ.")
    if not IMAGE_WORKERS.acquire(blocking=False):
        raise HTTPException(429, "Сервис занят. Попробуйте ещё раз через несколько секунд.")
    try:
        jpeg, width, height = compress_image(image.file)
        model, detections = infer(request.app.state.vision, jpeg, width, height)
    finally:
        IMAGE_WORKERS.release()

    servings = default_servings(detections)
    data = {"width": width, "height": height, "model": model, "detections": detections,
            "servings": servings, "totals": sum_totals(servings)}
    filename = upload_filename(image)
    should_save = form.save if form.save is not None else kind == "photo"
    if user is None or not should_save:
        return {"id": None, "filename": filename, "kind": kind, "time_seconds": time_seconds,
                "created_at": datetime.now(UTC), **data,
                "image_url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")}

    with request.app.state.pool.connection() as connection:
        row = connection.execute(
            """INSERT INTO analyses (id, user_id, filename, kind, time_seconds, image_jpeg, data)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id, filename, kind, time_seconds, created_at, data""",
            (uuid4(), user["id"], filename, kind, time_seconds, jpeg, Jsonb(data)),
        ).fetchone()
    return analysis_response(row)


@app.get("/api/history")
def history(request: Request, limit: Annotated[int, Query(ge=1, le=100)] = 20,
            offset: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0, user=Depends(signed_in)):
    with request.app.state.pool.connection() as connection, connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        total = connection.execute("SELECT count(*) FROM analyses WHERE user_id = %s", (user["id"],)).fetchone()["count"]
        rows = connection.execute(
            """SELECT id, filename, kind, time_seconds, created_at, data FROM analyses WHERE user_id = %s
               ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s""",
            (user["id"], limit, offset),
        ).fetchall()
    return {"items": [analysis_response(row) for row in rows], "total": total, "limit": limit, "offset": offset}


@app.get("/api/history/{analysis_id}/image", response_class=Response)
def history_image(analysis_id: UUID, request: Request, user=Depends(signed_in)):
    with request.app.state.pool.connection() as connection:
        row = connection.execute("SELECT image_jpeg FROM analyses WHERE id = %s AND user_id = %s",
                                 (analysis_id, user["id"])).fetchone()
    if row is None:
        raise HTTPException(404, "Снимок не найден.")
    return Response(row["image_jpeg"], media_type="image/jpeg")


@app.delete("/api/history/{analysis_id}", status_code=204)
def delete_analysis(analysis_id: UUID, request: Request, user=Depends(signed_in)):
    with request.app.state.pool.connection() as connection:
        deleted = connection.execute("DELETE FROM analyses WHERE id = %s AND user_id = %s", (analysis_id, user["id"]))
    if deleted.rowcount == 0:
        raise HTTPException(404, "Снимок не найден.")


@app.get("/api/diary")
def diary(date: DiaryDate, request: Request, user=Depends(signed_in)):
    with request.app.state.pool.connection() as connection:
        rows = connection.execute(
            """SELECT id, analysis_id, filename, date, created_at, servings, totals FROM diary
               WHERE user_id = %s AND date = %s ORDER BY created_at DESC, id DESC""",
            (user["id"], date),
        ).fetchall()
    return {"date": date, "items": rows, "totals": sum_totals(row["totals"] for row in rows)}


@app.post("/api/diary", status_code=201)
def add_diary_entry(body: DiaryBody, request: Request, user=Depends(signed_in)):
    with request.app.state.pool.connection() as connection, connection.transaction():
        analysis = connection.execute("SELECT filename, data FROM analyses WHERE id = %s AND user_id = %s FOR KEY SHARE",
                                      (body.analysis_id, user["id"])).fetchone()
        if analysis is None:
            raise HTTPException(404, "Снимок не найден.")
        defaults = {serving["class_name"]: serving for serving in analysis["data"]["servings"]}
        if not defaults:
            raise HTTPException(422, "На снимке нет распознанных фруктов.")
        if body.grams_by_class.keys() - defaults.keys():
            raise HTTPException(422, "Укажите массу только для распознанных фруктов.")
        servings = [make_serving(name, serving["count"], body.grams_by_class.get(name, serving["grams"]), serving["per_100g"])
                    for name, serving in defaults.items()]
        return connection.execute(
            """INSERT INTO diary (id, user_id, analysis_id, filename, date, servings, totals)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id, analysis_id, filename, date, created_at, servings, totals""",
            (uuid4(), user["id"], body.analysis_id, analysis["filename"], body.date, Jsonb(servings), Jsonb(sum_totals(servings))),
        ).fetchone()


@app.delete("/api/diary/{entry_id}", status_code=204)
def delete_diary_entry(entry_id: UUID, request: Request, user=Depends(signed_in)):
    with request.app.state.pool.connection() as connection:
        deleted = connection.execute("DELETE FROM diary WHERE id = %s AND user_id = %s", (entry_id, user["id"]))
    if deleted.rowcount == 0:
        raise HTTPException(404, "Запись не найдена.")
