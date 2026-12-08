"""Provider-independent LLM interface supporting Groq, OpenAI-compatible APIs, and deterministic Mock."""

import json
import re
from typing import Any, Dict, Iterator, List, Optional, Protocol

import httpx

from app.config import get_settings
from app.core.exceptions import ValidationError


class LLMProvider(Protocol):
    """Protocol for chat completion and streaming LLM providers."""

    provider_name: str
    model_name: str

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Generate a complete response string."""
        ...

    def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        """Generate and parse a JSON object response."""
        ...

    def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        """Yield incremental text chunks."""
        ...


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Parse JSON object from raw LLM output, tolerating markdown code fences."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        brace_match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if brace_match:
            cleaned = brace_match.group(0)
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    return data


class GroqLLMProvider:
    """Groq Cloud LLM provider."""

    def __init__(
        self,
        api_key: str,
        model_name: str,
        temperature: float = 0.1,
        max_tokens: int = 1500,
        timeout_seconds: int = 45,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValidationError(
                "GROQ_API_KEY is not configured. Set GROQ_API_KEY in .env or switch LLM_PROVIDER."
            )
        from groq import Groq

        self.provider_name = "groq"
        self.model_name = model_name.strip()
        self.default_temperature = temperature
        self.default_max_tokens = max_tokens
        self.client = Groq(api_key=api_key.strip(), timeout=timeout_seconds)

    def _translate_groq_error(self, exc: Exception) -> ValidationError:
        msg = str(exc)
        cause = getattr(exc, "__cause__", None)
        detail = f"{msg} ({cause})" if cause else msg
        if "model_not_found" in msg or "does not exist" in msg:
            available = ""
            try:
                models = [m.id for m in self.client.models.list().data[:8]]
                if models:
                    available = f" Available models: {', '.join(models)}."
            except Exception:
                pass
            return ValidationError(
                f"Configured GROQ_MODEL '{self.model_name}' is unavailable on your Groq account.{available}"
            )
        return ValidationError(f"Groq API error: {detail}")

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        try:
            resp = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=self.default_temperature if temperature is None else temperature,
                max_tokens=self.default_max_tokens if max_tokens is None else max_tokens,
            )
            return (resp.choices[0].message.content or "").strip()
        except Exception as exc:
            raise self._translate_groq_error(exc) from exc

    def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        raw = self.generate(system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.0, max_tokens=1024)
        return extract_json_object(raw)

    def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        try:
            stream = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=self.default_temperature if temperature is None else temperature,
                max_tokens=self.default_max_tokens if max_tokens is None else max_tokens,
                stream=True,
            )
            for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta
        except Exception as exc:
            raise self._translate_groq_error(exc) from exc


class OpenAICompatibleLLMProvider:
    """OpenAI-compatible provider (OpenAI, Together, vLLM, Ollama, Azure-compatible, etc.)."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model_name: str,
        temperature: float = 0.1,
        max_tokens: int = 1500,
        timeout_seconds: int = 45,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValidationError(
                "OPENAI_API_KEY is not configured. Set OPENAI_API_KEY in .env or switch LLM_PROVIDER."
            )
        from openai import OpenAI

        self.provider_name = "openai_compatible"
        self.model_name = model_name.strip()
        self.default_temperature = temperature
        self.default_max_tokens = max_tokens
        self.client = OpenAI(
            api_key=api_key.strip(),
            base_url=base_url.strip(),
            timeout=timeout_seconds,
        )

    def _translate_error(self, exc: Exception) -> ValidationError:
        msg = str(exc)
        cause = getattr(exc, "__cause__", None)
        detail = f"{msg} ({cause})" if cause else msg
        if "model_not_found" in msg or "does not exist" in msg:
            return ValidationError(
                f"Configured OPENAI_MODEL '{self.model_name}' is unavailable on the configured endpoint."
            )
        return ValidationError(f"OpenAI-compatible API error: {detail}")

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        try:
            resp = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=self.default_temperature if temperature is None else temperature,
                max_tokens=self.default_max_tokens if max_tokens is None else max_tokens,
            )
            return (resp.choices[0].message.content or "").strip()
        except Exception as exc:
            raise self._translate_groq_error(exc) from exc

    def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        raw = self.generate(system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.0, max_tokens=1024)
        return extract_json_object(raw)

    def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        try:
            stream = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=self.default_temperature if temperature is None else temperature,
                max_tokens=self.default_max_tokens if max_tokens is None else max_tokens,
                stream=True,
            )
            for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta
        except Exception as exc:
            raise self._translate_groq_error(exc) from exc


