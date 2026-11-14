from rest_framework import serializers
from .matcher import MAX_MESSAGE_LENGTH


class ChatMessageSerializer(serializers.Serializer):
    message = serializers.CharField(
        max_length=MAX_MESSAGE_LENGTH,
        allow_blank=False,
        trim_whitespace=True,
    )
    # Kannada Voice Assistant -- both optional so an older cached frontend
    # bundle that doesn't send them yet still works. `history` entries are
    # loosely-typed dicts; a malformed one is dropped in
    # chatbot.gemini_chat._history_to_contents rather than rejected here,
    # so one bad entry never blocks the farmer's next message.
    history = serializers.ListField(child=serializers.DictField(), required=False, default=list)
    ui_language = serializers.ChoiceField(choices=["en", "kn", "hi"], required=False, default="en")


class SpeechToTextSerializer(serializers.Serializer):
    # The audio itself comes from request.FILES, not from this serializer
    # -- the view needs to distinguish "no file at all" from "file too
    # large" with different responses, so that validation lives there
    # rather than being split across the serializer and the view.
    ui_language = serializers.ChoiceField(choices=["en", "kn", "hi"], required=False, default="en")


class TextToSpeechSerializer(serializers.Serializer):
    text = serializers.CharField(
        max_length=MAX_MESSAGE_LENGTH,
        allow_blank=False,
        trim_whitespace=True,
    )
    ui_language = serializers.ChoiceField(choices=["en", "kn", "hi"], required=False, default="en")
