import api from "./axios";

export async function sendChatMessage(message, history = [], uiLanguage = "en") {
  const { data } = await api.post("chatbot/message/", { message, history, ui_language: uiLanguage });
  return data;
}

// Voice input -- uploads a recorded WAV clip (see
// frontend/src/utils/audioRecorder.js) to the self-hosted MMS
// speech-to-text endpoint and returns the transcript text.
export async function transcribeAudio(audioBlob, uiLanguage = "en") {
  const formData = new FormData();
  formData.append("audio", audioBlob, "recording.wav");
  formData.append("ui_language", uiLanguage);
  const { data } = await api.post("chatbot/speech-to-text/", formData, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data.transcript;
}

// Voice output -- sends reply text to the self-hosted MMS text-to-speech
// endpoint and returns the spoken audio as a Blob, ready to play.
export async function synthesizeSpeech(text, uiLanguage = "en") {
  const { data } = await api.post(
    "chatbot/text-to-speech/",
    { text, ui_language: uiLanguage },
    { responseType: "blob" }
  );
  return data;
}
