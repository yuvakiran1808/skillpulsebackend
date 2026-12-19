import uuid
from datetime import datetime
from sqlalchemy import String, Text, Integer, Float, DateTime, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from hiristhack.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    target_role: Mapped[str] = mapped_column(String(150))
    experience_years: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    role: Mapped[str] = mapped_column(String(20), default="candidate")  # "candidate" | "recruiter"
    exams: Mapped[list["ExamSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    hirist_job_id: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(250))
    company: Mapped[str] = mapped_column(String(250), default="Unknown")
    location: Mapped[str] = mapped_column(String(250), default="Remote / India")
    experience_range: Mapped[str] = mapped_column(String(100), default="0-5 yrs")
    salary_range: Mapped[str | None] = mapped_column(String(150), nullable=True)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    exams: Mapped[list["ExamSession"]] = relationship(back_populates="job", cascade="all, delete-orphan")


class ExamSession(Base):
    __tablename__ = "exam_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id"))
    language: Mapped[str] = mapped_column(String(50), default="python")
    task_instructions: Mapped[str] = mapped_column(Text, default="")
    entrypoint: Mapped[str] = mapped_column(String(150), default="main.py")
    starter_files: Mapped[dict] = mapped_column(JSON, default=dict)
    current_files: Mapped[dict] = mapped_column(JSON, default=dict)
    last_terminal_output: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="in_progress")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship(back_populates="exams")
    job: Mapped["Job"] = relationship(back_populates="exams")
    turns: Mapped[list["InterviewTurn"]] = relationship(
        back_populates="exam", cascade="all, delete-orphan", order_by="InterviewTurn.turn_number"
    )
    scorecard: Mapped["Scorecard | None"] = relationship(
        back_populates="exam", uselist=False, cascade="all, delete-orphan"
    )


class InterviewTurn(Base):
    __tablename__ = "interview_turns"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    exam_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exam_sessions.id"))
    turn_number: Mapped[int] = mapped_column(Integer)
    topic: Mapped[str] = mapped_column(String(120), default="Code Review")
    question_text: Mapped[str] = mapped_column(Text)
    candidate_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    code_diff_snapshot: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    exam: Mapped["ExamSession"] = relationship(back_populates="turns")


class Scorecard(Base):
    __tablename__ = "scorecards"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    exam_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exam_sessions.id"), unique=True)
    overall_score: Mapped[float] = mapped_column(Float)
    code_score: Mapped[int] = mapped_column(Integer)
    reasoning_score: Mapped[int] = mapped_column(Integer)
    recommendation: Mapped[str] = mapped_column(String(50), default="Consider")
    rubric_breakdown: Mapped[list] = mapped_column(JSON, default=list)
    strengths: Mapped[list] = mapped_column(JSON, default=list)
    gaps: Mapped[list] = mapped_column(JSON, default=list)
    next_round_questions: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    exam: Mapped["ExamSession"] = relationship(back_populates="scorecard")