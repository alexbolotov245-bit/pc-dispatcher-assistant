from pathlib import Path
import re


def test_vox_scenario_only_requires_supported_module():
    script = (Path(__file__).resolve().parents[1] / "voximplant" / "dispatcher.js").read_text(encoding="utf-8")
    # Net and Crypto are built-in namespaces in VoxEngine.
    assert re.findall(r"require\(Modules\.(\w+)\)", script) == ["OpenAI"]
