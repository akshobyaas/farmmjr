import api from "./axios";

export async function sendChatMessage(message, history = [], uiLanguage = "en") {
  const { data } = await api.post("chatbot/message/", { message, history, ui_language: uiLanguage });
  return data;
}

// The shared axios instance gives up after 8s, but the self-hosted MMS
// models (backend/chatbot/mms_speech.py) run on the server's CPU: a short
// clip takes ~8s to transcribe once loaded, the weights take ~40s to load
// after every server restart, and the very first use downloads ~4GB from
// Hugging Face. Two minutes covers a cold start without making a truly
// dead backend hang forever.
export const VOICE_TIMEOUT_MS = 120000;

// Voice input -- uploads a recorded WAV clip (see
// frontend/src/utils/audioRecorder.js) to the self-hosted MMS
// speech-to-text endpoint and returns the transcript text.
export async function transcribeAudio(audioBlob, uiLanguage = "en") {
  const formData = new FormData();
  formData.append("audio", audioBlob, "recording.wav");
  formData.append("ui_language", uiLanguage);
  const { data } = await api.post("chatbot/speech-to-text/", formData, {
    headers: { "Content-Type": "multipart/form-data" },
    timeout: VOICE_TIMEOUT_MS,
  });
  return data.transcript;
}

// Voice output -- sends reply text to the self-hosted MMS text-to-speech
// endpoint and returns the spoken audio as a Blob, ready to play.
export async function synthesizeSpeech(text, uiLanguage = "en") {
  const { data } = await api.post(
    "chatbot/text-to-speech/",
    { text, ui_language: uiLanguage },
    { responseType: "blob", timeout: VOICE_TIMEOUT_MS }
  );
  return data;
}
