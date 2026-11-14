// Records microphone audio and encodes it as 16-bit PCM mono WAV at
// EXPECTED_SAMPLE_RATE, matching exactly what the backend's MMS speech
// models expect (backend/chatbot/mms_speech.py's EXPECTED_SAMPLE_RATE) --
// no server-side resampling or format conversion, so no ffmpeg or any
// other system dependency is needed anywhere in this app.
//
// Deliberately NOT using MediaRecorder: its output codec (webm/opus on
// Chrome/Firefox, mp4/aac on Safari) varies by browser and would need a
// server-side decoder (ffmpeg or similar) to turn into the raw waveform
// the ASR model needs. Capturing raw PCM via the Web Audio API and
// encoding WAV ourselves means every browser produces the exact same
// simple, self-contained format -- no new npm dependency either.
export const EXPECTED_SAMPLE_RATE = 16000;
const MAX_RECORDING_SECONDS = 25;

export function isAudioRecordingSupported() {
  return Boolean(
    navigator.mediaDevices?.getUserMedia &&
    (window.AudioContext || window.webkitAudioContext)
  );
}

// Starts capturing microphone audio immediately and resolves once capture
// has actually started (i.e. after the permission prompt is accepted).
// Returns a handle whose stop() ends capture and resolves to a WAV Blob.
export async function startRecording() {
  const AudioContextCtor = window.AudioContext || window.webkitAudioContext;
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const context = new AudioContextCtor();
  const source = context.createMediaStreamSource(stream);
  // 4096-sample buffer, mono in, mono out -- these channel-count
  // arguments don't resample anything, they just fix how many channels
  // this node's input/output buffers have.
  const processor = context.createScriptProcessor(4096, 1, 1);
  const chunks = [];

  processor.onaudioprocess = (event) => {
    // Float32Array.from() copies the data -- Web Audio reuses the same
    // underlying buffer for the next callback, so without copying every
    // chunk in `chunks` would end up pointing at the same, final buffer.
    chunks.push(Float32Array.from(event.inputBuffer.getChannelData(0)));
  };

  source.connect(processor);
  processor.connect(context.destination);

  const autoStopTimer = setTimeout(() => {
    // A farmer who forgets to tap "stop" shouldn't record forever -- this
    // just stops capturing further audio; stop() below still has to be
    // called separately (e.g. by the farmer tapping the mic button again)
    // to actually get the encoded blob back and release the microphone.
    processor.onaudioprocess = null;
  }, MAX_RECORDING_SECONDS * 1000);

  return {
    stop() {
      clearTimeout(autoStopTimer);
      processor.disconnect();
      source.disconnect();
      stream.getTracks().forEach((track) => track.stop());
      const nativeSampleRate = context.sampleRate;
      context.close();
      const merged = mergeChunks(chunks);
      const resampled = downsampleTo16kHz(merged, nativeSampleRate);
      return encodeWav(resampled, EXPECTED_SAMPLE_RATE);
    },
  };
}

export function mergeChunks(chunks) {
  const length = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
  const merged = new Float32Array(length);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.length;
  }
  return merged;
}

// Linear-interpolation downsample -- not broadcast-quality, but more than
// enough for speech recognition, and avoids needing any audio library.
export function downsampleTo16kHz(samples, nativeSampleRate) {
  if (nativeSampleRate === EXPECTED_SAMPLE_RATE) return samples;
  const ratio = nativeSampleRate / EXPECTED_SAMPLE_RATE;
  const outputLength = Math.floor(samples.length / ratio);
  const output = new Float32Array(outputLength);
  for (let i = 0; i < outputLength; i++) {
    const sourceIndex = i * ratio;
    const indexBefore = Math.floor(sourceIndex);
    const indexAfter = Math.min(indexBefore + 1, samples.length - 1);
    const fraction = sourceIndex - indexBefore;
    output[i] = samples[indexBefore] + (samples[indexAfter] - samples[indexBefore]) * fraction;
  }
  return output;
}

// Encodes mono Float32 PCM samples as a 16-bit PCM WAV Blob -- the
// standard 44-byte WAV header format, built by hand since there's no
// built-in browser API for it.
export function encodeWav(samples, sampleRate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);

  writeString(view, 0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeString(view, 8, "WAVE");
  writeString(view, 12, "fmt ");
  view.setUint32(16, 16, true); // fmt chunk length
  view.setUint16(20, 1, true); // PCM format
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true); // byte rate
  view.setUint16(32, 2, true); // block align
  view.setUint16(34, 16, true); // bits per sample
  writeString(view, 36, "data");
  view.setUint32(40, samples.length * 2, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i++, offset += 2) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
  }

  return new Blob([buffer], { type: "audio/wav" });
}

function writeString(view, offset, text) {
  for (let i = 0; i < text.length; i++) {
    view.setUint8(offset + i, text.charCodeAt(i));
  }
}
