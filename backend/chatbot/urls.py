from django.urls import path
from .views import ChatMessageView, SpeechToTextView, TextToSpeechView

urlpatterns = [
    path('chatbot/message/', ChatMessageView.as_view(), name='chatbot-message'),
    path('chatbot/speech-to-text/', SpeechToTextView.as_view(), name='chatbot-speech-to-text'),
    path('chatbot/text-to-speech/', TextToSpeechView.as_view(), name='chatbot-text-to-speech'),
]
