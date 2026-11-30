import json
from types import SimpleNamespace

from app.schemas.projects import AnalysisResult
from app.services import analysis


SCRIPT = "Mira enters the observatory. She opens the brass telescope."


def valid_result(narration: str = SCRIPT) -> dict:
    first, second = narration.split(" She ", 1) if " She " in narration else (narration, "")
    scenes = [{
        "number": 8,
        "description": "Mira enters the observatory.",
        "visual_prompt": "A detailed wide composition of Mira entering a quiet observatory at night.",
        "camera_movement": "Slow dolly inward through the doorway",
        "lighting": "Cool moonlight mixed with a warm desk lamp",
        "duration_seconds": 5,
        "narration": first,
        "characters": ["Mira"],
    }]
    if second:
        scenes.append({
            "number": 9,
            "description": "Mira opens the telescope.",
            "visual_prompt": "A detailed close composition as Mira opens the brass telescope on its stand.",
            "camera_movement": "Gentle close-up pan across her hands",
            "lighting": "Warm desk lamp highlights with soft shadows",
            "duration_seconds": 5,
            "narration": " She " + second,
            "characters": ["Mira"],
        })
    return {
        "title": "The Observatory",
        "summary": "Mira enters an observatory and opens a telescope.",
        "characters": [{"name": "Mira", "visual_description": "A woman with a short dark braid and a navy coat."}],
        "scenes": scenes,
    }


def fake_ollama(monkeypatch, content: str, captured: list | None = None) -> None:
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps({"message": {"content": content}}).encode("utf-8")

    def open_request(request, timeout):
        if captured is not None:
            captured.append(json.loads(request.data.decode("utf-8")))
        return FakeResponse()

    monkeypatch.setattr(analysis, "settings", SimpleNamespace(
        ai_provider="ollama", ollama_model="qwen2.5:1.5b", ollama_base_url="http://localhost:11434"
    ))
    monkeypatch.setattr(analysis.urllib.request, "urlopen", open_request)


def test_ollama_analysis_uses_qwen_and_repeats_character_continuity(monkeypatch):
    captured = []
    fake_ollama(monkeypatch, json.dumps(valid_result()), captured)

    result, mode, warning = analysis.analyze_script(SCRIPT, "en", "Observatory")

    assert mode == "ollama"
    assert warning is None
    assert [scene.number for scene in result.scenes] == [1, 2]
    assert "short dark braid and a navy coat" in result.scenes[0].visual_prompt
    assert "short dark braid and a navy coat" in result.scenes[1].visual_prompt
    assert captured[0]["model"] == "qwen2.5:1.5b"
    assert "chronological" in captured[0]["messages"][0]["content"]


def test_invalid_ollama_json_uses_explicitly_labeled_local_fallback(monkeypatch):
    fake_ollama(monkeypatch, '{"title":"Missing fields"}')

    result, mode, warning = analysis.analyze_script(SCRIPT, "en", "Observatory")

    assert mode == "local_outline"
    assert warning and "not AI-generated analysis" in warning
    assert "Mira enters the observatory." in " ".join(scene.narration for scene in result.scenes)


def test_ollama_narration_must_cover_script_in_original_order(monkeypatch):
    altered = valid_result()
    altered["scenes"][1]["narration"] = " She opens the brass telescope. Mira enters the observatory."
    fake_ollama(monkeypatch, json.dumps(altered))

    _result, mode, warning = analysis.analyze_script(SCRIPT, "en", "Observatory")

    assert mode == "local_outline"
    assert warning and "not AI-generated analysis" in warning


def test_scene_response_schema_rejects_missing_camera_and_lighting():
    payload = valid_result()
    del payload["scenes"][0]["lighting"]
    try:
        AnalysisResult.model_validate(payload)
    except Exception as error:
        assert "lighting" in str(error)
    else:
        raise AssertionError("Expected incomplete scene analysis to fail validation")
