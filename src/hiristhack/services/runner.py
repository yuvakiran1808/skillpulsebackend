import subprocess
import tempfile
from pathlib import Path

LANGUAGE_COMMANDS: dict[str, list[str]] = {
    "py": ["python3", "{entry}"],
    "js": ["node", "{entry}"],
    "ts": ["npx", "ts-node", "{entry}"],
    "java": ["sh", "-c", "javac *.java && java {class_name}"],
    "cpp": ["sh", "-c", "g++ {entry} -o app && ./app"],
    "c": ["sh", "-c", "gcc {entry} -o app && ./app"],
    "go": ["go", "run", "{entry}"],
    "rs": ["sh", "-c", "rustc {entry} -o app && ./app"],
    "rb": ["ruby", "{entry}"],
    "php": ["php", "{entry}"],
    "sh": ["bash", "{entry}"],
}


def run_project_files(files: dict[str, str], entrypoint: str | None = None) -> dict:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        for filename, code in files.items():
            safe_name = Path(filename).name
            (tmp_path / safe_name).write_text(code, encoding="utf-8")

        entry = Path(entrypoint or next(iter(files.keys()))).name
        ext = Path(entry).suffix.lstrip(".").lower()
        class_name = Path(entry).stem

        cmd_template = LANGUAGE_COMMANDS.get(ext)
        if not cmd_template:
            return {
                "stdout": "",
                "stderr": f"Execution not configured for .{ext} yet (syntax highlighting still works).",
                "exit_code": 1,
            }

        cmd = [part.format(entry=entry, class_name=class_name) for part in cmd_template]

        try:
            proc = subprocess.run(cmd, cwd=tmpdir, capture_output=True, text=True, timeout=8)
            return {
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "exit_code": proc.returncode,
            }
        except subprocess.TimeoutExpired:
            return {"stdout": "", "stderr": "Execution timed out (8s limit).", "exit_code": 124}
        except FileNotFoundError as e:
            return {"stdout": "", "stderr": f"Runtime not installed locally: {e.filename}", "exit_code": 127}