"""Local speech — transcribe on your Mac, optional spoken replies (no cloud STT/TTS)."""

from __future__ import annotations

import io
import platform
import re
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

_whisper_models: dict[str, object] = {}
_installed_voices: list[str] | None = None

# Best-first macOS voices — Daniel Enhanced unless user picks a Premium voice in .env.
_VOICE_PREFERENCE = (
    "Daniel (Enhanced)",
    "Daniel",
    "Reed (English (US))",
    "Reed (English (UK))",
    "Alex",
    "Karen",
    "Moira",
    "Samantha (Enhanced)",
    "Samantha",
    "Allison",
    "Ava",
    "Zoe",
)


def _digits_for_speech(number_text: str) -> str:
    digits = re.sub(r"\D", "", number_text)
    if not digits:
        return number_text
    return " ".join(digits)


_FOLLOWUP_MARKERS = (
    "what's next",
    "what is next",
    "whats next",
    "what would you like",
    "what else",
    "anything else",
    "any other questions",
    "another question",
    "how can i help",
    "how else can i",
    "let me know if",
    "let me know what",
    "let me know when",
    "just let me know",
    "would you like me to",
    "would you like to know",
    "would you like anything",
    "do you want to know",
    "do you want me to",
    "want to know more",
    "need anything else",
    "need any more",
    "if you need anything",
    "if you have any",
    "if you'd like",
    "if you would like",
    "go ahead and ask",
    "just ask",
    "just say",
    "feel free to ask",
    "happy to help with more",
    "i'm listening",
    "i am listening",
    "i'm here if",
    "i am here if",
    "i'm here to help",
    "i am here to help",
    "ask me anything",
    "ask away",
    "shoot if you",
    "that's all for now",
    "that is all for now",
    "hope that helps",
    "does that help",
    "make sense",
    "shall i",
    "should i",
    "can i help",
    "want me to",
    "need me to",
    "would you like",
    "do you need",
    "are you interested",
    "curious about",
    "wondering if",
    "like to hear",
    "like to know",
    "tell me if",
    "tell me what",
    "what do you think",
    "what about",
    "how about",
    "ready for",
    "want the",
    "need the",
)

_TRAILING_FOLLOWUP_RE = re.compile(
    r"(?i)(?:\s|[,;—–-]+)(?:"
    r"what(?:'s| is|s)? next[^.!?]*[.!?]?|"
    r"anything else[^.!?]*[.!?]?|"
    r"let me know[^.!?]*[.!?]?|"
    r"how can i help[^.!?]*[.!?]?|"
    r"feel free to (?:ask|let me know)[^.!?]*[.!?]?|"
    r"just (?:ask|let me know|say)[^.!?]*[.!?]?|"
    r"if you (?:need|want|have)[^.!?]*[.!?]?|"
    r"would you like[^.!?]*[.!?]?|"
    r"do you want[^.!?]*[.!?]?|"
    r"go ahead[^.!?]*[.!?]?|"
    r"i(?:'m| am) (?:listening|here)[^.!?]*[.!?]?"
    r")\s*$"
)


