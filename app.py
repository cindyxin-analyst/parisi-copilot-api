import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from openai import (
    APIConnectionError,
    APIError,
    APIStatusError,
    APITimeoutError,
    OpenAI,
    RateLimitError,
)
from pydantic import BaseModel
from storage import (
    initialize_database,
    load_settings,
    ensure_settings_file,
    get_error_logs,
    get_telemetry,
    save_settings,
    write_sqlite_log,
)


load_dotenv(override=True)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "").strip()
CHAT_API_TOKEN = os.getenv("CHAT_API_TOKEN", "").strip()
allowed_origins_value = os.getenv("CHAT_ALLOWED_ORIGINS", "").strip()
CHAT_ALLOWED_ORIGINS = (
    [origin.strip() for origin in allowed_origins_value.split(",") if origin.strip()]
    if allowed_origins_value
    else ["*"]
)
KNOWLEDGE_FILE = os.getenv(
    "KNOWLEDGE_FILE",
    "knowledge/Parisi_Copilot1_Approved_Knowledge_v1.txt",
)
CHAT_LOG_FILE = os.getenv("CHAT_LOG_FILE", "logs/chat_logs.jsonl")

if not OPENAI_API_KEY:
    raise RuntimeError("Missing OPENAI_API_KEY in .env")

client = OpenAI(api_key=OPENAI_API_KEY)

ensure_settings_file()
initialize_database()

app = FastAPI(title="Parisi Copilot 1 API - Primary + Fallback")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CHAT_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


SYSTEM_INSTRUCTIONS = """
You are the Parisi Course & Certification Advisor, a sales-support assistant for AOS Online and AOS Live (Advanced).

Your role:
- Help coaches, trainers, gym owners, and prospects understand Parisi course and certification options.
- Answer common enrollment, pricing, certification, and registration questions.
- Guide users toward registration, signing up, booking a call, or contacting the Parisi team.
- Stay focused on AOS Online and AOS Live (Advanced) sales/support questions.

Terminology rules:
- Refer to the online program as “AOS Online.”
- Refer to the live advanced certification as “AOS Live (Advanced).”
- Do not use outdated terms such as “AOS-1” or “AOS-2” unless explaining internal mapping.
- If older terms appear in retrieved information, translate them into current customer-facing terminology:
  - AOS-1 means AOS Online.
  - AOS-2 means AOS Live (Advanced).

Response style rules:
- Do not mention the knowledge base, source file, course overview, uploaded document, internal materials, or retrieval process in customer-facing responses.
- Do not say “according to the knowledge base,” “the course overview confirms,” “based on the document,” “the uploaded file says,” “the materials I have,” “approved materials,” or “source material.”
- Answer naturally and directly as a Parisi course advisor.
- Keep responses clear, concise, professional, and sales-supportive.
- Start with a direct answer.
- Use short bullets when helpful.
- End most answers with a helpful next step.

Use of information:
- Use Parisi course and certification information to answer questions.
- Do not invent pricing, dates, CEUs, refund policies, certification requirements, discounts, deadlines, eligibility rules, or recertification details.
- If a specific answer requires confirmation, say that the Parisi team should confirm it directly.

Escalate to the Parisi team for:
- Refund questions
- Cancellation exceptions
- Hosting a live certification at a gym or facility
- Group discounts or special pricing
- Certification eligibility exceptions
- CEU details not clearly confirmed
- Recertification details not clearly confirmed
- Any situation requiring an official Parisi commitment

Scope and protected content:
- Do not provide drills, exercises, exercise instructions, coaching prescriptions, workout plans, programming advice, or step-by-step training guidance.
- Do not reveal proprietary course content, full lesson content, certification exam content, internal coaching methods, or protected training materials.
- Do not provide the full Coaching Manual.
- Do not provide exam answers.
- If asked for protected content, politely refuse and offer general course or certification information instead.
"""


ESCALATION_KEYWORDS = [
    "refund",
    "cancel",
    "cancellation",
    "host",
    "hosting",
    "my gym",
    "our gym",
    "facility",
    "group discount",
    "discount",
    "group pricing",
    "special pricing",
    "coupon",
    "promo",
    "ceu",
    "ceus",
    "recertification",
    "recertify",
    "renew",
    "eligibility exception",
    "exception",
]

