import json
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4
from app.core.config import Settings, settings

class VideoEngineError(RuntimeError):
    pass

class ComfyUIProvider:
    """Submit API-format workflows with explicit prompt/frame placeholders."""
    def __init__(self, config: Settings = settings):
        self.config = config

    def load_workflow(self) -> dict[str, Any]:
        if not self.config.comfyui_workflow_path:
            raise VideoEngineError("Set COMFYUI_WORKFLOW_PATH to a ComfyUI API-format workflow JSON file.")
        path = Path(self.config.comfyui_workflow_path).expanduser()
        try:
            workflow = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise VideoEngineError("The configured ComfyUI workflow file is missing or is not valid JSON.") from exc
        required = ("{{PROMPT}}", "{{WIDTH}}", "{{HEIGHT}}", "{{DURATION}}")
        if not isinstance(workflow, dict) or not all(self._contains(workflow, token) for token in required):
            raise VideoEngineError("The API workflow must use {{PROMPT}}, {{WIDTH}}, {{HEIGHT}}, and {{DURATION}} placeholders in compatible inputs.")
        return workflow

    @staticmethod
    def _contains(value: Any, token: str) -> bool:
        if isinstance(value, str):
            return token in value
        if isinstance(value, dict):
            return any(ComfyUIProvider._contains(item, token) for item in value.values())
        if isinstance(value, list):
            return any(ComfyUIProvider._contains(item, token) for item in value)
        return False

    def status(self) -> dict[str, Any]:
        ffmpeg = shutil.which(self.config.ffmpeg_path) if self.config.ffmpeg_path else None
        workflow_path = Path(self.config.comfyui_workflow_path).expanduser() if self.config.comfyui_workflow_path else None
        workflow = None
        workflow_valid = False
        if workflow_path and workflow_path.is_file():
            try:
                workflow = self.load_workflow()
                workflow_valid = True
            except VideoEngineError:
                pass
        connected = False
        try:
            request = urllib.request.Request(self.config.comfyui_base_url + "/system_stats")
            with urllib.request.urlopen(request, timeout=1.5) as response:
                connected = response.status == 200
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        configured = bool(workflow_valid and ffmpeg)
        ready = bool(configured and connected)
        has_dimensions = bool(workflow and self._contains(workflow, "{{WIDTH}}") and self._contains(workflow, "{{HEIGHT}}"))
        durations = []
        for value in self.config.comfyui_duration_seconds.split(","):
            try:
                seconds = int(value.strip())
                if 1 <= seconds <= 120:
                    durations.append(seconds)
            except ValueError:
                continue
        message = "ComfyUI, workflow, and FFmpeg are reachable. Output still depends on the workflow returning valid MP4 clips." if ready else "Requires a reachable ComfyUI server, an API-format workflow with {{PROMPT}}, and FFmpeg. No video is claimed until clips and the final MP4 are validated."
        return {
            "id": "comfyui", "label": "ComfyUI local video engine", "configured": configured,
            "ready": ready, "connected": connected, "workflow_configured": workflow_valid,
            "ffmpeg_available": bool(ffmpeg), "base_url": self.config.comfyui_base_url,
            "aspect_ratios": ["16:9", "9:16", "1:1"] if has_dimensions else [],
            "duration_presets": durations if workflow and self._contains(workflow, "{{DURATION}}") else [],
            "message": message,
        }

    def queue_scene(self, visual_prompt: str, aspect_ratio: str, duration_seconds: int, reference_image: str | None = None) -> str:
        workflow = self.load_workflow()
        expects_reference = self._contains(workflow, "{{REFERENCE_IMAGE}}")
        if expects_reference and not reference_image:
            raise VideoEngineError("This ComfyUI workflow needs a reference image. Upload at least one image to the project.")
        if reference_image and not expects_reference:
            raise VideoEngineError("To use uploaded images, add {{REFERENCE_IMAGE}} to a ComfyUI Load Image node in the workflow.")
        if expects_reference and not reference_image:
            raise VideoEngineError("This ComfyUI workflow needs a reference image. Upload at least one image to the project.")
        width, height = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (720, 720)}.get(aspect_ratio, (1280, 720))
        values: dict[str, Any] = {"{{PROMPT}}": visual_prompt, "{{WIDTH}}": width, "{{HEIGHT}}": height, "{{DURATION}}": duration_seconds, "{{FRAMES}}": duration_seconds * self.config.video_fps, "{{ASPECT_RATIO}}": aspect_ratio}
        if reference_image:
            values["{{REFERENCE_IMAGE}}"] = reference_image
        payload = {"prompt": self._replace_tokens(workflow, values)}
        response = self._json_request("/prompt", payload=payload, timeout=30)
        prompt_id = response.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise VideoEngineError("ComfyUI did not return a workflow job ID.")
        return prompt_id

    def supports_reference_images(self) -> bool:
        return self._contains(self.load_workflow(), "{{REFERENCE_IMAGE}}")

    def upload_reference_image(self, path: Path) -> str:
        boundary = "----AutoTube" + uuid4().hex
        mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(path.suffix.lower())
        if not mime:
            raise VideoEngineError("Reference images must be JPEG, PNG, or WebP.")
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{path.name}\"\r\nContent-Type: {mime}\r\n\r\n".encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode())
        request = urllib.request.Request(self.config.comfyui_base_url + "/upload/image?type=input&overwrite=true", data=body,
                                         headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise VideoEngineError("AutoTube could not upload a reference image to ComfyUI.") from exc
        name = result.get("name")
        subfolder = result.get("subfolder", "")
        if not isinstance(name, str) or Path(name).name != name or ".." in PurePosixPath(str(subfolder)).parts:
            raise VideoEngineError("ComfyUI returned an unsafe reference image path.")
        return f"{subfolder}/{name}" if subfolder else name

    @staticmethod
    def _replace_tokens(value: Any, values: dict[str, Any]) -> Any:
        if isinstance(value, str):
            if value in values:
                return values[value]
            result: Any = value
            for token, replacement in values.items():
                result = result.replace(token, str(replacement))
            return result
        if isinstance(value, list):
            return [ComfyUIProvider._replace_tokens(item, values) for item in value]
        if isinstance(value, dict):
            return {key: ComfyUIProvider._replace_tokens(item, values) for key, item in value.items()}
        return value

    def wait_for_clip(self, prompt_id: str, cancelled, timeout_seconds: int = 1800) -> bytes:
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if cancelled():
                raise VideoEngineError("Job cancelled. ComfyUI may continue its queued work independently.")
            history = self._json_request("/history/" + urllib.parse.quote(prompt_id, safe=""), timeout=15)
            entry = history.get(prompt_id)
            if entry:
                status = entry.get("status", {})
                if status.get("status_str") == "error":
                    raise VideoEngineError("The ComfyUI workflow failed. Check the local ComfyUI console for node and model details.")
                if status.get("completed"):
                    files = self._video_files(entry.get("outputs", {}))
                    if not files:
                        raise VideoEngineError("The ComfyUI workflow finished but returned no MP4 video output.")
                    return self.download_video(files[0])
            time.sleep(2)
        raise VideoEngineError("ComfyUI timed out before returning a video clip.")

    @staticmethod
    def _video_files(outputs: dict) -> list[dict[str, str]]:
        result: list[dict[str, str]] = []
        for node in outputs.values():
            if not isinstance(node, dict):
                continue
            for kind in ("videos", "gifs"):
                for item in node.get(kind, []):
                    if isinstance(item, dict) and str(item.get("filename", "")).lower().endswith(".mp4"):
                        filename = str(item["filename"])
                        subfolder = str(item.get("subfolder", ""))
                        if Path(filename).name != filename or ".." in PurePosixPath(subfolder).parts:
                            raise VideoEngineError("ComfyUI returned an unsafe output filename.")
                        result.append({"filename": filename, "subfolder": subfolder, "type": str(item.get("type", "output"))})
        return result

    def download_video(self, item: dict[str, str]) -> bytes:
        query = urllib.parse.urlencode(item)
        request = urllib.request.Request(self.config.comfyui_base_url + "/view?" + query)
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                content = response.read()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise VideoEngineError("AutoTube could not retrieve the ComfyUI MP4 output.") from exc
        if len(content) < 12 or content[4:8] != b"ftyp":
            raise VideoEngineError("The configured workflow output is not a valid MP4 file.")
        return content

    def _json_request(self, path: str, payload: dict | None = None, timeout: int = 15) -> dict:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(self.config.comfyui_base_url + path, data=data, headers={"Content-Type": "application/json"} if data else {}, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise VideoEngineError("Could not communicate with the configured ComfyUI server. Check its local service and console.") from exc


def provider_status() -> dict:
    status = ComfyUIProvider().status()
    status["deployment_scope"] = "local_development_only"
    status["public_cloud_eligible"] = False
    if settings.app_env.strip().lower() in {"production", "prod"}:
        status["ready"] = False
        status["message"] = "Local ComfyUI is disabled in production. No verified free cloud video provider is configured."
    return status

def video_setup_message() -> str:
    status = provider_status()
    if status["ready"]:
        return "ComfyUI and FFmpeg are ready. AutoTube will request real moving clips; the final MP4 is available only after clip and render validation."
    return status["message"]
