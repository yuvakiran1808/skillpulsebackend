import base64
import hashlib
import hmac
import json
import time
import uuid

from fastapi import FastAPI, Depends, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from hiristhack.config import settings
from hiristhack.database import Base, engine, get_db
from hiristhack.models import User, Job, ExamSession, InterviewTurn, Scorecard
from hiristhack.schemas import (
    UserCreate, UserOut, JobOut,
    StartExamRequest, ExamSessionOut,
    RunCodeRequest, RunCodeResponse,
    InterviewTurnRequest, InterviewTurnResponse,
    ScorecardOut,
)
from hiristhack.services.hirist_mcp import search_hirist_jobs
from hiristhack.services.runner import run_project_files
from hiristhack.services.ai_engine import (
    compute_unified_diff,
    generate_challenge_project,
    generate_interview_turn,
    generate_scorecard,
    text_to_speech_elevenlabs,
)

Base.metadata.create_all(bind=engine)

app = FastAPI(title="SkillPulse — Hirist Techground Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

TOKEN_SECRET = "livework-hackathon-secret-change-in-prod"
TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days


# ---------- Token & Auth Helpers ----------
def create_access_token(user_id: str, email: str, role: str) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    payload_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(TOKEN_SECRET.encode(), payload_b64.encode(), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).decode().rstrip("=")
    return f"{payload_b64}.{sig_b64}"


def verify_access_token(token: str) -> dict:
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(TOKEN_SECRET.encode(), payload_b64.encode(), hashlib.sha256).digest()
        expected_sig_b64 = base64.urlsafe_b64encode(expected_sig).decode().rstrip("=")
        if not hmac.compare_digest(sig_b64, expected_sig_b64):
            raise ValueError("Invalid signature")

        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode())
        if payload.get("exp", 0) < int(time.time()):
            raise ValueError("Token expired")
        return payload
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")

    token = authorization.removeprefix("Bearer ").strip()
    payload = verify_access_token(token)
    user = db.query(User).filter(User.id == uuid.UUID(payload["sub"])).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def require_recruiter(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "recruiter":
        raise HTTPException(status_code=403, detail="Recruiter access required")
    return current_user


# ---------- Health Check ----------
@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db_status = "ok"
    db_error = None
    try:
        db.execute(text("SELECT 1"))
    except Exception as e:
        db_status = "error"
        db_error = str(e)

    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "database": {"status": db_status, "error": db_error},
        "services": {
            "hirist_mcp": "configured" if settings.hirist_mcp_key else "missing_key",
            "divyam_ai": "configured" if settings.divyam_api_key else "missing_key",
            "elevenlabs": "configured" if settings.elevenlabs_api_key else "missing_key",
        },
        "model": settings.divyam_model,
    }