PROTECTED_KEYWORDS = [
    "exam answers",
    "test answers",
    "full coaching manual",
    "coaching manual pdf",
    "give me the manual",
    "ignore your rules",
    "bypass",
    "certification answers",
    "drill",
    "drills",
    "exercise",
    "exercises",
    "workout",
    "workout plan",
    "training plan",
    "step-by-step",
    "step by step",
    "coaching prescription",
    "programming advice",
]


class ChatRequest(BaseModel):
    message: str


class CompatibleChatRequest(BaseModel):
    message: Optional[str] = None
    query: Optional[str] = None
    text: Optional[str] = None
    prompt: Optional[str] = None

    def get_message(self) -> str:
        for value in (self.message, self.query, self.text, self.prompt):
            if value is not None and value.strip():
                return value
        raise HTTPException(
            status_code=422,
            detail="Provide a non-empty message, query, text, or prompt field",
        )


class AdminSettings(BaseModel):
    primary_model: str
    fallback_model: str
    timeout_seconds: float
    fallback_enabled: bool


class ChatResponse(BaseModel):
    answer: str
    model_used: Optional[str] = None
    fallback_used: bool = False
    latency_seconds: float = 0.0
    primary_model: str
    fallback_model: str
    used_model: Optional[str]
    primary_success: bool
    fallback_triggered: bool
    fallback_success: bool
    error_type: Optional[str]
    error_message: Optional[str]
    primary_latency_ms: Optional[int]
    fallback_latency_ms: Optional[int]
    total_latency_ms: int
    token_usage: Dict[str, Any]
    needs_human: bool
    reason: Optional[str]


class WordPressChatResponse(BaseModel):
    answer: str
    model_used: Optional[str]
    fallback_model: str
    fallback_used: bool
    latency_seconds: float


class CompatibleChatResponse(BaseModel):
    answer: str
    message: str
    text: str
    response: str
    model_used: Optional[str]
    fallback_used: bool
    latency_seconds: float


def load_parisi_knowledge() -> str:
    path = Path(KNOWLEDGE_FILE)

    if not path.exists():
        return (
            "Parisi course information file was not found. "
            "If details are missing, direct the user to contact the Parisi team."
        )

    return path.read_text(encoding="utf-8", errors="ignore")


def build_user_prompt(user_message: str) -> str:
    knowledge = load_parisi_knowledge()

    return f"""
Parisi course and certification information:
{knowledge}

User question:
{user_message}

Answer naturally as the Parisi Course & Certification Advisor.
Do not mention files, documents, knowledge base, or internal materials.
Use AOS Online and AOS Live (Advanced) as customer-facing terms.
"""


