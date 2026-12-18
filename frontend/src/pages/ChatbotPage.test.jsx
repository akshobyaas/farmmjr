import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, act, fireEvent, cleanup } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import ChatbotPage from "./ChatbotPage";
import * as chatbotApi from "../api/chatbot";
import * as audioRecorder from "../utils/audioRecorder";
import i18n from "../i18n";

vi.mock("../api/chatbot");
vi.mock("../utils/audioRecorder");

// jsdom doesn't implement scrollIntoView -- stub it like ScanUploadPage.test.jsx
// stubs URL.createObjectURL for a browser API jsdom lacks.
beforeEach(() => {
  vi.clearAllMocks();
  Element.prototype.scrollIntoView = vi.fn();
});

async function sendMessage(text) {
  await userEvent.type(screen.getByPlaceholderText(/type your question/i), text);
  await userEvent.click(screen.getByRole("button", { name: /send/i }));
}

describe("ChatbotPage", () => {
  it("shows an initial greeting from the bot", () => {
    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    expect(screen.getByText(/hi! ask me about scanning crops/i)).toBeInTheDocument();
  });

  it("re-translates the greeting when the language changes after the chat opened", async () => {
    // On a page load the saved profile language (e.g. Kannada) is applied
    // a moment after the chat has mounted; the greeting must follow it.
    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    try {
      await act(() => i18n.changeLanguage("kn"));
      expect(screen.getByText(i18n.t("chatbot.greeting", { lng: "kn" }))).toBeInTheDocument();
      expect(screen.queryByText(/hi! ask me about scanning crops/i)).not.toBeInTheDocument();
    } finally {
      await act(() => i18n.changeLanguage("en"));
    }
  });

  it("sends a recognized message and shows the bot's matched reply", async () => {
    chatbotApi.sendChatMessage.mockResolvedValue({
      reply: "To check a crop for disease: go to 'Scan a Crop' from the dashboard...",
      recognized: true,
      intent: "scan_help",
    });

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await sendMessage("how do I scan my crop");

    expect(screen.getByText("how do I scan my crop")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText(/go to 'scan a crop'/i)).toBeInTheDocument();
    });
    expect(chatbotApi.sendChatMessage).toHaveBeenCalledWith(
      "how do I scan my crop",
      [{ sender: "bot", text: i18n.t("chatbot.greeting") }],
      i18n.language
    );
  });

  it("sends prior conversation history and the active UI language with each message", async () => {
    chatbotApi.sendChatMessage.mockResolvedValue({
      reply: "Here's some advice.",
      recognized: true,
      intent: null,
      source: "ai",
    });

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await sendMessage("hello");
    await waitFor(() => expect(chatbotApi.sendChatMessage).toHaveBeenCalledTimes(1));
    expect(chatbotApi.sendChatMessage).toHaveBeenCalledWith(
      "hello",
      [{ sender: "bot", text: i18n.t("chatbot.greeting") }],
      i18n.language
    );

    await sendMessage("thanks");
    await waitFor(() => expect(chatbotApi.sendChatMessage).toHaveBeenCalledTimes(2));
    expect(chatbotApi.sendChatMessage).toHaveBeenLastCalledWith(
      "thanks",
      [
        { sender: "bot", text: i18n.t("chatbot.greeting") },
        { sender: "user", text: "hello" },
        { sender: "bot", text: "Here's some advice." },
      ],
      i18n.language
    );
  });

  it("shows the graceful fallback reply for an unrecognized/gibberish message", async () => {
    chatbotApi.sendChatMessage.mockResolvedValue({
      reply: "I'm not sure — would you like to ask our expert instead?",
      recognized: false,
      intent: null,
    });

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await sendMessage("asdkjhaskjdhqwepoiqwe");

    await waitFor(() => {
      expect(screen.getByText(/ask our expert instead/i)).toBeInTheDocument();
    });
  });

  it("treats SQL-like or script-tag input as plain text, not something that breaks the UI", async () => {
    chatbotApi.sendChatMessage.mockResolvedValue({
      reply: "I'm not sure — would you like to ask our expert instead?",
      recognized: false,
      intent: null,
    });

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await sendMessage("<script>alert(1)</script>");

    // Rendered as literal text (React escapes it), not executed -- no
    // matching script element ever appears in the DOM.
    expect(screen.getByText("<script>alert(1)</script>")).toBeInTheDocument();
    expect(document.querySelector("script[data-injected]")).not.toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText(/ask our expert instead/i)).toBeInTheDocument();
    });
  });

  it("shows a plain-language error and does not crash on a network failure", async () => {
    chatbotApi.sendChatMessage.mockRejectedValue(new Error("Network Error"));

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await sendMessage("hello");

    await waitFor(() => {
      expect(screen.getByText(/could not reach the server/i)).toBeInTheDocument();
    });
  });

  it("disables sending an empty or whitespace-only message", async () => {
    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    expect(screen.getByRole("button", { name: /send/i })).toBeDisabled();

    await userEvent.type(screen.getByPlaceholderText(/type your question/i), "   ");
    expect(screen.getByRole("button", { name: /send/i })).toBeDisabled();
    expect(chatbotApi.sendChatMessage).not.toHaveBeenCalled();
  });
});