def strip_followups(text: str) -> str:
    """Remove chatty closing invitations (e.g. 'What's next?') — answer and stop."""
    original = str(text or "").strip()
    if not original:
        return original

    cleaned = original.replace("—", ". ").replace("–", ". ")
    for _ in range(6):
        parts = re.split(r"(?<=[.!?])\s+", cleaned)
        changed = False
        while parts:
            tail = parts[-1].strip().lower()
            if any(marker in tail for marker in _FOLLOWUP_MARKERS):
                parts.pop()
                changed = True
                continue
            break
        next_cleaned = " ".join(parts).strip()
        next_cleaned = _TRAILING_FOLLOWUP_RE.sub("", next_cleaned).strip()
        if not changed and next_cleaned == cleaned:
            break
        cleaned = next_cleaned

    cleaned = re.sub(r"\s+([.!?])", r"\1", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned if cleaned else original


def strip_spoken_followups(text: str) -> str:
    """Alias for TTS path."""
    return strip_spoken_answer(text)


def strip_spoken_answer(text: str) -> str:
    """Voice answers: drop follow-ups and any closing question sentence."""
    cleaned = strip_followups(text)
    if not cleaned:
        return cleaned
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    while parts:
        tail = parts[-1].strip()
        lower = tail.lower()
        if tail.endswith("?") or any(marker in lower for marker in _FOLLOWUP_MARKERS):
            parts.pop()
            continue
        break
    cleaned = " ".join(parts).strip()
    return cleaned if cleaned else strip_followups(text)


def format_text_for_speech(text: str) -> str:
    """Make RO numbers read digit-by-digit (547860), not as 547,860 (hundreds of thousands)."""
    if not text:
        return text

    def _ro_label(match: re.Match[str]) -> str:
        return f"{match.group(1)}{_digits_for_speech(match.group(2))}"

    spoken = str(text)
    spoken = re.sub(
        r"(?i)\b((?:RO|R\.O\.|repair order(?: number)?)\s*#?\s*)(\d[\d,]*)",
        _ro_label,
        spoken,
    )
    spoken = re.sub(
        r"(?<!\$)\b(\d{1,3}(?:,\d{3})+)\b",
        lambda m: _digits_for_speech(m.group(1)),
        spoken,
    )
    spoken = re.sub(
        r"(?<!\$)\b(\d{5,8})\b",
        lambda m: _digits_for_speech(m.group(1)),
        spoken,
    )
    return spoken


def humanize_for_speech(text: str) -> str:
    """Strip markdown and add brief pauses so macOS say sounds less robotic."""
    spoken = " ".join(str(text or "").split())
    if not spoken:
        return spoken

    spoken = re.sub(r"\*\*([^*]+)\*\*", r"\1", spoken)
    spoken = re.sub(r"\*([^*]+)\*", r"\1", spoken)
    spoken = re.sub(r"`([^`]+)`", r"\1", spoken)
    spoken = re.sub(r"^#+\s*", "", spoken, flags=re.MULTILINE)
    spoken = re.sub(r"(?m)^\s*[-•*]\s+", "", spoken)
    spoken = spoken.replace("—", ", ").replace("–", ", ").replace(";", ",")
    spoken = re.sub(r"\s*,\s*,", ", ", spoken)
    spoken = re.sub(r"\s{2,}", " ", spoken).strip()
    # Light comma pause — sentence-by-sentence delivery handles the rest.
    spoken = re.sub(r",\s+", ", [[slnc 120]] ", spoken)
    return spoken


def _speech_sentences(text: str) -> list[str]:
    """Split into short phrases for natural pacing (not one long robotic block)."""
    plain = re.sub(r"\[\[[^\]]+\]\]", " ", str(text or ""))
    plain = " ".join(plain.split())
    if not plain:
        return []
    parts = re.split(r"(?<=[.!?])\s+", plain)
    return [part.strip() for part in parts if part.strip()]


def wake_word_stack_status() -> tuple[bool, str]:
    try:
        import openwakeword  # noqa: F401
        import sounddevice  # noqa: F401
    except ImportError:
        return False, (
            "Hands-free mode needs `openwakeword` and `sounddevice`. Run: "
            "`python3 -m pip install -r requirements.txt`"
        )
    return True, "Wake word listener ready (say “Hey Jarvis”)."


def voice_stack_status() -> tuple[bool, str]:
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return False, (
            "Voice input needs `faster-whisper`. Run: "
            "`python3 -m pip install -r requirements.txt` "
            "and `brew install ffmpeg` if transcription fails."
        )
    return True, "Local voice (Whisper on CPU) is available."


def _get_whisper_model(model_size: str):
    size = (model_size or "base").strip().lower()
    if size not in _whisper_models:
        from faster_whisper import WhisperModel

        _whisper_models[size] = WhisperModel(size, device="cpu", compute_type="int8")
    return _whisper_models[size]


def transcribe_audio(audio_bytes: bytes, *, model_size: str = "base") -> tuple[str, str]:
    """Return (transcript, error). All processing stays on this machine."""
    if not audio_bytes:
        return "", "No audio recorded."

    ok, err = voice_stack_status()
    if not ok:
        return "", err

    suffix = ".webm"
    if audio_bytes[:4] == b"RIFF":
        suffix = ".wav"
    elif audio_bytes[:4] == b"fLaC":
        suffix = ".flac"

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name

        model = _get_whisper_model(model_size)
        segments, _info = model.transcribe(tmp_path, beam_size=1, vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
        if not text:
            return "", "Could not understand the recording — try again, closer to the mic."
        return text, ""
    except Exception as exc:
        hint = ""
        if "ffmpeg" in str(exc).lower() or "No such file" in str(exc):
            hint = " Install ffmpeg: `brew install ffmpeg`"
        return "", f"Transcription failed: {exc}.{hint}"
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)


def float32_to_wav_bytes(audio: np.ndarray, *, samplerate: int = 16000) -> bytes:
    mono = np.asarray(audio, dtype=np.float32).reshape(-1)
    mono = np.clip(mono, -1.0, 1.0)
    pcm = (mono * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(samplerate))
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def transcribe_array(
    audio: np.ndarray,
    *,
    samplerate: int = 16000,
    model_size: str = "base",
) -> tuple[str, str]:
    mono = np.asarray(audio, dtype=np.float32).reshape(-1)
    if mono.size < int(samplerate * 0.35):
        return "", "I didn't catch the question — try again after the chime."
    peak = float(np.max(np.abs(mono))) if mono.size else 0.0
    if peak < 0.004:
        return "", "I didn't catch the question — speak a little louder after the chime."
    # Quiet mics confuse Whisper; normalize before STT.
    mono = np.clip(mono * (0.85 / peak), -1.0, 1.0)

    ok, err = voice_stack_status()
    if not ok:
        return "", err

    try:
        import warnings

        model = _get_whisper_model(model_size)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            segments, _info = model.transcribe(
                mono,
                beam_size=1,
                language="en",
                vad_filter=False,
            )
        text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
        if not text:
            return "", "Could not understand — try asking again after the chime."
        return text, ""
    except Exception as exc:
        hint = ""
        if "ffmpeg" in str(exc).lower():
            hint = " Install ffmpeg: `brew install ffmpeg`"
        return "", f"Transcription failed: {exc}.{hint}"


def wait_for_quiet(
    *,
    samplerate: int = 16000,
    max_seconds: float = 1.8,
    quiet_rms: float = 0.018,
    quiet_chunks_needed: int = 4,
    device: int | None = None,
) -> None:
    """Discard mic input until the room is quiet (wake phrase / chime tail)."""
    import sounddevice as sd

    chunk_seconds = 0.1
    chunk_size = int(samplerate * chunk_seconds)
    max_chunks = max(1, int(max_seconds / chunk_seconds))
    quiet_run = 0

    try:
        with sd.InputStream(
            samplerate=samplerate,
            channels=1,
            dtype="float32",
            blocksize=chunk_size,
            device=device,
        ) as stream:
            for _ in range(max_chunks):
                chunk, _ = stream.read(chunk_size)
                chunk = np.asarray(chunk, dtype=np.float32).reshape(-1)
                rms = float(np.sqrt(np.mean(np.square(chunk))))
                if rms < quiet_rms:
                    quiet_run += 1
                    if quiet_run >= quiet_chunks_needed:
                        return
                else:
                    quiet_run = 0
    except Exception:
        return


def record_until_silence(
    *,
    samplerate: int = 16000,
    max_seconds: float = 22.0,
    silence_seconds: float = 1.4,
    silence_rms: float = 0.015,
    min_speech_seconds: float = 0.45,
    lead_in_seconds: float = 0.55,
    wait_for_speech_seconds: float = 10.0,
    device: int | None = None,
) -> tuple[np.ndarray, str]:
    """Record the user's question after the wake ack — wait for speech, then stop on silence."""
    import sounddevice as sd

    chunk_seconds = 0.1
    chunk_size = int(samplerate * chunk_seconds)
    max_chunks = int(max_seconds / chunk_seconds)
    silence_chunks_needed = max(1, int(silence_seconds / chunk_seconds))
    min_speech_chunks = max(1, int(min_speech_seconds / chunk_seconds))
    lead_in_chunks = max(0, int(lead_in_seconds / chunk_seconds))
    wait_chunks = max(lead_in_chunks + 1, int(wait_for_speech_seconds / chunk_seconds))
    frames: list[np.ndarray] = []
    silent_run = 0
    heard_speech = False
    speech_chunks = 0

    try:
        with sd.InputStream(
            samplerate=samplerate,
            channels=1,
            dtype="float32",
            blocksize=chunk_size,
            device=device,
        ) as stream:
            for chunk_idx in range(max_chunks):
                chunk, _overflowed = stream.read(chunk_size)
                chunk = np.asarray(chunk, dtype=np.float32).reshape(-1)
                if chunk_idx < lead_in_chunks:
                    continue

                rms = float(np.sqrt(np.mean(np.square(chunk))))
                if rms >= silence_rms:
                    heard_speech = True
                    speech_chunks += 1
                    silent_run = 0
                elif heard_speech:
                    silent_run += 1
                    if silent_run >= silence_chunks_needed:
                        break
                elif chunk_idx >= wait_chunks:
                    break

                if heard_speech:
                    frames.append(chunk.copy())
    except Exception as exc:
        return np.array([], dtype=np.float32), f"Microphone error: {exc}"

    if not frames or speech_chunks < min_speech_chunks:
        return (
            np.array([], dtype=np.float32),
            "I didn't hear a question — ask right after the chime.",
        )

    return np.concatenate(frames, axis=0), ""


def play_wake_chime() -> None:
    if platform.system() != "Darwin":
        return
    for path in (
        "/System/Library/Sounds/Ping.aiff",
        "/System/Library/Sounds/Pop.aiff",
    ):
        if Path(path).is_file():
            subprocess.run(["afplay", path], check=False, timeout=3)
            return


def _load_installed_voices() -> list[str]:
    global _installed_voices
    if _installed_voices is not None:
        return _installed_voices
    if platform.system() != "Darwin":
        _installed_voices = ["Daniel"]
        return _installed_voices
    try:
        result = subprocess.run(
            ["say", "-v", "?"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        voices: list[str] = []
        seen: set[str] = set()
        for line in result.stdout.splitlines():
            match = re.match(r"^(.+?)\s+([a-z]{2}_[A-Z]{2,3})\b", line.strip())
            if not match:
                continue
            name = match.group(1).strip()
            if name and name not in seen:
                voices.append(name)
                seen.add(name)
        _installed_voices = voices
    except Exception:
        _installed_voices = ["Daniel", "Samantha"]
    return _installed_voices


def resolve_tts_voice(preferred: str | None = None) -> str:
    installed = set(_load_installed_voices())
    choice = (preferred or "").strip()
    if choice and choice in installed:
        return choice
    for name in _VOICE_PREFERENCE:
        if name in installed:
            return name
    # Prefer any Enhanced / Premium English voice before legacy defaults.
    for name in _load_installed_voices():
        lower = name.lower()
        if "enhanced" in lower or "premium" in lower:
            if "english" in lower or name.endswith("en_US") or name.endswith("en_GB"):
                return name
            if "Daniel" in name or "Samantha" in name or "Ava" in name:
                return name
    return next(iter(installed), "Daniel")


def list_mac_voices() -> list[str]:
    installed = _load_installed_voices()
    ordered = [v for v in _VOICE_PREFERENCE if v in installed]
    for name in installed:
        if name not in ordered:
            ordered.append(name)
    return ordered[:12] or ["Daniel"]


def _prepare_speech_text(text: str) -> str:
    clean = format_text_for_speech(strip_spoken_followups(" ".join(str(text or "").split())))
    return humanize_for_speech(clean)


def _say_args(*, voice: str, rate: int) -> list[str]:
    return ["say", "-v", voice, "-r", str(rate)]


def _speak_phrase(phrase: str, *, voice: str, rate: int) -> None:
    subprocess.run(
        [*_say_args(voice=voice, rate=rate), phrase],
        check=True,
        timeout=90,
    )


def speak_aloud(text: str, *, voice: str | None = None, rate: int | None = None) -> str:
    """Speak through Mac speakers. Returns error message or empty string."""
    if platform.system() != "Darwin":
        return "Spoken replies use macOS and work on Mac only."

    from jarvis.config import TTS_RATE, TTS_VOICE

    resolved_voice = resolve_tts_voice(voice or TTS_VOICE or None)
    speech_rate = TTS_RATE if rate is None else rate
    clean = _prepare_speech_text(text)
    if not clean:
        return "Nothing to speak."
    if len(clean) > 1200:
        clean = _trim_for_speech(clean, max_chars=1200)
    try:
        _speak_phrase(clean, voice=resolved_voice, rate=speech_rate)
        return ""
    except Exception as exc:
        return str(exc)


def _trim_for_speech(text: str, *, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    chunk = text[:max_chars]
    for sep in (". ", "? ", "! "):
        idx = chunk.rfind(sep)
        if idx > max_chars // 2:
            return chunk[: idx + len(sep)].strip()
    return chunk.rstrip() + "…"


def speak_text(text: str, *, voice: str | None = None, rate: int | None = None) -> tuple[bytes | None, str]:
    """macOS `say` — local text-to-speech. Returns AIFF bytes for playback."""
    if platform.system() != "Darwin":
        return None, "Spoken replies use macOS `say` and work on Mac only."

    from jarvis.config import TTS_RATE, TTS_VOICE

    resolved_voice = resolve_tts_voice(voice or TTS_VOICE or None)
    speech_rate = TTS_RATE if rate is None else rate
    clean = _prepare_speech_text(text)
    if not clean:
        return None, "Nothing to speak."
    if len(clean) > 1200:
        clean = _trim_for_speech(clean, max_chars=1200)

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".aiff", delete=False) as tmp:
            tmp_path = tmp.name
        subprocess.run(
            [*_say_args(voice=resolved_voice, rate=speech_rate), "-o", tmp_path, clean],
            check=True,
            timeout=120,
        )
        return Path(tmp_path).read_bytes(), ""
    except FileNotFoundError:
        return None, "macOS `say` command not found."
    except subprocess.CalledProcessError as exc:
        return None, f"Speech failed: {exc}"
    except Exception as exc:
        return None, str(exc)
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)


def default_tts_voice() -> str:
    from jarvis.config import TTS_VOICE

    return resolve_tts_voice(TTS_VOICE or None)
