import json
import re
import urllib.error
import urllib.request
from pydantic import ValidationError
from app.core.config import settings
from app.schemas.projects import AnalysisResult, ScenePlan

OLLAMA_MODEL = "qwen2.5:1.5b"

SYSTEM_PROMPT = """You are a faithful screenplay breakdown assistant. Convert only the supplied script into an editable scene plan.
Return one JSON object with exactly these keys: title, summary, characters, scenes.
characters is an array of objects with name and visual_description. Give recurring characters distinctive, stable descriptions based only on the script; say unspecified for unstated physical traits.
Scenes must be chronological, split only at meaningful event, location, or time changes. Do not add events absent from the script; preserve every event once and in its original order.
Each scene must have number, description, visual_prompt, camera_movement, lighting, duration_seconds (1-30), narration, and characters (names from the character list). narration must reproduce the exact original script text for that scene. Concatenating scene narrations in order must reproduce the whole script; whitespace may differ.
visual_prompt must detail the action, setting, composition, and atmosphere. For every listed character, repeat their stable visual_description in the prompt. Do not invent characters or unsupported visual facts. camera_movement must describe a specific plausible shot or movement; lighting must describe the source and quality. Preserve the script language. Use at most 30 scenes.
"""

def _normalized_text(value: str) -> str:
    return " ".join(value.split())

def _validate_script_coverage(result: AnalysisResult, script: str) -> None:
    narrated = " ".join(scene.narration for scene in result.scenes)
    if _normalized_text(narrated) != _normalized_text(script):
        raise ValueError("Scene narration does not preserve the complete script in order.")
    characters = {character.name.casefold(): character for character in result.characters}
    if len(characters) != len(result.characters):
        raise ValueError("Character names must be unique.")
    for scene in result.scenes:
        names = [name.casefold() for name in scene.characters]
        if len(names) != len(set(names)) or any(name not in characters for name in names):
            raise ValueError("A scene references a missing or duplicate character description.")
        if scene.characters:
            continuity = " Character continuity: " + " ".join(
                f"{characters[name.casefold()].name}: {characters[name.casefold()].visual_description}"
                for name in scene.characters
            )
            if len(scene.visual_prompt) + len(continuity) > 5000:
                raise ValueError("Character continuity makes a scene prompt too long.")
            scene.visual_prompt += continuity

def _offline_outline(script: str, language: str, title: str) -> AnalysisResult:
    parts = [part.strip() for part in re.split(r"(?<=[.!?。！？])\s+|\n+", script) if part.strip()]
    if not parts:
        parts = [script.strip()]
    groups = [parts[index:index + 3] for index in range(0, len(parts), 3)]
    if len(groups) > 30:
        groups = groups[:29] + [part for group in groups[29:] for part in group]
    scenes = []
    for number, group in enumerate(groups, 1):
        narration = " ".join(group)
        scene_title = narration[:180]
        scenes.append(ScenePlan(number=number, description=scene_title, visual_prompt=f"Unspecified setting and composition for this script event: {scene_title}", camera_movement="Static medium shot, subject centered", lighting="Unspecified ambient light, neutral contrast", duration_seconds=max(3, min(10, len(narration.split()) // 3)), narration=narration))
    summary = " ".join(parts)[:900]
    return AnalysisResult(title=title or (summary[:65] or "Untitled video"), summary=summary, scenes=scenes)

def analyze_script(script: str, language: str, title: str = "") -> tuple[AnalysisResult, str, str | None]:
    if settings.ai_provider == "ollama":
        prompt = {
            "model": OLLAMA_MODEL,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.1},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps({"language": language, "title": title, "script": script}, ensure_ascii=False)},
            ],
        }
        try:
            request = urllib.request.Request(settings.ollama_base_url + "/api/chat", data=json.dumps(prompt, ensure_ascii=False).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(request, timeout=90) as response:
                payload = json.loads(response.read().decode())
            content = payload.get("message", {}).get("content", "")
            result = AnalysisResult.model_validate_json(content)
            _validate_script_coverage(result, script)
            result.scenes = [scene.model_copy(update={"number": index}) for index, scene in enumerate(result.scenes, 1)]
            return result, "ollama", None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValidationError, ValueError, TypeError, AttributeError) as exc:
            warning = f"Ollama analysis failed validation or was unavailable ({type(exc).__name__}); this is a local sentence outline, not AI-generated analysis."
            return _offline_outline(script, language, title), "local_outline", warning
    reason = "Ollama analysis is disabled. Enable AI_PROVIDER=ollama to use qwen2.5:1.5b. This outline was split locally and was not generated by AI."
    return _offline_outline(script, language, title), "local_outline", reason
