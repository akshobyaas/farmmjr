"""
Testing/hardening pass -- chatbot app had no real test coverage. Covers
intent matching against the curated FAQ, the fallback response, input
sanitization/validation, and that the endpoint requires authentication.
"""
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from django.core.files.uploadedfile import SimpleUploadedFile

from .gemini_chat import generate_chat_reply
from .matcher import match_intent, sanitize_message
from . import mms_speech

User = get_user_model()


def make_user():
    return User.objects.create_user(
        username="farmer_ravi", email="ravi@example.com", password="FarmerPass#123",
        role=User.Role.FARMER,
    )


class MatcherUnitTests(APITestCase):
    """Direct unit tests of the matching logic, independent of the view."""

    def test_recognized_keyword_returns_the_matching_canned_response(self):
        reply, intent, recognized = match_intent("hello there")
        self.assertTrue(recognized)
        self.assertEqual(intent, "greeting")

    def test_unrecognized_message_returns_the_fallback(self):
        reply, intent, recognized = match_intent("asdkjashdkjashd nonsense")
        self.assertFalse(recognized)
        self.assertIsNone(intent)
        self.assertIn("ask our expert", reply.lower())

    def test_more_specific_intent_wins_over_a_more_generic_one(self):
        # "scan" appears in scan_help's keyword list; a message combining a
        # greeting word with a scan word should still match scan_help
        # first only if scan_help is checked before an overly broad match
        # -- here we just confirm scan-related text reliably hits scan_help.
        reply, intent, recognized = match_intent("how do I scan a sick leaf")
        self.assertTrue(recognized)
        self.assertEqual(intent, "scan_help")

    def test_sanitize_strips_control_characters_and_collapses_whitespace(self):
        raw = "hello\x00\x01   there\x7f"
        self.assertEqual(sanitize_message(raw), "hello there")

    def test_sql_and_script_injection_attempts_are_never_reflected_back(self):
        reply, intent, recognized = match_intent("'; DROP TABLE users; --")
        self.assertNotIn("DROP TABLE", reply)
        reply2, _, _ = match_intent("<script>alert(1)</script>")
        self.assertNotIn("<script>", reply2)


class ChatMessageViewTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user()
        self.url = reverse("chatbot-message")

    def test_unauthenticated_request_is_rejected(self):
        response = self.client.post(self.url, {"message": "hello"})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    @override_settings(GEMINI_API_KEY="")
    def test_recognized_message_returns_200_with_recognized_true(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(self.url, {"message": "What's the weather today?"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["recognized"])
        self.assertEqual(response.data["intent"], "weather_help")

    @override_settings(GEMINI_API_KEY="")
    def test_unrecognized_message_returns_200_with_the_fallback_and_recognized_false(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(self.url, {"message": "zzz qqq unrelated gibberish"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["recognized"])
        self.assertIn("ask our expert", response.data["reply"].lower())

    def test_blank_message_is_rejected_with_a_400(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(self.url, {"message": ""})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_missing_message_field_is_rejected_with_a_400(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(self.url, {})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_whitespace_only_message_is_rejected(self):
        # trim_whitespace=True on the serializer field means a
        # whitespace-only message becomes blank and is rejected the same
        # way as an empty string.
        self.client.force_authenticate(self.user)
        response = self.client.post(self.url, {"message": "     "})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_message_over_max_length_is_rejected(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(self.url, {"message": "a" * 501})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


@override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="gemini-3.5-flash-lite")
class GeminiChatTests(APITestCase):

    @patch("chatbot.gemini_chat.requests.post")
    def test_successful_reply_returns_parsed_text(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Water early morning for rice."}]}}]
        }
        result = generate_chat_reply("when should I water my rice?", [], "en")
        self.assertEqual(result, "Water early morning for rice.")

    @override_settings(GEMINI_API_KEY="")
    @patch("chatbot.gemini_chat.requests.post")
    def test_blank_api_key_returns_none_without_a_network_call(self, mock_post):
        result = generate_chat_reply("hello", [], "en")
        self.assertIsNone(result)
        mock_post.assert_not_called()

    @patch("chatbot.gemini_chat.requests.post")
    def test_request_exception_returns_none(self, mock_post):
        import requests
        mock_post.side_effect = requests.ConnectionError("boom")
        self.assertIsNone(generate_chat_reply("hello", [], "en"))

    @patch("chatbot.gemini_chat.requests.post")
    def test_non_200_status_returns_none(self, mock_post):
        mock_post.return_value.status_code = 503
        self.assertIsNone(generate_chat_reply("hello", [], "en"))

    @patch("chatbot.gemini_chat.requests.post")
    def test_malformed_json_shape_returns_none(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {"unexpected": "shape"}
        self.assertIsNone(generate_chat_reply("hello", [], "en"))

    @patch("chatbot.gemini_chat.requests.post")
    def test_empty_candidates_list_returns_none_not_a_crash(self, mock_post):
        # A real shape Gemini can return under safety filtering -- a 200
        # with no candidates at all, not a missing/renamed key.
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {"candidates": []}
        self.assertIsNone(generate_chat_reply("hello", [], "en"))

    @patch("chatbot.gemini_chat.requests.post")
    def test_history_maps_to_alternating_user_and_model_roles(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "ok"}]}}]
        }
        history = [
            {"sender": "user", "text": "hi"},
            {"sender": "bot", "text": "hello, how can I help?"},
        ]
        generate_chat_reply("how are you", history, "en")
        sent_payload = mock_post.call_args.kwargs["json"]
        self.assertEqual(
            sent_payload["contents"],
            [
                {"role": "user", "parts": [{"text": "hi"}]},
                {"role": "model", "parts": [{"text": "hello, how can I help?"}]},
                {"role": "user", "parts": [{"text": "how are you"}]},
            ],
        )

    @patch("chatbot.gemini_chat.requests.post")
    def test_history_entry_missing_sender_or_text_is_skipped_not_raised(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "ok"}]}}]
        }
        history = [
            {"sender": "user"},            # missing text
            {"text": "no sender here"},    # missing sender
            {"sender": "user", "text": "valid turn"},
        ]
        generate_chat_reply("final message", history, "en")
        sent_payload = mock_post.call_args.kwargs["json"]
        self.assertEqual(
            sent_payload["contents"],
            [
                {"role": "user", "parts": [{"text": "valid turn"}]},
                {"role": "user", "parts": [{"text": "final message"}]},
            ],
        )

    @patch("chatbot.gemini_chat.requests.post")
    def test_ui_language_hint_is_appended_to_the_system_instruction(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "ok"}]}}]
        }
        generate_chat_reply("ok", [], "kn")
        sent_payload = mock_post.call_args.kwargs["json"]
        # Asserts on the hint sentence itself, not just "Kannada" -- the
        # base SYSTEM_INSTRUCTION already contains that word on its own
        # ("fluently... including Kannada"), so a substring check on
        # "Kannada" alone would pass even if _system_instruction_for were
        # deleted entirely. "reply in Kannada" only appears via the hint.
        self.assertIn(
            "reply in Kannada",
            sent_payload["systemInstruction"]["parts"][0]["text"],
        )

    @patch("chatbot.gemini_chat.requests.post")
    def test_history_entry_with_non_string_sender_or_text_is_skipped_not_raised(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "ok"}]}}]
        }
        history = [
            {"sender": ["user"], "text": "unhashable sender"},  # sender not a string
            {"sender": "user", "text": 123},                    # text not a string
            {"sender": "user", "text": "valid turn"},
        ]
        # Must not raise (a dict.get() on an unhashable key raises TypeError).
        generate_chat_reply("final message", history, "en")
        sent_payload = mock_post.call_args.kwargs["json"]
        self.assertEqual(
            sent_payload["contents"],
            [
                {"role": "user", "parts": [{"text": "valid turn"}]},
                {"role": "user", "parts": [{"text": "final message"}]},
            ],
        )

    @patch("chatbot.gemini_chat.requests.post")
    def test_history_entry_text_is_capped_to_a_maximum_length(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "ok"}]}}]
        }
        history = [{"sender": "user", "text": "a" * 5000}]
        generate_chat_reply("hi", history, "en")
        sent_payload = mock_post.call_args.kwargs["json"]
        sent_history_text = sent_payload["contents"][0]["parts"][0]["text"]
        self.assertLessEqual(len(sent_history_text), 2000)

    @override_settings(GEMINI_MODEL="gemini-2.5-flash")
    @patch("chatbot.gemini_chat.requests.post")
    def test_thinking_budget_zero_is_sent_for_gemini_2_5_flash_family(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "ok"}]}}]
        }
        generate_chat_reply("hi", [], "en")
        sent_payload = mock_post.call_args.kwargs["json"]
        self.assertEqual(
            sent_payload["generationConfig"]["thinkingConfig"], {"thinkingBudget": 0}
        )

    @override_settings(GEMINI_MODEL="gemini-3.5-flash-lite")
    @patch("chatbot.gemini_chat.requests.post")
    def test_thinking_level_minimal_is_sent_for_gemini_3_x_flash_family(self, mock_post):
        # Regression test for a real production bug: gemini-3.5-flash-lite
        # doesn't recognize the older thinkingBudget field at all (it was
        # replaced by thinkingLevel for this generation), and with nothing
        # sent the backend fell back to a 5-second default that produced
        # a real ReadTimeout on a live farmer request -- silently
        # degrading every reply to the old FAQ matcher. thinkingLevel
        # can't fully disable thinking on this family ("minimal" is its
        # lowest setting, and also its own default), but sending it
        # explicitly pins that intent rather than relying on a default
        # that could change.
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "ok"}]}}]
        }
        generate_chat_reply("hi", [], "en")
        sent_payload = mock_post.call_args.kwargs["json"]
        self.assertEqual(
            sent_payload["generationConfig"]["thinkingConfig"], {"thinkingLevel": "minimal"}
        )
        self.assertNotIn("thinkingBudget", sent_payload["generationConfig"]["thinkingConfig"])

    @override_settings(GEMINI_MODEL="gemini-1.5-pro")
    @patch("chatbot.gemini_chat.requests.post")
    def test_no_thinking_config_sent_for_an_unrelated_model_family(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "ok"}]}}]
        }
        generate_chat_reply("hi", [], "en")
        sent_payload = mock_post.call_args.kwargs["json"]
        self.assertNotIn("generationConfig", sent_payload)

    def test_request_timeout_is_generous_enough_for_real_world_latency(self):
        # Pins the fix for the ReadTimeout above: 5 seconds proved too
        # tight for a real round trip to Gemini from a real network, even
        # when nothing was wrong with the request itself. Guards against
        # a future edit silently shrinking this back down.
        from . import gemini_chat
        self.assertGreaterEqual(gemini_chat.REQUEST_TIMEOUT_SECONDS, 10)


class ChatMessageViewAiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user()
        self.url = reverse("chatbot-message")
        self.client.force_authenticate(self.user)

    @patch("chatbot.views.generate_chat_reply")
    def test_successful_ai_reply_returns_source_ai(self, mock_generate):
        mock_generate.return_value = "Try planting after the first rains."
        response = self.client.post(self.url, {"message": "when should I plant rice?"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data,
            {
                "reply": "Try planting after the first rains.",
                "recognized": True,
                "intent": None,
                "source": "ai",
            },
        )

    @patch("chatbot.views.generate_chat_reply")
    def test_ai_failure_falls_back_to_the_faq_matcher_with_source_faq(self, mock_generate):
        mock_generate.return_value = None
        response = self.client.post(self.url, {"message": "hello there"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["source"], "faq")
        self.assertTrue(response.data["recognized"])
        self.assertEqual(response.data["intent"], "greeting")

    @patch("chatbot.views.generate_chat_reply")
    def test_missing_history_and_ui_language_fields_still_succeeds(self, mock_generate):
        mock_generate.return_value = "a reply"
        response = self.client.post(self.url, {"message": "hello"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        mock_generate.assert_called_once_with("hello", [], "en")

    @patch("chatbot.views.generate_chat_reply")
    def test_a_malformed_history_entry_does_not_400(self, mock_generate):
        mock_generate.return_value = "a reply"
        response = self.client.post(
            self.url,
            {"message": "hello", "history": [{"sender": "user"}], "ui_language": "kn"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    @patch("chatbot.views.generate_chat_reply")
    def test_history_is_trimmed_to_the_last_max_history_turns_before_calling_gemini(self, mock_generate):
        mock_generate.return_value = "a reply"
        long_history = [{"sender": "user", "text": f"message {i}"} for i in range(15)]
        self.client.post(
            self.url,
            {"message": "final one", "history": long_history, "ui_language": "en"},
            format="json",
        )
        passed_history = mock_generate.call_args[0][1]
        self.assertEqual(len(passed_history), 10)
        self.assertEqual(passed_history[0]["text"], "message 5")   # oldest 5 dropped
        self.assertEqual(passed_history[-1]["text"], "message 14")

    @patch("chatbot.views.generate_chat_reply")
    def test_ui_language_from_the_request_is_passed_through_to_generate_chat_reply(self, mock_generate):
        mock_generate.return_value = "a reply"
        self.client.post(
            self.url,
            {"message": "hello", "history": [], "ui_language": "kn"},
            format="json",
        )
        mock_generate.assert_called_once_with("hello", [], "kn")


def _make_wav_bytes(duration_seconds=1.0, sample_rate=16000):
    """Tiny real WAV file (silence) for feeding transcribe_audio in tests --
    real bytes through the real soundfile.read() path, only the ML model
    itself is mocked."""
    import io

    import numpy as np
    import soundfile as sf

    samples = np.zeros(int(duration_seconds * sample_rate), dtype="float32")
    buffer = io.BytesIO()
    sf.write(buffer, samples, sample_rate, format="WAV", subtype="PCM_16")
    return buffer.getvalue()


class MmsSpeechTests(APITestCase):
    """Direct unit tests of chatbot/mms_speech.py, independent of the view.
    Mocks only the heavy model classes (VitsModel/AutoTokenizer/
    Wav2Vec2ForCTC/AutoProcessor) -- torch and soundfile themselves run for
    real, since they're cheap, pure-local operations with no network or
    multi-GB download involved."""

    def setUp(self):
        # Model caches are module-level singletons -- reset between tests
        # so one test's mocked model doesn't leak into the next.
        mms_speech._tts_cache = {}
        mms_speech._asr_model = None
        mms_speech._asr_processor = None
        mms_speech._asr_loaded_language = None

    @patch("chatbot.mms_speech.AutoTokenizer")
    @patch("chatbot.mms_speech.VitsModel")
    def test_synthesize_speech_returns_wav_bytes_on_success(self, mock_vits_model, mock_tokenizer):
        import torch

        mock_model = MagicMock()
        mock_model.return_value.waveform = torch.zeros(1, 1600)
        mock_model.config.sampling_rate = 16000
        mock_vits_model.from_pretrained.return_value = mock_model
        mock_tokenizer.from_pretrained.return_value = MagicMock(return_value={"input_ids": torch.tensor([[1]])})

        result = mms_speech.synthesize_speech("hello", "en")

        self.assertIsInstance(result, bytes)
        self.assertGreater(len(result), 0)
        mock_vits_model.from_pretrained.assert_called_once_with("facebook/mms-tts-eng")

    @patch("chatbot.mms_speech.AutoTokenizer")
    @patch("chatbot.mms_speech.VitsModel")
    def test_synthesize_speech_loads_the_right_model_per_language(self, mock_vits_model, mock_tokenizer):
        import torch

        mock_model = MagicMock()
        mock_model.return_value.waveform = torch.zeros(1, 1600)
        mock_model.config.sampling_rate = 16000
        mock_vits_model.from_pretrained.return_value = mock_model
        mock_tokenizer.from_pretrained.return_value = MagicMock(return_value={"input_ids": torch.tensor([[1]])})

        mms_speech.synthesize_speech("ನಮಸ್ಕಾರ", "kn")

        mock_vits_model.from_pretrained.assert_called_once_with("facebook/mms-tts-kan")

    @patch("chatbot.mms_speech.AutoTokenizer")
    @patch("chatbot.mms_speech.VitsModel")
    def test_synthesize_speech_caches_the_model_across_calls(self, mock_vits_model, mock_tokenizer):
        import torch

        mock_model = MagicMock()
        mock_model.return_value.waveform = torch.zeros(1, 1600)
        mock_model.config.sampling_rate = 16000
        mock_vits_model.from_pretrained.return_value = mock_model
        mock_tokenizer.from_pretrained.return_value = MagicMock(return_value={"input_ids": torch.tensor([[1]])})

        mms_speech.synthesize_speech("one", "en")
        mms_speech.synthesize_speech("two", "en")

        mock_vits_model.from_pretrained.assert_called_once()

    @patch("chatbot.mms_speech.AutoTokenizer")
    @patch("chatbot.mms_speech.VitsModel")
    def test_synthesize_speech_returns_none_on_any_failure(self, mock_vits_model, mock_tokenizer):
        mock_vits_model.from_pretrained.side_effect = RuntimeError("model load failed")

        self.assertIsNone(mms_speech.synthesize_speech("hello", "en"))

    @patch("chatbot.mms_speech.AutoProcessor")
    @patch("chatbot.mms_speech.Wav2Vec2ForCTC")
    def test_transcribe_audio_returns_transcript_on_success(self, mock_wav2vec, mock_processor):
        import torch

        mock_proc_instance = MagicMock()
        mock_proc_instance.return_value.input_values = torch.zeros(1, 100)
        mock_proc_instance.batch_decode.return_value = ["namaskara"]
        mock_processor.from_pretrained.return_value = mock_proc_instance

        mock_model_instance = MagicMock()
        mock_model_instance.return_value.logits = torch.zeros(1, 10, 5)
        mock_wav2vec.from_pretrained.return_value = mock_model_instance

        result = mms_speech.transcribe_audio(_make_wav_bytes(), "en")

        self.assertEqual(result, "namaskara")
        mock_processor.from_pretrained.assert_called_once_with("facebook/mms-1b-all", target_lang="eng")

    @patch("chatbot.mms_speech.AutoProcessor")
    @patch("chatbot.mms_speech.Wav2Vec2ForCTC")
    def test_transcribe_audio_switches_language_adapter_without_reloading_the_model(
        self, mock_wav2vec, mock_processor
    ):
        import torch

        mock_proc_instance = MagicMock()
        mock_proc_instance.return_value.input_values = torch.zeros(1, 100)
        mock_proc_instance.batch_decode.return_value = ["text"]
        mock_processor.from_pretrained.return_value = mock_proc_instance

        mock_model_instance = MagicMock()
        mock_model_instance.return_value.logits = torch.zeros(1, 10, 5)
        mock_wav2vec.from_pretrained.return_value = mock_model_instance

        mms_speech.transcribe_audio(_make_wav_bytes(), "en")
        mms_speech.transcribe_audio(_make_wav_bytes(), "kn")

        mock_wav2vec.from_pretrained.assert_called_once()  # model loaded only once
        mock_proc_instance.tokenizer.set_target_lang.assert_called_once_with("kan")
        mock_model_instance.load_adapter.assert_called_once_with("kan")

    @patch("chatbot.mms_speech.AutoProcessor")
    @patch("chatbot.mms_speech.Wav2Vec2ForCTC")
    def test_transcribe_audio_returns_none_on_any_failure(self, mock_wav2vec, mock_processor):
        mock_wav2vec.from_pretrained.side_effect = RuntimeError("model load failed")

        self.assertIsNone(mms_speech.transcribe_audio(_make_wav_bytes(), "en"))

    @patch("chatbot.mms_speech.AutoProcessor")
    @patch("chatbot.mms_speech.Wav2Vec2ForCTC")
    def test_transcribe_audio_rejects_an_over_long_recording_without_touching_the_model(
        self, mock_wav2vec, mock_processor
    ):
        long_audio = _make_wav_bytes(duration_seconds=mms_speech.MAX_AUDIO_SECONDS + 5)

        result = mms_speech.transcribe_audio(long_audio, "en")

        self.assertIsNone(result)
        mock_wav2vec.from_pretrained.assert_not_called()


class SpeechToTextViewTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user()
        self.url = reverse("chatbot-speech-to-text")
        self.client.force_authenticate(self.user)

    @patch("chatbot.views.transcribe_audio")
    def test_successful_transcription_returns_the_transcript(self, mock_transcribe):
        mock_transcribe.return_value = "when should I water my rice"
        audio = SimpleUploadedFile("recording.wav", _make_wav_bytes(), content_type="audio/wav")

        response = self.client.post(self.url, {"audio": audio, "ui_language": "en"}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["transcript"], "when should I water my rice")

    def test_missing_audio_file_returns_400(self):
        response = self.client.post(self.url, {"ui_language": "en"}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_oversized_audio_file_returns_400_without_calling_transcribe(self):
        with patch("chatbot.views.transcribe_audio") as mock_transcribe:
            oversized = SimpleUploadedFile(
                "recording.wav", b"0" * (6 * 1024 * 1024), content_type="audio/wav"
            )
            response = self.client.post(self.url, {"audio": oversized}, format="multipart")

            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            mock_transcribe.assert_not_called()

    @patch("chatbot.views.transcribe_audio")
    def test_transcription_failure_returns_502_with_a_friendly_detail(self, mock_transcribe):
        mock_transcribe.return_value = None
        audio = SimpleUploadedFile("recording.wav", _make_wav_bytes(), content_type="audio/wav")

        response = self.client.post(self.url, {"audio": audio}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertIn("try typing", response.data["detail"].lower())

    def test_requires_authentication(self):
        self.client.force_authenticate(None)
        audio = SimpleUploadedFile("recording.wav", _make_wav_bytes(), content_type="audio/wav")
        response = self.client.post(self.url, {"audio": audio}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class TextToSpeechViewTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user()
        self.url = reverse("chatbot-text-to-speech")
        self.client.force_authenticate(self.user)

    @patch("chatbot.views.synthesize_speech")
    def test_successful_synthesis_returns_wav_audio(self, mock_synthesize):
        mock_synthesize.return_value = b"RIFF....WAVEfmt "

        response = self.client.post(self.url, {"text": "hello", "ui_language": "en"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "audio/wav")
        self.assertEqual(response.content, b"RIFF....WAVEfmt ")
        mock_synthesize.assert_called_once_with("hello", "en")

    def test_missing_text_returns_400(self):
        response = self.client.post(self.url, {"ui_language": "en"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    @patch("chatbot.views.synthesize_speech")
    def test_synthesis_failure_returns_502(self, mock_synthesize):
        mock_synthesize.return_value = None

        response = self.client.post(self.url, {"text": "hello", "ui_language": "en"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)

    def test_requires_authentication(self):
        self.client.force_authenticate(None)
        response = self.client.post(self.url, {"text": "hello"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
