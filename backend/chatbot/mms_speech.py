"""
Self-hosted, free voice I/O for the chatbot via Meta's MMS (Massively
Multilingual Speech) models -- replaces the browser-only Web Speech API
(SpeechRecognition / speechSynthesis) so Kannada/Hindi/English voice input
and output work the same regardless of the farmer's browser or device,
instead of depending on whatever speech support (or lack of it) their
specific browser happens to ship. No API key, no per-request cost, no
network dependency at inference time once the model weights are cached
locally (Hugging Face Hub downloads them on first use).

Both public functions are deliberately PURE fail-soft functions, same
contract as chatbot.gemini_chat.generate_chat_reply: return `None` on ANY
failure (model load error, bad/empty audio, out-of-memory, unexpected
shape) and never raise, so callers (the views) can always degrade
gracefully -- a transcription failure means "please type instead", a
synthesis failure means the reply just isn't read aloud; the chat itself
never breaks either way.

Models are loaded lazily and cached as module-level singletons, NOT
reloaded per request -- facebook/mms-1b-all alone is roughly a billion
parameters, so reloading it on every call would make every voice message
take tens of seconds. The trade-off: the first request in each language
after the server starts is slow (loading + first-time download from
Hugging Face Hub, cached to disk after that); every request after that
reuses the already-loaded model.
"""
import io
import logging

import soundfile as sf
import torch
from transformers import AutoProcessor, AutoTokenizer, VitsModel, Wav2Vec2ForCTC

logger = logging.getLogger(__name__)

# This app's own i18n codes -> the codes each MMS model family expects.
# Text-to-speech: one separate model checkpoint per language.
_TTS_MODEL_IDS = {
    "en": "facebook/mms-tts-eng",
    "kn": "facebook/mms-tts-kan",
    "hi": "facebook/mms-tts-hin",
}
# Speech-to-text: ONE shared model (facebook/mms-1b-all) with per-language
# adapter weights switched in at inference time -- ISO 639-3 codes, not
# this app's own en/kn/hi codes.
_ASR_MODEL_ID = "facebook/mms-1b-all"
_ASR_LANGUAGE_CODES = {"en": "eng", "kn": "kan", "hi": "hin"}

# The frontend's custom recorder (frontend/src/utils/audioRecorder.js)
# always captures and encodes audio at this exact sample rate before
# uploading -- the backend never resamples, it only ever expects 16kHz
# mono WAV in. Keeping both ends of this app-internal contract at the
# same constant value (rather than each independently settling on
# "16000") is why it's called out here instead of just inlined below.
EXPECTED_SAMPLE_RATE = 16000
# Self-imposed guard against a runaway recording -- not an external API's
# limit (there's no vendor here to impose one), just a sane cap so one
# upload can't tie up the server for minutes of inference time.
MAX_AUDIO_SECONDS = 30

_tts_cache = {}  # ui_language -> (model, tokenizer)
_asr_model = None
_asr_processor = None
_asr_loaded_language = None  # the ISO 639-3 code the adapter is currently set to


def _get_tts(ui_language):
    if ui_language in _tts_cache:
        return _tts_cache[ui_language]

    model_id = _TTS_MODEL_IDS.get(ui_language, _TTS_MODEL_IDS["en"])
    model = VitsModel.from_pretrained(model_id)
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    _tts_cache[ui_language] = (model, tokenizer)
    return model, tokenizer


def _get_asr(target_lang):
    global _asr_model, _asr_processor, _asr_loaded_language

    if _asr_model is None:
        _asr_processor = AutoProcessor.from_pretrained(_ASR_MODEL_ID, target_lang=target_lang)
        _asr_model = Wav2Vec2ForCTC.from_pretrained(
            _ASR_MODEL_ID, target_lang=target_lang, ignore_mismatched_sizes=True
        )
        _asr_loaded_language = target_lang
    elif _asr_loaded_language != target_lang:
        _asr_processor.tokenizer.set_target_lang(target_lang)
        _asr_model.load_adapter(target_lang)
        _asr_loaded_language = target_lang

    return _asr_model, _asr_processor


def synthesize_speech(text, ui_language):
    """
    Returns 16-bit PCM WAV bytes of `text` spoken in `ui_language`
    ("en"/"kn"/"hi"), or `None` on any failure.
    """
    try:
        model, tokenizer = _get_tts(ui_language)
        inputs = tokenizer(text, return_tensors="pt")
        with torch.no_grad():
            output = model(**inputs).waveform
        waveform = output.squeeze().cpu().numpy()
        buffer = io.BytesIO()
        sf.write(buffer, waveform, model.config.sampling_rate, format="WAV", subtype="PCM_16")
        return buffer.getvalue()
    except Exception as exc:  # noqa: BLE001 -- deliberately broad: ANY
        # failure here (model load, OOM, bad input) must degrade the voice
        # reply silently, never break the chat response itself.
        logger.warning(
            "MMS text-to-speech failed (%s) for language %s -- reply will be text-only.",
            type(exc).__name__, ui_language,
        )
        return None


def transcribe_audio(audio_bytes, ui_language):
    """
    Returns the transcript of `audio_bytes` (16kHz mono WAV) spoken in
    `ui_language` ("en"/"kn"/"hi"), or `None` on any failure.
    """
    target_lang = _ASR_LANGUAGE_CODES.get(ui_language, "eng")

    try:
        waveform, sample_rate = sf.read(io.BytesIO(audio_bytes), dtype="float32")
        if waveform.ndim > 1:
            waveform = waveform.mean(axis=1)  # defensive: collapse to mono
        if len(waveform) / max(sample_rate, 1) > MAX_AUDIO_SECONDS:
            logger.warning("MMS speech-to-text rejected an over-long recording (%s).", ui_language)
            return None
        if sample_rate != EXPECTED_SAMPLE_RATE:
            logger.warning(
                "MMS speech-to-text got audio at %sHz, expected %sHz -- transcribing anyway.",
                sample_rate, EXPECTED_SAMPLE_RATE,
            )

        model, processor = _get_asr(target_lang)
        inputs = processor(waveform, sampling_rate=sample_rate, return_tensors="pt")
        with torch.no_grad():
            logits = model(inputs.input_values).logits
        predicted_ids = torch.argmax(logits, dim=-1)
        transcript = processor.batch_decode(predicted_ids)[0]
        return transcript.strip() or None
    except Exception as exc:  # noqa: BLE001 -- see synthesize_speech above
        logger.warning(
            "MMS speech-to-text failed (%s) for language %s -- farmer can still type.",
            type(exc).__name__, ui_language,
        )
        return None
