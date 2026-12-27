from pathlib import Path
import re
import subprocess


def test_vox_scenario_only_requires_supported_module():
    script = (Path(__file__).resolve().parents[1] / "voximplant" / "dispatcher.js").read_text(encoding="utf-8")
    # Net and Crypto are built-in namespaces in VoxEngine.
    assert re.findall(r"require\(Modules\.(\w+)\)", script) == ["OpenAI", "ApplicationStorage"]


def test_vox_session_startup_without_phone():
    subprocess.run(["node", "tests/test_vox_startup.cjs"], check=True,
                   cwd=Path(__file__).resolve().parents[1], timeout=15)


def test_vox_transcript_envelope():
    subprocess.run(["node", "tests/test_vox_transcripts.cjs"], check=True,
                   cwd=Path(__file__).resolve().parents[1], timeout=15)
