"""Free AI text providers behind one interface.

Order with LLM_PROVIDER=auto: Gemini (free tier) -> Groq (free tier) -> Ollama (local) -> offline.
Model names change often, so "auto" asks each provider which models exist and picks a good one.
"""
from __future__ import annotations

import json
import logging
import re
import time

import requests

from .config import Settings

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class LLM:
    name = "base"

    def complete(self, prompt: str, system: str = "", json_mode: bool = False, temperature: float = 0.8) -> str:
        raise NotImplementedError

    def complete_json(self, prompt: str, system: str = "", temperature: float = 0.8, retries: int = 2):
        last = None
        for attempt in range(retries + 1):
            text = self.complete(prompt, system=system, json_mode=True, temperature=temperature)
            try:
                return extract_json(text)
            except ValueError as e:
                last = e
                log.warning("%s returned invalid JSON (attempt %d)", self.name, attempt + 1)
                prompt = prompt + "\n\nIMPORTANT: Reply with valid JSON only. No markdown, no comments."
        raise LLMError(f"{self.name}: could not get valid JSON: {last}")


def extract_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"[\[{].*[\]}]", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError as e:
            raise ValueError(str(e)) from e
    raise ValueError("no JSON found")


def _post(url: str, retries: int = 3, **kw) -> requests.Response:
    for attempt in range(retries):
        r = requests.post(url, timeout=180, **kw)
        if r.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
            wait = 15 * (attempt + 1)
            log.warning("AI provider busy (%s). Waiting %ss...", r.status_code, wait)
            time.sleep(wait)
            continue
        return r
    return r


# ---------------------------------------------------------------- Gemini
class Gemini(LLM):
    name = "gemini"
    BASE = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, key: str, model: str = "auto"):
        self.key = key
        self.model = model if model != "auto" else self._pick_model()

    def _pick_model(self) -> str:
        r = requests.get(f"{self.BASE}/models", params={"key": self.key, "pageSize": 200}, timeout=30)
        if r.status_code != 200:
            raise LLMError(f"Gemini: cannot list models ({r.status_code}): {r.text[:200]}")
        names = [
            m["name"].split("/", 1)[1]
            for m in r.json().get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])
        ]
        # Prefer stable "flash" models (generous free tier), newest version first.
        def score(n: str):
            ver = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
            v = float(ver.group(1)) if ver else 0
            bad = any(x in n for x in ("preview", "exp", "tts", "image", "live", "audio", "embedding", "thinking"))
            return ("flash" in n and "lite" not in n, not bad, v, -len(n))

        names = [n for n in names if n.startswith("gemini")]
        if not names:
            raise LLMError("Gemini: no usable models found for this key")
        best = max(names, key=score)
        log.info("Gemini model: %s", best)
        return best

    def complete(self, prompt, system="", json_mode=False, temperature=0.8):
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": 16384},
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        r = _post(f"{self.BASE}/models/{self.model}:generateContent", params={"key": self.key}, json=body)
        if r.status_code != 200:
            raise LLMError(f"Gemini {r.status_code}: {r.text[:300]}")
        data = r.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts if not p.get("thought"))
        except (KeyError, IndexError) as e:
            raise LLMError(f"Gemini: empty answer: {str(data)[:300]}") from e


# ---------------------------------------------------------------- Groq (OpenAI-compatible)
class Groq(LLM):
    name = "groq"
    BASE = "https://api.groq.com/openai/v1"
    PREFERRED = ("gpt-oss-120b", "llama-4", "llama-3.3-70b", "qwen", "gpt-oss-20b", "llama")

    def __init__(self, key: str, model: str = "auto"):
        self.key = key
        self.model = model if model != "auto" else self._pick_model()

    def _headers(self):
        return {"Authorization": f"Bearer {self.key}"}

    def _pick_model(self) -> str:
        r = requests.get(f"{self.BASE}/models", headers=self._headers(), timeout=30)
        if r.status_code != 200:
            raise LLMError(f"Groq: cannot list models ({r.status_code}): {r.text[:200]}")
        ids = [m["id"] for m in r.json().get("data", []) if m.get("active", True)]
        ids = [i for i in ids if not any(x in i for x in ("whisper", "guard", "tts", "playai", "compound"))]
        for pref in self.PREFERRED:
            for i in ids:
                if pref in i:
                    log.info("Groq model: %s", i)
                    return i
        if not ids:
            raise LLMError("Groq: no usable models")
        return ids[0]

    def complete(self, prompt, system="", json_mode=False, temperature=0.8):
        msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        body = {"model": self.model, "messages": msgs, "temperature": temperature, "max_tokens": 16000}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = _post(f"{self.BASE}/chat/completions", headers=self._headers(), json=body)
        if r.status_code != 200:
            raise LLMError(f"Groq {r.status_code}: {r.text[:300]}")
        return r.json()["choices"][0]["message"]["content"]


# ---------------------------------------------------------------- Ollama (local)
class Ollama(LLM):
    name = "ollama"

    def __init__(self, url: str, model: str):
        self.url, self.model = url.rstrip("/"), model
        requests.get(f"{self.url}/api/tags", timeout=3).raise_for_status()

    def complete(self, prompt, system="", json_mode=False, temperature=0.8):
        msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        body = {"model": self.model, "messages": msgs, "stream": False, "options": {"temperature": temperature}}
        if json_mode:
            body["format"] = "json"
        r = requests.post(f"{self.url}/api/chat", json=body, timeout=900)
        if r.status_code != 200:
            raise LLMError(f"Ollama {r.status_code}: {r.text[:300]}")
        return r.json()["message"]["content"]


# ---------------------------------------------------------------- Offline (testing only)
class Offline(LLM):
    """No AI at all. Produces placeholder text so the video pipeline can be tested without keys."""

    name = "offline"

    def complete(self, prompt, system="", json_mode=False, temperature=0.8):
        raise LLMError("offline provider only supports the built-in test script")


class FallbackLLM(LLM):
    """Tries each provider in order; moves to the next one if a provider fails."""

    def __init__(self, providers: list[LLM]):
        self.providers = providers
        self.name = "+".join(p.name for p in providers)

    def complete(self, prompt, system="", json_mode=False, temperature=0.8):
        errors = []
        for p in self.providers:
            try:
                return p.complete(prompt, system=system, json_mode=json_mode, temperature=temperature)
            except (LLMError, requests.RequestException) as e:
                log.warning("%s failed: %s", p.name, e)
                errors.append(f"{p.name}: {e}")
        raise LLMError("All AI providers failed:\n" + "\n".join(errors))


def get_llm(settings: Settings) -> LLM:
    want = settings.llm_provider
    if want == "offline":
        return Offline()
    providers: list[LLM] = []
    errors = []

    def attempt(factory):
        try:
            providers.append(factory())
        except Exception as e:  # noqa: BLE001
            errors.append(str(e))

    if want in ("auto", "gemini") and settings.gemini_api_key:
        attempt(lambda: Gemini(settings.gemini_api_key, settings.gemini_model))
    if want in ("auto", "groq") and settings.groq_api_key:
        attempt(lambda: Groq(settings.groq_api_key, settings.groq_model))
    if want in ("auto", "ollama"):
        attempt(lambda: Ollama(settings.ollama_url, settings.ollama_model))
    if not providers:
        if want == "auto":
            log.warning("No AI provider configured; using offline test mode. Add GEMINI_API_KEY to .env.")
            return Offline()
        raise LLMError(f"AI provider '{want}' unavailable: {'; '.join(errors) or 'missing API key'}")
    return providers[0] if len(providers) == 1 else FallbackLLM(providers)