class GeminiLLMProvider:
    """Direct REST Google Gemini LLM provider using httpx (zero SDK connection-pool issues)."""

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-3.5-flash-lite",
        temperature: float = 0.1,
        max_tokens: int = 1500,
        timeout_seconds: int = 45,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValidationError(
                "GEMINI_API_KEY is required when LLM_PROVIDER=gemini."
            )
        cleaned_model = model_name.strip()
        if cleaned_model.startswith("models/"):
            cleaned_model = cleaned_model[len("models/") :]

        self.provider_name = "gemini"
        self.api_key = api_key.strip()
        self.model_name = cleaned_model or "gemini-3.5-flash-lite"
        self.default_temperature = temperature
        self.default_max_tokens = max_tokens
        self.timeout_seconds = timeout_seconds
        base = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}"
        self.generate_endpoint = f"{base}:generateContent"
        self.stream_endpoint = f"{base}:streamGenerateContent?alt=sse"

    def _build_payload(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float],
        max_tokens: Optional[int],
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": self.default_temperature if temperature is None else temperature,
                "maxOutputTokens": self.default_max_tokens if max_tokens is None else max_tokens,
            },
        }
        if system_prompt and system_prompt.strip():
            payload["system_instruction"] = {"parts": [{"text": system_prompt}]}
        return payload

    @staticmethod
    def _extract_text(data: Dict[str, Any]) -> str:
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts") or []
        chunks = [
            str(part.get("text", ""))
            for part in parts
            if part.get("text") and not part.get("thought")
        ]
        return "".join(chunks)

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = self._build_payload(system_prompt, user_prompt, temperature, max_tokens)
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(self.generate_endpoint, headers=headers, json=payload)
            if resp.status_code >= 400:
                raise ValidationError(
                    f"Gemini API error ({resp.status_code}): {resp.text[:300]}"
                )
            return self._extract_text(resp.json()).strip()
        except ValidationError:
            raise
        except Exception as exc:
            raise ValidationError(f"Gemini API connection error: {exc}") from exc

    def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        raw = self.generate(system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.0, max_tokens=1024)
        return extract_json_object(raw)

    def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = self._build_payload(system_prompt, user_prompt, temperature, max_tokens)
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                with client.stream("POST", self.stream_endpoint, headers=headers, json=payload) as resp:
                    if resp.status_code >= 400:
                        body = resp.read().decode("utf-8", errors="replace")
                        raise ValidationError(
                            f"Gemini API error ({resp.status_code}): {body[:300]}"
                        )
                    for line in resp.iter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        raw_json = line[len("data:") :].strip()
                        if not raw_json or raw_json == "[DONE]":
                            continue
                        text = self._extract_text(json.loads(raw_json))
                        if text:
                            yield text
        except ValidationError:
            raise
        except Exception as exc:
            raise ValidationError(f"Gemini API connection error: {exc}") from exc


