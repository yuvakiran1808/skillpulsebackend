import json
import httpx
from hiristhack.config import settings


async def call_hirist_tool(tool_name: str, arguments: dict) -> dict:
    """Call any tool on the hirist MCP HTTP endpoint via JSON-RPC 2.0."""
    headers = {
        "Authorization": f"Bearer {settings.hirist_mcp_key}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": tool_name,
            "arguments": arguments,
        },
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(settings.hirist_mcp_url, json=payload, headers=headers)
        resp.raise_for_status()

        content_type = resp.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            for line in resp.text.splitlines():
                if line.startswith("data: "):
                    data = json.loads(line[6:])
                    if "result" in data:
                        return data["result"]
        return resp.json().get("result", {})


async def search_hirist_jobs(role: str, experience_years: int, limit: int = 8) -> list[dict]:
    """Fetch jobs from hirist MCP using search_jobs and normalize them."""
    try:
        result = await call_hirist_tool(
            "search_jobs",
            {
                "query": role,
                "limit": limit,
            },
        )
        content = result.get("content", [])
        raw_text = ""
        for item in content:
            if item.get("type") == "text":
                raw_text += item.get("text", "")

        parsed = json.loads(raw_text) if raw_text else {}
        jobs_raw = (
            parsed.get("results")
            or parsed.get("jobs")
            or (parsed if isinstance(parsed, list) else [])
        )

        normalized = []
        for j in jobs_raw:
            skills = j.get("skills") or []
            if isinstance(skills, str):
                skills = [s.strip() for s in skills.split(",") if s.strip()]

            min_exp = j.get("min_experience_yrs", 0)
            max_exp = j.get("max_experience_yrs", experience_years + 2)
            min_sal = j.get("min_salary_lpa")
            max_sal = j.get("max_salary_lpa")
            salary_range = (
                f"₹{min_sal}-{max_sal} LPA"
                if min_sal is not None and max_sal is not None
                else None
            )

            normalized.append({
                "hirist_job_id": str(j.get("id") or ""),
                "title": j.get("title") or role,
                "company": j.get("company") or "Hiring Company",
                "location": str(j.get("cities") or j.get("work_mode") or "India"),
                "experience_range": f"{min_exp}-{max_exp} yrs",
                "salary_range": salary_range,
                "skills": skills[:8],
                "description": (
                    j.get("description")
                    or f"{j.get('title')} at {j.get('company')} ({j.get('work_mode', 'Office')}) — Skills: {', '.join(skills)}"
                ),
            })
        return normalized
    except Exception as e:
        print(f"[hirist_mcp] Falling back due to error: {e}")
        return []