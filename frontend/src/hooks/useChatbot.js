import { useState, useRef, useEffect, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { sendChatMessage, transcribeAudio, synthesizeSpeech } from "../api/chatbot";
import { isAudioRecordingSupported, startRecording } from "../utils/audioRecorder";

let nextId = 1;

// Voice I/O now goes through the self-hosted MMS speech models
// (backend/chatbot/mms_speech.py) instead of the browser's own
// SpeechRecognition/speechSynthesis -- this works identically on every
// browser/device (Safari and Firefox included, not just Chromium), with
// real Kannada support rather than whatever the farmer's OS happens to
// ship. The backend takes this app's own "en"/"kn"/"hi" codes directly
// and maps them to the MMS models' own language codes itself, so the
// frontend no longer needs a BCP-47 language map of its own.
//
// Extracted verbatim from ChatbotPage.jsx as part of the frontend
// structure cleanup (Sub-project 1); see FRONTEND_REFACTOR_IMPLEMENTATION_PLAN.md
// Task 6. Review Focus item 3: the mic (audioRecorder) and speaker
// (synthesizeSpeech/Audio) logic, the mute-stops-audio behavior, and the
// unmount-cleanup effect all stay together in this one hook -- they are
// NOT split into separate chat-state vs. voice-I/O hooks, since the
// cleanup effect below touches both.
export function useChatbot() {
  const { t, i18n } = useTranslation();
  // The greeting is kept out of state and translated with the current
  // language, not frozen at mount: on a page load the profile's language is
  // applied just after the chat mounts, and a frozen greeting stayed in
  // English for a farmer using the app in Kannada. Memoised so the effects
  // below that watch `messages` only run when the chat actually changes.
  const [conversation, setMessages] = useState([]);
  const messages = useMemo(
    () => [{ id: 0, sender: "bot", text: t("chatbot.greeting") }, ...conversation],
    [conversation, t]
  );
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [isListening, setIsListening] = useState(false);
  // "transcribing" while the recording is with the server, "error" when it
  // came back with nothing usable -- shown on the page instead of failing
  // silently, so a slow server isn't mistaken for a broken mic.
  const [voiceStatus, setVoiceStatus] = useState("idle");
  const [voiceOutputOn, setVoiceOutputOn] = useState(true);
  const bottomRef = useRef(null);
  // Seeds with the initial greeting's count (1) so that greeting is never
  // spoken on mount -- only messages appended after mount count as "new".
  const spokenCountRef = useRef(messages.length);
  // Holds the in-progress recording handle (see utils/audioRecorder.js),
  // so a farmer navigating away mid-recording still releases the mic.
  const recordingRef = useRef(null);
  // Holds the Audio instance currently playing a spoken reply, so the
  // next reply (or muting, or unmounting) can stop it first.
  const currentAudioRef = useRef(null);

  const micSupported = isAudioRecordingSupported();

  const handleMicClick = async () => {
    if (isListening) {
      setIsListening(false);
      const recording = recordingRef.current;
      recordingRef.current = null;
      if (!recording) return;
      setVoiceStatus("transcribing");
      try {
        const audioBlob = recording.stop();
        const transcript = await transcribeAudio(audioBlob, i18n.language);
        // Fills the text input only -- never auto-sends, so the farmer
        // can review or edit the transcript before sending, same control
        // they have when typing.
        if (transcript && transcript.trim()) {
          setInput(transcript.trim());
          setVoiceStatus("idle");
        } else {
          setVoiceStatus("error");
        }
      } catch {
        // Network error, timeout, or the backend couldn't understand the
        // recording -- the farmer can always type instead.
        setVoiceStatus("error");
      }
      return;
    }

    setVoiceStatus("idle");
    try {
      recordingRef.current = await startRecording();
      setIsListening(true);
    } catch {
      // getUserMedia rejected (e.g. permission denied) -- stay idle.
      setIsListening(false);
    }
  };

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "nearest" });
  }, [messages]);

  useEffect(() => {
    const last = messages[messages.length - 1];
    const isNewBotMessage = messages.length > spokenCountRef.current && last.sender === "bot";
    spokenCountRef.current = messages.length;
    if (!isNewBotMessage || !voiceOutputOn) return;

    let cancelled = false;
    (async () => {
      try {
        const audioBlob = await synthesizeSpeech(last.text, i18n.language);
        if (cancelled) return;
        currentAudioRef.current?.pause();
        const url = URL.createObjectURL(audioBlob);
        const audio = new Audio(url);
        audio.onended = () => URL.revokeObjectURL(url);
        currentAudioRef.current = audio;
        audio.play();
      } catch {
        // Synthesis failed -- the reply is already shown as text above,
        // so the chat itself is unaffected; it just isn't read aloud.
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [messages, voiceOutputOn]);

  // Turning voice off should stop whatever is already being read aloud
  // right now, not just suppress future replies.
  useEffect(() => {
    if (!voiceOutputOn) currentAudioRef.current?.pause();
  }, [voiceOutputOn]);

  // Stops any audio still playing, and releases an in-progress recording,
  // when the farmer navigates away -- without this, a reply would keep
  // being read aloud after leaving the page, and an open mic would keep
  // capturing audio.
  useEffect(() => {
    return () => {
      currentAudioRef.current?.pause();
      recordingRef.current?.stop();
    };
  }, []);

  const handleSubmit = async (e) => {
    e.preventDefault();
    const text = input.trim();
    if (!text || sending) return;

    // Built from `messages` as it stands before this submission's own
    // setMessages call below appends the new user bubble -- that keeps
    // the just-typed message out of `history`, so it's never duplicated
    // between this array and the separate `text` argument.
    const history = messages.slice(-10).map(({ sender, text: msgText }) => ({ sender, text: msgText }));

    setMessages((prev) => [...prev, { id: nextId++, sender: "user", text }]);
    setInput("");
    setSending(true);

    try {
      const data = await sendChatMessage(text, history, i18n.language);
      setMessages((prev) => [...prev, { id: nextId++, sender: "bot", text: data.reply }]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          id: nextId++,
          sender: "bot",
          text: t("chatbot.connectionError"),
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  return {
    messages,
    input,
    setInput,
    sending,
    isListening,
    voiceStatus,
    voiceOutputOn,
    setVoiceOutputOn,
    bottomRef,
    micSupported,
    handleMicClick,
    handleSubmit,
  };
}