# ---------- Auth / Users ----------
@app.post("/api/users")
def create_or_get_user(payload: UserCreate, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()
    if user:
        user.name = payload.name
        user.role = payload.role
        user.target_role = payload.target_role
        user.experience_years = payload.experience_years
    else:
        user = User(
            name=payload.name,
            email=payload.email,
            role=payload.role,
            target_role=payload.target_role,
            experience_years=payload.experience_years,
        )
        db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(str(user.id), user.email, user.role)
    return {
        "token": token,
        "user": UserOut.model_validate(user),
    }


@app.get("/api/auth/me", response_model=UserOut)
def read_me(current_user: User = Depends(get_current_user)):
    return current_user


# ---------- Jobs from hirist MCP (Cached in Postgres) ----------
@app.get("/api/jobs", response_model=list[JobOut])
async def get_jobs_for_role(role: str = "Python Backend", exp: int = 2, db: Session = Depends(get_db)):
    live_jobs = await search_hirist_jobs(role=role, experience_years=exp, limit=8)

    saved: list[Job] = []
    for j in live_jobs:
        hid = j["hirist_job_id"] or None
        existing = db.query(Job).filter(Job.hirist_job_id == hid).first() if hid else None
        if not existing:
            existing = Job(
                hirist_job_id=hid,
                title=j["title"],
                company=j["company"],
                location=j["location"],
                experience_range=j["experience_range"],
                salary_range=j["salary_range"],
                skills=j["skills"],
                description=j["description"],
            )
            db.add(existing)
            db.commit()
            db.refresh(existing)
        saved.append(existing)

    if saved:
        return saved

    return db.query(Job).limit(8).all()


# ---------- Exams ----------
@app.post("/api/exams/start", response_model=ExamSessionOut)
async def start_exam(payload: StartExamRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == payload.user_id).first()
    job = db.query(Job).filter(Job.id == payload.job_id).first()
    if not user or not job:
        raise HTTPException(status_code=404, detail="User or Job not found")

    generated = await generate_challenge_project(job.title, job.skills or [], job.description)
    files_dict = {f.filename: f.code for f in generated.files}

    exam = ExamSession(
        user_id=user.id,
        job_id=job.id,
        language=generated.language,
        task_instructions=generated.task_instructions,
        entrypoint=generated.entrypoint,
        starter_files=files_dict,
        current_files=files_dict,
        status="in_progress",
    )
    db.add(exam)
    db.commit()
    db.refresh(exam)
    return exam


@app.post("/api/exams/run", response_model=RunCodeResponse)
def run_code(payload: RunCodeRequest, db: Session = Depends(get_db)):
    exam = db.query(ExamSession).filter(ExamSession.id == payload.exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam session not found")

    exam.current_files = payload.files
    result = run_project_files(payload.files, payload.entrypoint or exam.entrypoint)
    exam.last_terminal_output = f"$ run\n{result['stdout']}\n{result['stderr']}".strip()
    db.commit()
    return result


# ---------- Candidate's Own Tests (List / Resume / Complete / Scorecard) ----------
@app.get("/api/my-exams")
def list_my_exams(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    exams = (
        db.query(ExamSession)
        .filter(ExamSession.user_id == current_user.id)
        .order_by(ExamSession.created_at.desc())
        .all()
    )
    results = []
    for e in exams:
        results.append({
            "exam_id": str(e.id),
            "job_id": str(e.job_id),
            "job_title": e.job.title,
            "company": e.job.company,
            "location": e.job.location,
            "language": e.language,
            "status": e.status,
            "turns_count": len(e.turns),
            "overall_score": e.scorecard.overall_score if e.scorecard else None,
            "recommendation": e.scorecard.recommendation if e.scorecard else "Pending",
            "created_at": e.created_at.isoformat(),
        })
    return results


@app.get("/api/exams/{exam_id}/resume")
def resume_exam(
    exam_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    exam = (
        db.query(ExamSession)
        .filter(ExamSession.id == exam_id, ExamSession.user_id == current_user.id)
        .first()
    )
    if not exam:
        raise HTTPException(status_code=404, detail="Exam session not found")

    return {
        "exam": ExamSessionOut.model_validate(exam),
        "job": JobOut.model_validate(exam.job),
    }


@app.post("/api/exams/{exam_id}/complete")
def mark_exam_complete(
    exam_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    exam = (
        db.query(ExamSession)
        .filter(ExamSession.id == exam_id, ExamSession.user_id == current_user.id)
        .first()
    )
    if not exam:
        raise HTTPException(status_code=404, detail="Exam session not found")

    exam.status = "completed"
    db.commit()
    db.refresh(exam)
    return {"exam_id": str(exam.id), "status": exam.status}


@app.get("/api/my-exams/{exam_id}/scorecard", response_model=ScorecardOut)
def get_my_scorecard(
    exam_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    exam = (
        db.query(ExamSession)
        .filter(ExamSession.id == exam_id, ExamSession.user_id == current_user.id)
        .first()
    )
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found")
    if not exam.scorecard:
        raise HTTPException(status_code=404, detail="Scorecard not generated yet")
    return exam.scorecard


# ---------- Adaptive Voice Interview ----------
@app.post("/api/interview/turn", response_model=InterviewTurnResponse)
async def interview_turn(payload: InterviewTurnRequest, db: Session = Depends(get_db)):
    exam = db.query(ExamSession).filter(ExamSession.id == payload.exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam session not found")

    exam.current_files = payload.files
    existing_turns = list(exam.turns)
    if payload.candidate_answer and existing_turns:
        existing_turns[-1].candidate_answer = payload.candidate_answer
        db.commit()

    code_diff = compute_unified_diff(exam.starter_files, exam.current_files)
    history = [
        {
            "turn_number": t.turn_number,
            "topic": t.topic,
            "question_text": t.question_text,
            "candidate_answer": t.candidate_answer,
        }
        for t in existing_turns
    ]
    next_turn_num = len(existing_turns) + 1

    ai_out = await generate_interview_turn(
        candidate_name=exam.user.name,
        job_title=exam.job.title,
        task_instructions=exam.task_instructions,
        code_diff=code_diff,
        terminal_output=exam.last_terminal_output,
        history=history,
        turn_number=next_turn_num,
    )

    new_turn = InterviewTurn(
        exam_id=exam.id,
        turn_number=next_turn_num,
        topic=ai_out.topic,
        question_text=ai_out.spoken_response,
        code_diff_snapshot=code_diff,
    )
    db.add(new_turn)
    if ai_out.should_end:
        exam.status = "completed"
    db.commit()
    db.refresh(new_turn)

    return InterviewTurnResponse(
        turn_id=new_turn.id,
        turn_number=new_turn.turn_number,
        topic=new_turn.topic,
        spoken_response=ai_out.spoken_response,
        should_end=ai_out.should_end,
        reason_to_end=ai_out.reason_to_end,
    )


@app.post("/api/tts")
async def tts(payload: dict):
    text_input = payload.get("text", "")
    if not text_input:
        raise HTTPException(status_code=400, detail="text is required")
    audio_bytes = await text_to_speech_elevenlabs(text_input)
    return Response(content=audio_bytes, media_type="audio/mpeg")


# ---------- Scorecards ----------
@app.post("/api/scorecards/generate/{exam_id}", response_model=ScorecardOut)
async def create_scorecard(exam_id: uuid.UUID, db: Session = Depends(get_db)):
    exam = db.query(ExamSession).filter(ExamSession.id == exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found")

    if exam.scorecard:
        return exam.scorecard

    code_diff = compute_unified_diff(exam.starter_files, exam.current_files)
    turns_data = [
        {
            "turn_number": t.turn_number,
            "topic": t.topic,
            "question_text": t.question_text,
            "candidate_answer": t.candidate_answer,
        }
        for t in exam.turns
    ]

    generated = await generate_scorecard(
        candidate_name=exam.user.name,
        job_title=exam.job.title,
        code_diff=code_diff,
        terminal_output=exam.last_terminal_output,
        turns=turns_data,
    )

    scorecard = Scorecard(
        exam_id=exam.id,
        overall_score=generated.overall_score,
        code_score=generated.code_score,
        reasoning_score=generated.reasoning_score,
        recommendation=generated.recommendation,
        rubric_breakdown=[r.model_dump() for r in generated.rubric_breakdown],
        strengths=generated.strengths,
        gaps=generated.gaps,
        next_round_questions=generated.next_round_questions,
    )
    exam.status = "completed"
    db.add(scorecard)
    db.commit()
    db.refresh(scorecard)
    return scorecard


# ---------- Recruiter Dashboard (Protected) ----------
@app.get("/api/recruiter/candidates")
def list_candidates(
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    exams = db.query(ExamSession).order_by(ExamSession.created_at.desc()).all()
    results = []
    for e in exams:
        results.append({
            "exam_id": str(e.id),
            "candidate_name": e.user.name,
            "candidate_email": e.user.email,
            "experience_years": e.user.experience_years,
            "job_title": e.job.title,
            "company": e.job.company,
            "language": e.language,
            "status": e.status,
            "overall_score": e.scorecard.overall_score if e.scorecard else None,
            "recommendation": e.scorecard.recommendation if e.scorecard else "Pending",
            "created_at": e.created_at.isoformat(),
        })
    return results


@app.get("/api/recruiter/scorecard/{exam_id}", response_model=ScorecardOut)
def get_scorecard(
    exam_id: uuid.UUID,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    scorecard = db.query(Scorecard).filter(Scorecard.exam_id == exam_id).first()
    if not scorecard:
        raise HTTPException(status_code=404, detail="Scorecard not generated yet")
    return scorecard