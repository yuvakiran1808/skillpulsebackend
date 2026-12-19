import difflib
import httpx
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from hiristhack.config import settings
from hiristhack.schemas import GeneratedProject, InterviewerTurnOutput, GeneratedScorecard

MAX_INTERVIEW_TURNS = 4


def get_llm():
    return ChatOpenAI(
        model=settings.divyam_model,
        api_key=settings.divyam_api_key,
        base_url=settings.divyam_base_url,
        temperature=0.3,
    )


def compute_unified_diff(starter_files: dict[str, str], current_files: dict[str, str]) -> str:
    diffs = []
    all_files = sorted(set(starter_files.keys()) | set(current_files.keys()))
    for fname in all_files:
        before = starter_files.get(fname, "").splitlines(keepends=True)
        after = current_files.get(fname, "").splitlines(keepends=True)
        diff = list(difflib.unified_diff(before, after, fromfile=f"a/{fname}", tofile=f"b/{fname}"))
        if diff:
            diffs.append("".join(diff))
    return "\n".join(diffs) if diffs else "(No code changes made yet)"


async def generate_challenge_project(job_title: str, skills: list[str], description: str) -> GeneratedProject:
    llm = get_llm().with_structured_output(GeneratedProject)
    prompt = ChatPromptTemplate.from_messages([
        ("system",
         "You are a senior staff engineer designing a realistic 10-minute live coding test. "
         "Generate a 2-file project in the exact language implied by the job title/skills "
         "(e.g., Python, JavaScript, TypeScript, Java, C++, Go). "
         "Include 1 real bug and 1 subtle edge case. "
         "The entrypoint MUST run standalone with ONLY the standard library (assert/unittest/console) "
         "so no external packages need installing."),
        ("human",
         "Job Title: {job_title}\nSkills: {skills}\nDescription: {description}")
    ])
    chain = prompt | llm
    return await chain.ainvoke({
        "job_title": job_title,
        "skills": ", ".join(skills),
        "description": description[:1500],
    })


async def generate_interview_turn(
    candidate_name: str,
    job_title: str,
    task_instructions: str,
    code_diff: str,
    terminal_output: str,
    history: list[dict],
    turn_number: int,
) -> InterviewerTurnOutput:
    llm = get_llm().with_structured_output(InterviewerTurnOutput)

    force_end = turn_number >= MAX_INTERVIEW_TURNS
    history_text = "\n".join(
        f"Turn {h['turn_number']} [{h['topic']}]\nAI: {h['question_text']}\nCandidate: {h.get('candidate_answer') or '(pending)'}"
        for h in history
    ) or "(Start of interview)"

    prompt = ChatPromptTemplate.from_messages([
        ("system",
         "You are a warm, sharp senior engineer conducting a live technical voice interview with {candidate_name} "
         "for the {job_title} role. Sound like a real human: acknowledge what they just said briefly, "
         "then ask ONE focused question tied directly to their actual code diff or terminal output. "
         "Keep spoken_response concise (1-2 sentences, under 40 words) so text-to-speech feels snappy. "
         "If force_end is true OR you have gathered enough signal on bug fix, edge cases, and trade-offs, "
         "set should_end=true and give a friendly closing thank-you."),
        ("human",
         "Task:\n{task}\n\n"
         "Candidate Code Diff:\n{diff}\n\n"
         "Latest Terminal Output:\n{terminal}\n\n"
         "Conversation So Far:\n{history}\n\n"
         "Current Turn Number: {turn_number} (max {max_turns}, force_end={force_end})")
    ])
    chain = prompt | llm
    result = await chain.ainvoke({
        "candidate_name": candidate_name,
        "job_title": job_title,
        "task": task_instructions,
        "diff": code_diff[:2500],
        "terminal": terminal_output[:1000],
        "history": history_text,
        "turn_number": turn_number,
        "max_turns": MAX_INTERVIEW_TURNS,
        "force_end": force_end,
    })
    if force_end:
        result.should_end = True
    return result


async def generate_scorecard(
    candidate_name: str,
    job_title: str,
    code_diff: str,
    terminal_output: str,
    turns: list[dict],
) -> GeneratedScorecard:
    llm = get_llm().with_structured_output(GeneratedScorecard)
    transcript_text = "\n".join(
        f"Q{t['turn_number']} ({t['topic']}): {t['question_text']}\nA{t['turn_number']}: {t.get('candidate_answer') or '(no answer)'}"
        for t in turns
    )
    prompt = ChatPromptTemplate.from_messages([
        ("system",
         "You are an objective engineering hiring bar-raiser. Generate an evidence-backed scorecard. "
         "Every rubric item MUST quote exact code evidence from the diff and an exact quote from the candidate's transcript. "
         "Be fair, concrete, and concise."),
        ("human",
         "Candidate: {candidate_name}\nRole: {job_title}\n\n"
         "Code Diff:\n{diff}\n\n"
         "Terminal Output:\n{terminal}\n\n"
         "Interview Transcript:\n{transcript}")
    ])
    chain = prompt | llm
    return await chain.ainvoke({
        "candidate_name": candidate_name,
        "job_title": job_title,
        "diff": code_diff[:3000],
        "terminal": terminal_output[:1500],
        "transcript": transcript_text,
    })


async def text_to_speech_elevenlabs(text: str) -> bytes:
    """Convert AI interviewer text to MP3 audio via ElevenLabs."""
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{settings.elevenlabs_voice_id}"
    headers = {
        "xi-api-key": settings.elevenlabs_api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "text": text,
        "model_id": "eleven_turbo_v2_5",
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        return resp.content