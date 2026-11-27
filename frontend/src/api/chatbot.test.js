import { describe, it, expect, vi, beforeEach } from "vitest";
import api from "./axios";
import { synthesizeSpeech, transcribeAudio } from "./chatbot";

vi.mock("./axios", () => ({
  default: { post: vi.fn() },
}));

// Real-world bug (seen live in the backend log): the shared axios instance
// gives up after 8 seconds, but the self-hosted MMS speech models need far
// longer -- ~8s to transcribe a short clip on a laptop CPU once loaded,
// ~40s to load the weights after every server restart, and minutes on the
// very first use while Hugging Face downloads the ~4GB model. Voice calls
// were being abandoned silently while the backend was still working.
describe("chatbot voice API helpers", () => {
  beforeEach(() => vi.clearAllMocks());

  it("transcribeAudio waits well beyond the 8s default", async () => {
    api.post.mockResolvedValue({ data: { transcript: "namaskara" } });
    const result = await transcribeAudio(new Blob(["wav"]), "kn");
    expect(result).toBe("namaskara");
    const [url, , config] = api.post.mock.calls[0];
    expect(url).toBe("chatbot/speech-to-text/");
    expect(config.timeout).toBeGreaterThanOrEqual(90000);
  });

  it("synthesizeSpeech waits well beyond the 8s default", async () => {
    api.post.mockResolvedValue({ data: new Blob(["audio"]) });
    await synthesizeSpeech("hello", "en");
    const [url, , config] = api.post.mock.calls[0];
    expect(url).toBe("chatbot/text-to-speech/");
    expect(config.timeout).toBeGreaterThanOrEqual(90000);
    expect(config.responseType).toBe("blob");
  });
});