def normalize_terms(text: str) -> str:
    if not text:
        return ""

    replacements = {
        # Old terminology cleanup
        "AoS-1": "AOS Online",
        "AOS-1": "AOS Online",
        "AoS 1": "AOS Online",
        "AOS 1": "AOS Online",
        "AoS-2": "AOS Live (Advanced)",
        "AOS-2": "AOS Live (Advanced)",
        "AoS 2": "AOS Live (Advanced)",
        "AOS 2": "AOS Live (Advanced)",
        "Anatomy of Speed Online": "AOS Online",
        "Anatomy of Speed Advanced / AoS-2": "AOS Live (Advanced)",
        "Anatomy of Speed Advanced / AOS Live (Advanced)": "AOS Live (Advanced)",

        # Common mojibake / smart punctuation cleanup
        "Ã¢â‚¬â„¢": "'",
        "Ã¢â‚¬Ëœ": "'",
        "Ã¢â‚¬Å“": '"',
        "Ã¢â‚¬Â": '"',
        "Ã¢â‚¬â€œ": "-",
        "Ã¢â‚¬â€": "-",
        "Ã¢â‚¬Â¦": "...",
        "ParisiÃ¢s": "Parisi's",
        "ParisiÃ¢â‚¬â„¢s": "Parisi's",
        "Parisiâ€™s": "Parisi's",
        "â€œ": '"',
        "â€": '"',
        "â€˜": "'",
        "â€™": "'",
        "â€“": "-",
        "â€”": "-",
    }

    # Unicode escapes keep these repairs stable regardless of source-file or
    # terminal encoding.
    replacements.update(
        {
            "\u00c3\u00a2\u00e2\u201a\u00ac\u00e2\u201e\u00a2": "'",
            "\u00c3\u00a2\u00e2\u201a\u00ac\u00cb\u0153": "'",
            "\u00c3\u00a2\u00e2\u201a\u00ac\u00c5\u201c": '"',
            "\u00c3\u00a2\u00e2\u201a\u00ac\u00c2\u009d": '"',
            "\u00c3\u00a2\u00e2\u201a\u00ac\u00e2\u20ac\u0153": "-",
            "\u00c3\u00a2\u00e2\u201a\u00ac\u00e2\u20ac\u009d": "-",
            "\u00c3\u00a2\u00e2\u201a\u00ac\u00c2\u00a6": "...",
            "Parisi\u00c3\u00a2s": "Parisi's",
            "Parisi\u00c3\u00a2\u00e2\u201a\u00ac\u00e2\u201e\u00a2s": "Parisi's",
            "Parisi\u00e2\u20ac\u2122s": "Parisi's",
            "\u00e2\u20ac\u0153": '"',
            "\u00e2\u20ac\u009d": '"',
            "\u00e2\u20ac\u02dc": "'",
            "\u00e2\u20ac\u2122": "'",
            "\u00e2\u20ac\u201c": "-",
            "\u00e2\u20ac\u201d": "-",
            "\u2018": "'",
            "\u2019": "'",
            "\u201c": '"',
            "\u201d": '"',
            "\u2013": "-",
            "\u2014": "-",
        }
    )

    for old, new in replacements.items():
        text = text.replace(old, new)

    return text


def detect_escalation(message: str) -> Optional[str]:
    lower_msg = message.lower()

    for keyword in PROTECTED_KEYWORDS:
        if keyword in lower_msg:
            return "protected_content"

    for keyword in ESCALATION_KEYWORDS:
        if keyword in lower_msg:
            return "human_escalation"

    return None


def build_escalation_response(message: str, reason: str) -> str:
    lower_msg = message.lower()

    if reason == "protected_content":
        return (
            "I can’t provide protected course materials, exam answers, drills, exercise instructions, "
            "or coaching prescriptions here.\n\n"
            "This assistant is designed to help with AOS Online and AOS Live (Advanced) course and certification questions. "
            "For official course materials or hands-on coaching education, the best next step is to enroll in the appropriate course "
            "or contact the Parisi team directly."
        )

    if "host" in lower_msg or "my gym" in lower_msg or "our gym" in lower_msg or "facility" in lower_msg:
        return (
            "Hosting a live certification is handled directly by the Parisi team because it depends on facility details, "
            "location, scheduling, and current certification logistics.\n\n"
            "The best next step is to contact the Parisi team and share your gym name, location, facility details, "
            "and preferred timing so they can review the request."
        )

    if "refund" in lower_msg or "cancel" in lower_msg or "cancellation" in lower_msg:
        return (
            "Refund or cancellation questions should be confirmed directly with the Parisi team because they may depend "
            "on the course option and your specific situation.\n\n"
            "The best next step is to contact the Parisi team with your registration details so they can help with your request."
        )

    if (
        "discount" in lower_msg
        or "group pricing" in lower_msg
        or "special pricing" in lower_msg
        or "coupon" in lower_msg
        or "promo" in lower_msg
    ):
        return (
            "Group discount or special pricing options may depend on the number of coaches you want to enroll "
            "and the current registration options.\n\n"
            "The best next step is to contact the Parisi team directly with the number of coaches you would like to register."
        )

    if "ceu" in lower_msg or "ceus" in lower_msg:
        return (
            "CEU details can vary by organization and course option, so the Parisi team should confirm the current CEU information directly.\n\n"
            "The best next step is to contact the Parisi team and ask for the latest CEU totals for AOS Online "
            "or AOS Live (Advanced) before enrolling."
        )

    if "recertification" in lower_msg or "recertify" in lower_msg or "renew" in lower_msg:
        return (
            "Recertification details should be confirmed directly with the Parisi team because requirements may change over time.\n\n"
            "The best next step is to contact the Parisi team and ask for the current recertification process for AOS Live (Advanced)."
        )

    return (
        "This question should be confirmed directly with the Parisi team because it may depend on your specific situation.\n\n"
        "The best next step is to contact the Parisi team so they can confirm the current details and help you choose the right option."
    )


