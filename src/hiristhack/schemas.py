import uuid
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class UserCreate(BaseModel):
    name: str
    email: str
    role: str = Field(default="candidate", pattern="^(candidate|recruiter)$")
    target_role: str = "Software Engineer"
    experience_years: int = Field(default=0, ge=0, le=50)

class UserOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: str
    target_role: str
    experience_years: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class JobOut(BaseModel):
    id: uuid.UUID
    hirist_job_id: str | None = None
    title: str
    company: str
    location: str
    experience_range: str
    salary_range: str | None = None
    skills: list[str]
    description: str

    model_config = ConfigDict(from_attributes=True)


class ProjectFile(BaseModel):
    filename: str = Field(description="Filename with proper extension, e.g. main.py, app.js, Solution.java")
    code: str = Field(description="Complete, runnable starter code containing 1 realistic bug and 1 subtle edge case")


class GeneratedProject(BaseModel):
    language: str = Field(description="Primary language: python, javascript, typescript, java, cpp, go, rust, etc.")
    role_summary: str
    task_instructions: str = Field(description="Clear instructions describing the bug/task the candidate needs to fix")
    entrypoint: str = Field(description="Main file to execute, e.g. test_main.py, index.js, Main.java")
    files: list[ProjectFile]


class StartExamRequest(BaseModel):
    user_id: uuid.UUID
    job_id: uuid.UUID


class ExamSessionOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    job_id: uuid.UUID
    language: str
    task_instructions: str
    entrypoint: str
    starter_files: dict[str, str]
    current_files: dict[str, str]
    last_terminal_output: str
    status: str

    model_config = ConfigDict(from_attributes=True)


class RunCodeRequest(BaseModel):
    exam_id: uuid.UUID
    files: dict[str, str]
    entrypoint: str | None = None


class RunCodeResponse(BaseModel):
    stdout: str
    stderr: str
    exit_code: int


class InterviewerTurnOutput(BaseModel):
    should_end: bool = Field(description="True when enough evidence has been gathered to score the candidate")
    reason_to_end: str = Field(default="")
    topic: str = Field(description="Short topic label like 'Bug Fix', 'Edge Cases', 'Trade-offs', 'Wrap-up'")
    spoken_response: str = Field(description="Natural, human-sounding 1-2 sentence response under 40 words")


class InterviewTurnRequest(BaseModel):
    exam_id: uuid.UUID
    files: dict[str, str]
    candidate_answer: str | None = None


class InterviewTurnResponse(BaseModel):
    turn_id: uuid.UUID
    turn_number: int
    topic: str
    spoken_response: str
    should_end: bool
    reason_to_end: str = ""


class RubricItem(BaseModel):
    criterion: str
    score: int = Field(ge=0, le=10)
    code_evidence: str = Field(description="Exact line or diff snippet from the candidate's code")
    transcript_quote: str = Field(description="Direct quote from the candidate's spoken interview answer")


class GeneratedScorecard(BaseModel):
    overall_score: float = Field(ge=0, le=100)
    code_score: int = Field(ge=0, le=100)
    reasoning_score: int = Field(ge=0, le=100)
    recommendation: str = Field(description="Strong Hire, Hire, Consider, or No Hire")
    rubric_breakdown: list[RubricItem]
    strengths: list[str]
    gaps: list[str]
    next_round_questions: list[str]


class ScorecardOut(BaseModel):
    id: uuid.UUID
    exam_id: uuid.UUID
    overall_score: float
    code_score: int
    reasoning_score: int
    recommendation: str
    rubric_breakdown: list[dict]
    strengths: list[str]
    gaps: list[str]
    next_round_questions: list[str]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)