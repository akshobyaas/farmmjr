import { describe, it, expect, vi, afterEach } from "vitest";
import {
  isAudioRecordingSupported,
  startRecording,
  downsampleTo16kHz,
  encodeWav,
  mergeChunks,
  EXPECTED_SAMPLE_RATE,
} from "./audioRecorder";

describe("downsampleTo16kHz", () => {
  it("returns the input unchanged when already at the target rate", () => {
    const samples = new Float32Array([0.1, 0.2, 0.3]);
    expect(downsampleTo16kHz(samples, 16000)).toBe(samples);
  });

  it("produces roughly half as many samples when halving the rate", () => {
    const samples = new Float32Array(32000).fill(0.5);
    const result = downsampleTo16kHz(samples, 32000);
    expect(result.length).toBe(16000);
  });
});

describe("mergeChunks", () => {
  it("concatenates multiple Float32Array chunks in order", () => {
    const merged = mergeChunks([new Float32Array([1, 2]), new Float32Array([3, 4, 5])]);
    expect(Array.from(merged)).toEqual([1, 2, 3, 4, 5]);
  });
});

describe("encodeWav", () => {
  it("produces a WAV blob with the RIFF/WAVE header and correct byte length", async () => {
    const samples = new Float32Array([0, 0.5, -0.5, 1, -1]);
    const blob = encodeWav(samples, EXPECTED_SAMPLE_RATE);

    expect(blob.type).toBe("audio/wav");
    expect(blob.size).toBe(44 + samples.length * 2);

    const buffer = await blob.arrayBuffer();
    const view = new DataView(buffer);
    const readString = (offset, length) =>
      Array.from({ length }, (_, i) => String.fromCharCode(view.getUint8(offset + i))).join("");
    expect(readString(0, 4)).toBe("RIFF");
    expect(readString(8, 4)).toBe("WAVE");
    expect(view.getUint32(24, true)).toBe(EXPECTED_SAMPLE_RATE);
  });
});

describe("isAudioRecordingSupported", () => {
  afterEach(() => {
    delete navigator.mediaDevices;
    delete window.AudioContext;
  });

  it("is false when getUserMedia is unavailable", () => {
    Object.defineProperty(navigator, "mediaDevices", { value: undefined, configurable: true });
    expect(isAudioRecordingSupported()).toBe(false);
  });

  it("is true when both getUserMedia and AudioContext are available", () => {
    Object.defineProperty(navigator, "mediaDevices", {
      value: { getUserMedia: vi.fn() },
      configurable: true,
    });
    window.AudioContext = vi.fn();
    expect(isAudioRecordingSupported()).toBe(true);
  });
});

describe("startRecording", () => {
  afterEach(() => {
    delete navigator.mediaDevices;
    delete window.AudioContext;
  });

  function stubWebAudio({ sampleRate = 16000 } = {}) {
    const track = { stop: vi.fn() };
    const stream = { getTracks: () => [track] };
    Object.defineProperty(navigator, "mediaDevices", {
      value: { getUserMedia: vi.fn().mockResolvedValue(stream) },
      configurable: true,
    });

    const processor = { onaudioprocess: null, connect: vi.fn(), disconnect: vi.fn() };
    const source = { connect: vi.fn(), disconnect: vi.fn() };
    const context = {
      sampleRate,
      destination: {},
      createMediaStreamSource: vi.fn().mockReturnValue(source),
      createScriptProcessor: vi.fn().mockReturnValue(processor),
      close: vi.fn(),
    };
    window.AudioContext = vi.fn().mockImplementation(function () {
      return context;
    });

    return { processor, track, context };
  }

  it("requests the microphone and starts a script processor", async () => {
    const { processor } = stubWebAudio();
    const handle = await startRecording();

    expect(navigator.mediaDevices.getUserMedia).toHaveBeenCalledWith({ audio: true });
    expect(typeof processor.onaudioprocess).toBe("function");
    expect(typeof handle.stop).toBe("function");
  });

  it("stop() releases the microphone and returns a WAV blob of the captured audio", async () => {
    const { processor, track } = stubWebAudio();
    const handle = await startRecording();

    processor.onaudioprocess({
      inputBuffer: { getChannelData: () => new Float32Array(1600).fill(0.1) },
    });

    const blob = handle.stop();

    expect(track.stop).toHaveBeenCalled();
    expect(blob.type).toBe("audio/wav");
    expect(blob.size).toBeGreaterThan(44);
  });

  it("rejects when the microphone permission is denied", async () => {
    Object.defineProperty(navigator, "mediaDevices", {
      value: { getUserMedia: vi.fn().mockRejectedValue(new Error("Permission denied")) },
      configurable: true,
    });
    window.AudioContext = vi.fn();

    await expect(startRecording()).rejects.toThrow("Permission denied");
  });
});