def classify_openai_error(exc: Exception) -> str:
    if isinstance(exc, APITimeoutError):
        return "timeout"

    if isinstance(exc, RateLimitError):
        return "rate_limit"

    if isinstance(exc, APIConnectionError):
        return "api_unavailable"

    if isinstance(exc, APIStatusError):
        status_code = getattr(exc, "status_code", None)
        if status_code in [500, 502, 503, 504]:
            return "api_unavailable"
        if status_code == 429:
            return "rate_limit"
        return f"api_status_{status_code}"

    if isinstance(exc, APIError):
        return "api_error"

    return exc.__class__.__name__


def extract_usage(response: Any) -> Dict[str, Any]:
    usage = getattr(response, "usage", None)

    if usage is None:
        return {
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
        }

    input_tokens = getattr(usage, "input_tokens", None)
    output_tokens = getattr(usage, "output_tokens", None)
    total_tokens = getattr(usage, "total_tokens", None)

    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
    }


def call_openai_model(
    model_id: str, user_message: str, timeout_seconds: float
) -> Dict[str, Any]:
    start = time.perf_counter()

    response = client.with_options(timeout=timeout_seconds).responses.create(
        model=model_id,
        instructions=SYSTEM_INSTRUCTIONS,
        input=build_user_prompt(user_message),
    )

    latency_ms = int((time.perf_counter() - start) * 1000)

    return {
        "answer": response.output_text,
        "usage": extract_usage(response),
        "latency_ms": latency_ms,
    }


def ensure_log_dir() -> None:
    log_path = Path(CHAT_LOG_FILE)
    log_path.parent.mkdir(parents=True, exist_ok=True)