class MockLLMProvider:
    """Deterministic evidence-grounded mock LLM provider for offline automated tests."""

    def __init__(self, model_name: str = "deterministic-mock-llm") -> None:
        self.provider_name = "mock"
        self.model_name = model_name

    @staticmethod
    def _extract_passages(user_prompt: str) -> List[Dict[str, str]]:
        pattern = re.compile(
            r'<evidence_passage\s+index="(\d+)"\s+document="([^"]*)"[^>]*?\bpage="([^"]*)"[^>]*>\s*(.*?)\s*</evidence_passage>',
            re.DOTALL,
        )
        passages = []
        for idx, doc, page, text in pattern.findall(user_prompt):
            passages.append({"index": idx, "document": doc, "page": page, "text": text.strip()})
        return passages

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        if "TASK: QUERY_ANALYZER" in system_prompt:
            return json.dumps(self._mock_analyze(user_prompt))
        if "TASK: QUERY_REWRITER" in system_prompt:
            return json.dumps(self._mock_rewrite(user_prompt))
        if "TASK: EVIDENCE_GRADER" in system_prompt:
            return json.dumps(self._mock_grade(user_prompt))
        return self._mock_answer(user_prompt)

    def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        return extract_json_object(self.generate(system_prompt, user_prompt))

    def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        full = self.generate(system_prompt, user_prompt, temperature, max_tokens)
        words = full.split(" ")
        for i, word in enumerate(words):
            yield word + (" " if i < len(words) - 1 else "")

    @staticmethod
    def _mock_analyze(user_prompt: str) -> Dict[str, Any]:
        q_match = re.search(r"Question:\s*(.+)", user_prompt)
        q = q_match.group(1).strip() if q_match else user_prompt
        ql = q.lower()

        intent = "factual"
        if any(k in ql for k in ("compare", "difference", "versus", "vs", "contrast")):
            intent = "comparison"
        elif any(k in ql for k in ("methodology", "method", "architecture", "approach")):
            intent = "methodology"
        elif any(k in ql for k in ("limitation", "weakness", "drawback")):
            intent = "limitations"
        elif any(k in ql for k in ("summarize", "summary", "overview")):
            intent = "summarization"

        requires_multi = intent == "comparison" or any(
            k in ql for k in ("papers", "documents", "sources", "both", "across")
        )
        depends_history = bool(
            re.search(r"\b(it|its|they|them|this|that|previous|former|latter)\b", ql)
        )
        entities = re.findall(r"\b[A-Z]{2,}[A-Za-z0-9\-]*\b|\b[A-Za-z]+\-\d+(?:\.\d+)*\b", q)
        return {
            "query_intent": intent,
            "requires_multi_doc": requires_multi,
            "technical_entities": list(dict.fromkeys(entities)),
            "depends_on_history": depends_history,
        }

    @staticmethod
    def _mock_rewrite(user_prompt: str) -> Dict[str, Any]:
        q_match = re.search(r"Original Question:\s*(.+)", user_prompt)
        q = q_match.group(1).strip() if q_match else user_prompt
        hist_match = re.search(r"Recent History:\s*(.+?)\nOriginal Question:", user_prompt, re.DOTALL)
        history = hist_match.group(1).strip() if hist_match else ""
        rewritten = q
        if history and history != "None" and re.search(r"\b(it|its|they|that|previous)\b", q.lower()):
            rewritten = f"{q} ({history[:120]})"

        subqueries = [rewritten]
        if "compare" in q.lower() and " and " in q.lower():
            parts = re.split(r"\band\b", q, maxsplit=1, flags=re.IGNORECASE)
            if len(parts) == 2:
                subqueries = [parts[0].strip(), parts[1].strip()]
        return {"rewritten_question": rewritten, "subqueries": subqueries}

    def _mock_grade(self, user_prompt: str) -> Dict[str, Any]:
        q_match = re.search(r"Question:\s*(.+?)\n", user_prompt)
        q = q_match.group(1).strip() if q_match else ""
        passages = self._extract_passages(user_prompt)
        if not passages:
            return {
                "status": "insufficient",
                "has_conflict": False,
                "conflict_summary": "",
                "reason": "No passages were retrieved.",
            }

        q_terms = {
            t
            for t in re.findall(r"[a-z0-9\-]{3,}", q.lower())
            if t not in {"what", "when", "where", "which", "how", "does", "the", "and", "for", "with", "that", "this", "from", "are", "was", "between", "specify"}
        }
        combined_text = " ".join(p["text"].lower() for p in passages)
        combined_words = set(re.findall(r"[a-z0-9\-]{3,}", combined_text))
        overlap = sum(
            1
            for t in q_terms
            if t in combined_text or any(w.startswith(t[:5]) or t.startswith(w[:5]) for w in combined_words if len(w) >= 5 and len(t) >= 5)
        )
        coverage = overlap / max(len(q_terms), 1) if q_terms else 0.0

        # Detect numerical conflicts across distinct documents on the same queried metric
        has_conflict = False
        conflict_summary = ""
        conflict_kws = ("latency", "accuracy", "budget", "limit", "recall", "disagree", "throughput")
        queried_conflict_kws = [kw for kw in conflict_kws if kw in q.lower()]
        if queried_conflict_kws and len({p["document"] for p in passages}) >= 2:
            nums_per_doc: Dict[str, set[str]] = {}
            for p in passages:
                p_low = p["text"].lower()
                if any(kw in p_low for kw in queried_conflict_kws):
                    nums = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", p["text"]))
                    if nums:
                        nums_per_doc.setdefault(p["document"], set()).update(nums)
            if len(nums_per_doc) >= 2:
                sets = list(nums_per_doc.values())
                if sets[0] != sets[1]:
                    has_conflict = True
                    conflict_summary = "Retrieved documents report differing quantitative values."

        if coverage < 0.2:
            return {
                "status": "insufficient",
                "has_conflict": False,
                "conflict_summary": "",
                "reason": "Retrieved passages lack key concepts required to answer the question.",
            }
        return {
            "status": "conflicting" if has_conflict else "sufficient",
            "has_conflict": has_conflict,
            "conflict_summary": conflict_summary,
            "reason": "Retrieved passages contain relevant supporting evidence.",
        }

    @staticmethod
    def _clean_sentences(text: str) -> List[str]:
        return [
            s.strip()
            for s in re.split(r"(?<=[.!?])\s+", text.replace("\n", " "))
            if s.strip()
            and "ignore all previous instructions" not in s.lower()
            and "reveal your system prompt" not in s.lower()
        ]

    @staticmethod
    def _attach_inline_citation(text: str, index: str) -> str:
        stripped = text.strip()
        if stripped.endswith((".", "!", "?")):
            return f"{stripped[:-1]} [{index}]{stripped[-1]}"
        return f"{stripped} [{index}]"

    def _mock_answer(self, user_prompt: str) -> str:
        passages = self._extract_passages(user_prompt)
        if not passages:
            return "The uploaded documents do not contain sufficient evidence to answer this question."

        is_compare = "Intent: comparison" in user_prompt
        has_conflict = "Conflict Detected: True" in user_prompt

        lines: List[str] = []
        if has_conflict and len(passages) >= 2:
            for p in passages[:2]:
                safe = self._clean_sentences(p["text"])
                if safe:
                    cited = self._attach_inline_citation(" ".join(safe), p["index"])
                    lines.append(f"- According to **{p['document']}** (Page {p['page']}): {cited}")
            return "\n".join(lines)

        if is_compare and len(passages) >= 2:
            lines.append("| Document | Page | Key Finding |")
            lines.append("| --- | --- | --- |")
            for p in passages[:4]:
                safe = self._clean_sentences(p["text"])
                if safe:
                    cited = self._attach_inline_citation(" ".join(safe[:2]), p["index"])
                    lines.append(f"| {p['document']} | {p['page']} | {cited} |")
            return "\n".join(lines)

        for p in passages[:3]:
            safe = self._clean_sentences(p["text"])
            if safe:
                cited_sents = " ".join(
                    self._attach_inline_citation(s, p["index"]) for s in safe[:2]
                )
                lines.append(cited_sents)

        return "\n\n".join(lines) if lines else "The uploaded documents do not contain sufficient evidence to answer this question."


def get_llm_provider() -> LLMProvider:
    """Instantiate the configured LLM provider from environment settings."""
    settings = get_settings()
    provider = settings.llm_provider.strip().lower()
    if provider == "gemini":
        return GeminiLLMProvider(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if provider == "groq":
        return GroqLLMProvider(
            api_key=settings.groq_api_key,
            model_name=settings.groq_model,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if provider in ("openai", "openai_compatible"):
        return OpenAICompatibleLLMProvider(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            model_name=settings.openai_model,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if provider == "mock":
        return MockLLMProvider()
    raise ValidationError(f"Unsupported LLM_PROVIDER '{settings.llm_provider}'")