describe("ChatbotPage voice input", () => {
  afterEach(() => {
    cleanup();
  });

  it("does not render a microphone button when audio recording is unsupported", () => {
    audioRecorder.isAudioRecordingSupported.mockReturnValue(false);

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );
    expect(screen.queryByLabelText(/start voice input/i)).not.toBeInTheDocument();
  });

  it("records, transcribes on stop, and fills the input without auto-sending", async () => {
    audioRecorder.isAudioRecordingSupported.mockReturnValue(true);
    const stop = vi.fn().mockReturnValue(new Blob(["fake-wav"], { type: "audio/wav" }));
    audioRecorder.startRecording.mockResolvedValue({ stop });
    chatbotApi.transcribeAudio.mockResolvedValue("how is my rice crop");

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    // First tap starts recording.
    await userEvent.click(screen.getByLabelText(/start voice input/i));
    expect(audioRecorder.startRecording).toHaveBeenCalled();
    expect(screen.getByLabelText(/listening/i)).toBeInTheDocument();

    // Second tap stops it, sends the recorded blob for transcription, and
    // fills the input -- but never auto-sends it.
    await userEvent.click(screen.getByLabelText(/listening/i));
    expect(stop).toHaveBeenCalled();
    await waitFor(() => {
      expect(screen.getByPlaceholderText(/type your question/i)).toHaveValue("how is my rice crop");
    });
    expect(chatbotApi.sendChatMessage).not.toHaveBeenCalled();
    expect(screen.getByLabelText(/start voice input/i)).toBeInTheDocument();
  });

  it("stays idle when the microphone permission is denied", async () => {
    audioRecorder.isAudioRecordingSupported.mockReturnValue(true);
    audioRecorder.startRecording.mockRejectedValue(new Error("Permission denied"));

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await userEvent.click(screen.getByLabelText(/start voice input/i));
    await waitFor(() => {
      expect(screen.getByLabelText(/start voice input/i)).toBeInTheDocument();
    });
    expect(screen.queryByLabelText(/listening/i)).not.toBeInTheDocument();
  });

  it("resets to idle without filling the input when transcription fails", async () => {
    audioRecorder.isAudioRecordingSupported.mockReturnValue(true);
    const stop = vi.fn().mockReturnValue(new Blob(["fake-wav"], { type: "audio/wav" }));
    audioRecorder.startRecording.mockResolvedValue({ stop });
    chatbotApi.transcribeAudio.mockRejectedValue(new Error("Network Error"));

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await userEvent.click(screen.getByLabelText(/start voice input/i));
    await userEvent.click(screen.getByLabelText(/listening/i));

    await waitFor(() => {
      expect(screen.getByLabelText(/start voice input/i)).toBeInTheDocument();
    });
    expect(screen.getByPlaceholderText(/type your question/i)).toHaveValue("");
    // The failure is shown, not swallowed -- before, the farmer saw nothing
    // and could not tell "still working" from "broken".
    expect(screen.getByRole("alert")).toHaveTextContent(/couldn.t understand/i);
  });

  it("shows that it is transcribing, and blocks the mic until it finishes", async () => {
    audioRecorder.isAudioRecordingSupported.mockReturnValue(true);
    const stop = vi.fn().mockReturnValue(new Blob(["fake-wav"], { type: "audio/wav" }));
    audioRecorder.startRecording.mockResolvedValue({ stop });
    let finish;
    chatbotApi.transcribeAudio.mockReturnValue(new Promise((resolve) => { finish = resolve; }));

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await userEvent.click(screen.getByLabelText(/start voice input/i));
    await userEvent.click(screen.getByLabelText(/listening/i));

    expect(await screen.findByRole("status")).toHaveTextContent(/transcribing/i);
    expect(screen.getByLabelText(/start voice input/i)).toBeDisabled();

    finish("ಏನ್ ಸಮಾಚಾರ");
    await waitFor(() => {
      expect(screen.getByPlaceholderText(/type your question/i)).toHaveValue("ಏನ್ ಸಮಾಚಾರ");
    });
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.getByLabelText(/start voice input/i)).not.toBeDisabled();
  });

  it("says so when nothing could be heard in the recording", async () => {
    audioRecorder.isAudioRecordingSupported.mockReturnValue(true);
    const stop = vi.fn().mockReturnValue(new Blob(["fake-wav"], { type: "audio/wav" }));
    audioRecorder.startRecording.mockResolvedValue({ stop });
    chatbotApi.transcribeAudio.mockResolvedValue("");

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await userEvent.click(screen.getByLabelText(/start voice input/i));
    await userEvent.click(screen.getByLabelText(/listening/i));

    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn.t understand/i);
  });

  it("clears the error once the farmer tries the mic again", async () => {
    audioRecorder.isAudioRecordingSupported.mockReturnValue(true);
    const stop = vi.fn().mockReturnValue(new Blob(["fake-wav"], { type: "audio/wav" }));
    audioRecorder.startRecording.mockResolvedValue({ stop });
    chatbotApi.transcribeAudio.mockRejectedValue(new Error("timeout"));

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await userEvent.click(screen.getByLabelText(/start voice input/i));
    await userEvent.click(screen.getByLabelText(/listening/i));
    await screen.findByRole("alert");

    await userEvent.click(screen.getByLabelText(/start voice input/i));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("ChatbotPage voice output", () => {
  function stubAudioPlayback() {
    const instances = [];
    window.Audio = vi.fn().mockImplementation(function () {
      const instance = { play: vi.fn(), pause: vi.fn(), onended: null };
      instances.push(instance);
      return instance;
    });
    window.URL.createObjectURL = vi.fn().mockReturnValue("blob:fake-url");
    window.URL.revokeObjectURL = vi.fn();
    return instances;
  }

  beforeEach(() => {
    audioRecorder.isAudioRecordingSupported.mockReturnValue(false);
  });

  afterEach(() => {
    cleanup();
    delete window.Audio;
  });

  it("always shows the speaker toggle (no feature detection needed for server-side playback)", () => {
    stubAudioPlayback();
    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );
    expect(screen.getByLabelText(/mute voice replies/i)).toBeInTheDocument();
  });

  it("does not speak the initial greeting on mount", () => {
    const instances = stubAudioPlayback();
    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );
    expect(instances.length).toBe(0);
  });

  it("speaks a new bot reply, in the active language, when voice output is on", async () => {
    const instances = stubAudioPlayback();
    chatbotApi.sendChatMessage.mockResolvedValue({
      reply: "Water early in the morning.",
      recognized: true,
      intent: null,
      source: "ai",
    });
    chatbotApi.synthesizeSpeech.mockResolvedValue(new Blob(["fake-audio"], { type: "audio/wav" }));

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await sendMessage("when should I water?");
    await waitFor(() => {
      expect(chatbotApi.synthesizeSpeech).toHaveBeenCalledWith("Water early in the morning.", i18n.language);
    });
    await waitFor(() => expect(instances.length).toBe(1));
    expect(instances[0].play).toHaveBeenCalled();
  });

  it("pauses any in-progress playback before speaking the next reply", async () => {
    const instances = stubAudioPlayback();
    chatbotApi.synthesizeSpeech.mockResolvedValue(new Blob(["fake-audio"], { type: "audio/wav" }));
    chatbotApi.sendChatMessage
      .mockResolvedValueOnce({ reply: "first", recognized: true, intent: null, source: "ai" })
      .mockResolvedValueOnce({ reply: "second", recognized: true, intent: null, source: "ai" });

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await sendMessage("one");
    await waitFor(() => expect(instances.length).toBe(1));

    await sendMessage("two");
    await waitFor(() => expect(instances.length).toBe(2));
    expect(instances[0].pause).toHaveBeenCalled();
  });

  it("does not synthesize speech for the next reply after voice output is turned off", async () => {
    stubAudioPlayback();
    chatbotApi.sendChatMessage.mockResolvedValue({
      reply: "ok", recognized: true, intent: null, source: "ai",
    });

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await userEvent.click(screen.getByLabelText(/mute voice replies/i));
    expect(screen.getByLabelText(/unmute voice replies/i)).toBeInTheDocument();

    await sendMessage("hello");
    await waitFor(() => expect(chatbotApi.sendChatMessage).toHaveBeenCalled());
    expect(chatbotApi.synthesizeSpeech).not.toHaveBeenCalled();
  });

  it("pauses in-progress playback immediately when voice output is turned off", async () => {
    const instances = stubAudioPlayback();
    chatbotApi.synthesizeSpeech.mockResolvedValue(new Blob(["fake-audio"], { type: "audio/wav" }));
    chatbotApi.sendChatMessage.mockResolvedValue({
      reply: "a long reply being read aloud", recognized: true, intent: null, source: "ai",
    });

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await sendMessage("hello");
    await waitFor(() => expect(instances.length).toBe(1));

    await userEvent.click(screen.getByLabelText(/mute voice replies/i));
    expect(instances[0].pause).toHaveBeenCalled();
  });

  it("speaks the next reply in a newly-switched UI language, not the one active at mount", async () => {
    stubAudioPlayback();
    chatbotApi.synthesizeSpeech.mockResolvedValue(new Blob(["fake-audio"], { type: "audio/wav" }));
    chatbotApi.sendChatMessage.mockResolvedValue({
      reply: "ಬೆಳಿಗ್ಗೆ ನೀರು ಹಾಕಿ.", recognized: true, intent: null, source: "ai",
    });

    render(
      <MemoryRouter>
        <ChatbotPage />
      </MemoryRouter>
    );

    await act(async () => {
      await i18n.changeLanguage("kn");
    });

    const textbox = screen.getByRole("textbox");
    await userEvent.type(textbox, "ಯಾವಾಗ ನೀರು ಹಾಕಬೇಕು?");
    fireEvent.submit(textbox.closest("form"));

    await waitFor(() => {
      expect(chatbotApi.synthesizeSpeech).toHaveBeenCalledWith("ಬೆಳಿಗ್ಗೆ ನೀರು ಹಾಕಿ.", "kn");
    });

    await i18n.changeLanguage("en"); // restore default for later test files
  });
});