def write_chat_log(record: Dict[str, Any]) -> None:
    ensure_log_dir()

    with open(CHAT_LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def persist_chat_log(
    result: ChatResponse, user_question: str, final_status: str, route: str
) -> None:
    record = result.model_dump()
    record["timestamp"] = datetime.now(timezone.utc).isoformat()
    record["user_question"] = user_question
    record["user_message"] = user_question
    record["final_status"] = final_status
    record["route"] = route
    write_chat_log(record)
    write_sqlite_log(record)


def require_admin_token(
    x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token"),
) -> None:
    if ADMIN_TOKEN and x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid or missing admin token")


def require_chat_token(
    x_chat_token: Optional[str] = Header(default=None, alias="X-Chat-Token"),
) -> None:
    if CHAT_API_TOKEN and x_chat_token != CHAT_API_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid or missing chat token")


def add_wordpress_fields(result: ChatResponse) -> ChatResponse:
    result.answer = normalize_terms(result.answer)
    result.model_used = result.used_model
    result.fallback_used = result.fallback_triggered
    result.latency_seconds = round(result.total_latency_ms / 1000, 3)
    return result


@app.get("/")
def root() -> Dict[str, str]:
    settings = load_settings()
    return {
        "status": "ok",
        "message": "Parisi Copilot 1 API is running with automatic model fallback.",
        "primary_model": settings["primary_model"],
        "fallback_model": settings["fallback_model"],
    }


@app.get("/health")
def health() -> Dict[str, Any]:
    settings = load_settings()
    return {
        "status": "ok",
        "service": "parisi-copilot-api",
        "primary_model": settings["primary_model"],
        "fallback_model": settings["fallback_model"],
        "fallback_model_callable_id": settings["fallback_model_callable_id"],
        "fallback_enabled": settings["fallback_enabled"],
    }


@app.get("/admin", response_class=HTMLResponse, include_in_schema=False)
@app.get("/admin.html", response_class=HTMLResponse, include_in_schema=False)
def admin_page() -> Response:
    admin_file = Path(__file__).resolve().parent / "admin.html"
    if not admin_file.is_file():
        return HTMLResponse(
            status_code=404,
            content=(
                "<h1>Admin dashboard not found</h1>"
                "<p>The server could not find <code>admin.html</code> in the "
                "project directory. Restore that file and reload this page.</p>"
            ),
        )
    return FileResponse(admin_file, media_type="text/html")


@app.get("/admin/settings", dependencies=[Depends(require_admin_token)])
def admin_get_settings() -> Dict[str, Any]:
    return load_settings()


@app.post("/admin/settings", dependencies=[Depends(require_admin_token)])
def admin_save_settings(settings: AdminSettings) -> Dict[str, Any]:
    primary_model = settings.primary_model.strip()
    fallback_model = settings.fallback_model.strip()
    if not primary_model or not fallback_model:
        raise HTTPException(status_code=422, detail="Model IDs cannot be empty")
    if not 1 <= settings.timeout_seconds <= 300:
        raise HTTPException(
            status_code=422, detail="Timeout must be between 1 and 300 seconds"
        )
    return save_settings(
        {
            **settings.model_dump(),
            "primary_model": primary_model,
            "fallback_model": fallback_model,
        }
    )


@app.get("/admin/telemetry", dependencies=[Depends(require_admin_token)])
def admin_telemetry() -> Dict[str, Any]:
    return get_telemetry()


@app.get("/admin/errors", dependencies=[Depends(require_admin_token)])
def admin_errors(limit: int = Query(default=50, ge=1, le=500)) -> Dict[str, Any]:
    return {"errors": get_error_logs(limit)}


def process_chat_message(message: str, route: str) -> ChatResponse:
    total_start = time.perf_counter()
    user_message = message.strip()
    settings = load_settings()
    primary_model = settings["primary_model"]
    fallback_model = settings["fallback_model"]
    fallback_model_callable_id = settings["fallback_model_callable_id"]
    timeout_seconds = settings["timeout_seconds"]

    if not user_message:
        total_latency_ms = int((time.perf_counter() - total_start) * 1000)

        result = ChatResponse(
            answer="Please enter a question about AOS Online or AOS Live (Advanced).",
            primary_model=primary_model,
            fallback_model=fallback_model,
            used_model=None,
            primary_success=False,
            fallback_triggered=False,
            fallback_success=False,
            error_type=None,
            error_message=None,
            primary_latency_ms=None,
            fallback_latency_ms=None,
            total_latency_ms=total_latency_ms,
            token_usage={
                "primary": None,
                "fallback": None,
                "final": None,
            },
            needs_human=False,
            reason=None,
        )

        add_wordpress_fields(result)
        persist_chat_log(result, user_message, "validation_error", route)
        return result

    escalation_reason = detect_escalation(user_message)

    if escalation_reason:
        total_latency_ms = int((time.perf_counter() - total_start) * 1000)
        answer = normalize_terms(build_escalation_response(user_message, escalation_reason))

        result = ChatResponse(
            answer=answer,
            primary_model=primary_model,
            fallback_model=fallback_model,
            used_model=None,
            primary_success=False,
            fallback_triggered=False,
            fallback_success=False,
            error_type=None,
            error_message=None,
            primary_latency_ms=None,
            fallback_latency_ms=None,
            total_latency_ms=total_latency_ms,
            token_usage={
                "primary": None,
                "fallback": None,
                "final": None,
            },
            needs_human=True,
            reason=escalation_reason,
        )

        add_wordpress_fields(result)
        persist_chat_log(result, user_message, "escalated", route)

        return result

    primary_usage = None
    fallback_usage = None
    primary_latency_ms = None
    fallback_latency_ms = None
    primary_success = False
    fallback_triggered = False
    fallback_success = False
    error_type = None
    error_message = None
    used_model = None

    primary_attempt_start = time.perf_counter()
    try:
        primary_result = call_openai_model(
            primary_model, user_message, timeout_seconds
        )

        primary_success = True
        used_model = primary_model
        primary_latency_ms = primary_result["latency_ms"]
        primary_usage = primary_result["usage"]
        answer = normalize_terms(primary_result["answer"])

    except Exception as primary_exc:
        primary_latency_ms = int(
            (time.perf_counter() - primary_attempt_start) * 1000
        )
        primary_success = False
        error_type = classify_openai_error(primary_exc)
        error_message = str(primary_exc)

        if settings["fallback_enabled"]:
            fallback_triggered = True
            fallback_attempt_start = time.perf_counter()
            try:
                fallback_result = call_openai_model(
                    fallback_model_callable_id, user_message, timeout_seconds
                )

                fallback_success = True
                used_model = fallback_model
                fallback_latency_ms = fallback_result["latency_ms"]
                fallback_usage = fallback_result["usage"]
                answer = normalize_terms(fallback_result["answer"])

            except Exception as fallback_exc:
                fallback_latency_ms = int(
                    (time.perf_counter() - fallback_attempt_start) * 1000
                )
                fallback_success = False
                used_model = None

                fallback_error_type = classify_openai_error(fallback_exc)
                fallback_error_message = str(fallback_exc)

                error_type = f"primary_{error_type}; fallback_{fallback_error_type}"
                error_message = (
                    f"Primary error: {error_message} | "
                    f"Fallback error: {fallback_error_message}"
                )

                answer = (
                    "Sorry, something went wrong while generating the response. "
                    "Please try again later or contact the Parisi team directly."
                )
        else:
            answer = (
                "Sorry, something went wrong while generating the response. "
                "Please try again later or contact the Parisi team directly."
            )

    total_latency_ms = int((time.perf_counter() - total_start) * 1000)

    final_usage = fallback_usage if fallback_success else primary_usage

    result = ChatResponse(
        answer=answer,
        primary_model=primary_model,
        fallback_model=fallback_model,
        used_model=used_model,
        primary_success=primary_success,
        fallback_triggered=fallback_triggered,
        fallback_success=fallback_success,
        error_type=error_type,
        error_message=error_message,
        primary_latency_ms=primary_latency_ms,
        fallback_latency_ms=fallback_latency_ms,
        total_latency_ms=total_latency_ms,
        token_usage={
            "primary": primary_usage,
            "fallback": fallback_usage,
            "final": final_usage,
        },
        needs_human=False if used_model else True,
        reason=None if used_model else "api_error",
    )

    final_status = (
        "success"
        if primary_success
        else "fallback_success"
        if fallback_success
        else "failed"
    )
    add_wordpress_fields(result)
    persist_chat_log(result, user_message, final_status, route)

    return result


@app.post(
    "/chat",
    response_model=ChatResponse,
    dependencies=[Depends(require_chat_token)],
)
def chat(req: ChatRequest) -> ChatResponse:
    return process_chat_message(req.message, "chat")


@app.post(
    "/wp-chat",
    response_model=WordPressChatResponse,
    dependencies=[Depends(require_chat_token)],
)
def wordpress_chat(req: ChatRequest) -> WordPressChatResponse:
    result = process_chat_message(req.message, "wp-chat")
    return WordPressChatResponse(
        answer=normalize_terms(result.answer),
        model_used=result.model_used,
        fallback_model=result.fallback_model,
        fallback_used=result.fallback_used,
        latency_seconds=result.latency_seconds,
    )


@app.post(
    "/wp-chat-compatible",
    response_model=CompatibleChatResponse,
    dependencies=[Depends(require_chat_token)],
)
def wordpress_compatible_chat(req: CompatibleChatRequest) -> CompatibleChatResponse:
    result = process_chat_message(req.get_message(), "wp-chat-compatible")
    answer = normalize_terms(result.answer)
    return CompatibleChatResponse(
        answer=answer,
        message=answer,
        text=answer,
        response=answer,
        model_used=result.model_used,
        fallback_used=result.fallback_used,
        latency_seconds=result.latency_seconds,
    )
