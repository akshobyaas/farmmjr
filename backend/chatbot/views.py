from django.http import HttpResponse
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from .gemini_chat import generate_chat_reply, MAX_HISTORY_TURNS
from .matcher import sanitize_message, match_intent
from .mms_speech import synthesize_speech, transcribe_audio
from .serializers import ChatMessageSerializer, SpeechToTextSerializer, TextToSpeechSerializer
from .throttles import ChatRateThrottle

# ~25s of 16kHz 16-bit mono WAV is about 800KB -- this gives generous
# headroom above that for container/header overhead while still rejecting
# an absurdly large upload before it ever reaches the ASR model.
MAX_AUDIO_UPLOAD_BYTES = 5 * 1024 * 1024


class ChatMessageView(APIView):
    """
    Kannada Voice Assistant -- takes a farmer's free-text message (plus
    their conversation history and active UI language) and tries a
    Gemini-backed conversational reply first (generate_chat_reply,
    chatbot/gemini_chat.py). Any failure there (blank key, network error,
    bad response -- generate_chat_reply never raises) falls through to the
    original Phase 16 keyword-matching behavior against FAQ_ENTRIES in
    faq.py, including its own fallback ("I'm not sure — would you like to
    ask our expert instead?") that bridges into the Advisory feature.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ChatRateThrottle]

    def post(self, request):
        serializer = ChatMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        message = sanitize_message(serializer.validated_data["message"])
        if not message:
            return Response(
                {"detail": "Please type a message."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        history = serializer.validated_data["history"][-MAX_HISTORY_TURNS:]
        ui_language = serializer.validated_data["ui_language"]

        ai_reply = generate_chat_reply(message, history, ui_language)
        if ai_reply is not None:
            return Response(
                {"reply": ai_reply, "recognized": True, "intent": None, "source": "ai"},
                status=status.HTTP_200_OK,
            )

        reply, intent, recognized = match_intent(message)
        return Response(
            {"reply": reply, "recognized": recognized, "intent": intent, "source": "faq"},
            status=status.HTTP_200_OK,
        )


class SpeechToTextView(APIView):
    """
    Voice input for the chatbot, via the self-hosted MMS speech-to-text
    model (chatbot/mms_speech.py) -- replaces the browser's own
    SpeechRecognition so this works the same on every browser/device,
    not just Chromium, and with real Kannada support rather than
    whatever (if anything) the farmer's OS happens to ship. A
    transcription failure degrades to a 502 with a plain message; the
    farmer can always just type instead, same fail-soft principle as the
    chat endpoint's Gemini-to-FAQ fallback above.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ChatRateThrottle]

    def post(self, request):
        serializer = SpeechToTextSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        audio_file = request.FILES.get("audio")
        if not audio_file:
            return Response({"detail": "No audio file was uploaded."}, status=status.HTTP_400_BAD_REQUEST)
        if audio_file.size > MAX_AUDIO_UPLOAD_BYTES:
            return Response({"detail": "Recording is too long."}, status=status.HTTP_400_BAD_REQUEST)

        transcript = transcribe_audio(audio_file.read(), serializer.validated_data["ui_language"])
        if transcript is None:
            return Response(
                {"detail": "Could not understand the recording. Please try typing instead."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response({"transcript": transcript}, status=status.HTTP_200_OK)


class TextToSpeechView(APIView):
    """
    Voice output for the chatbot, via the self-hosted MMS text-to-speech
    model -- replaces the browser's speechSynthesis so a bot reply is
    read aloud identically everywhere. A synthesis failure just means
    this one reply isn't spoken; the text reply was already returned by
    ChatMessageView regardless, so the chat itself never breaks.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ChatRateThrottle]

    def post(self, request):
        serializer = TextToSpeechSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        audio_bytes = synthesize_speech(
            serializer.validated_data["text"], serializer.validated_data["ui_language"]
        )
        if audio_bytes is None:
            return Response(
                {"detail": "Could not generate speech for this reply."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return HttpResponse(audio_bytes, content_type="audio/wav")
