import { renderHook, act } from "@testing-library/react";
import { vi, describe, test, expect, beforeEach, afterEach } from "vitest";
import { createElement } from "react";
import { useScanUpload } from "./useScanUpload";
import * as scansApi from "../api/scans";
import { AuthContext } from "../context/AuthContext";

vi.mock("../api/scans");

beforeEach(() => {
  vi.clearAllMocks();
  global.URL.createObjectURL = vi.fn(() => "blob:fake-url");
  global.URL.revokeObjectURL = vi.fn();
});

describe("useScanUpload", () => {
  test("rejects a file over the 5MB preview limit without uploading", () => {
    const { result } = renderHook(() => useScanUpload());
    const big = { size: 6 * 1024 * 1024 };
    act(() => result.current.handleFileChange({ target: { files: [big] } }));
    expect(result.current.file).toBeNull();
    expect(result.current.previewUrl).toBeNull();
    expect(result.current.error).toBeTruthy();
  });

  test("accepts a file within the limit and creates a preview URL", () => {
    const { result } = renderHook(() => useScanUpload());
    const small = { size: 1024 };
    act(() => result.current.handleFileChange({ target: { files: [small] } }));
    expect(result.current.file).toBe(small);
    expect(result.current.previewUrl).toBe("blob:fake-url");
  });

  test("handleSubmit requires a file to be chosen first", async () => {
    const { result } = renderHook(() => useScanUpload());
    await act(async () => {
      await result.current.handleSubmit({ preventDefault: () => {} });
    });
    expect(scansApi.uploadScan).not.toHaveBeenCalled();
    expect(result.current.error).toBeTruthy();
  });

  test("handleSubmit uploads the chosen file and stores the result", async () => {
    scansApi.uploadScan.mockResolvedValue({ message: "ok", scan: { id: 1 } });
    const { result } = renderHook(() => useScanUpload());
    const small = { size: 1024 };
    act(() => result.current.handleFileChange({ target: { files: [small] } }));
    await act(async () => {
      await result.current.handleSubmit({ preventDefault: () => {} });
    });
    expect(scansApi.uploadScan).toHaveBeenCalledWith(small);
    expect(result.current.result).toEqual({ message: "ok", scan: { id: 1 } });
  });

  test("a 401 upload failure surfaces the session-expired message", async () => {
    scansApi.uploadScan.mockRejectedValue({ response: { status: 401 } });
    const { result } = renderHook(() => useScanUpload());
    const small = { size: 1024 };
    act(() => result.current.handleFileChange({ target: { files: [small] } }));
    await act(async () => {
      await result.current.handleSubmit({ preventDefault: () => {} });
    });
    expect(result.current.error).toBe("Your session has expired. Please log in again.");
  });

  test("handleScanAnother resets file, preview, result and error", () => {
    const { result } = renderHook(() => useScanUpload());
    const small = { size: 1024 };
    act(() => result.current.handleFileChange({ target: { files: [small] } }));
    act(() => result.current.handleScanAnother());
    expect(result.current.file).toBeNull();
    expect(result.current.previewUrl).toBeNull();
    expect(result.current.result).toBeNull();
    expect(result.current.error).toBe("");
  });
});

describe("useScanUpload scan-location sharing", () => {
  const small = { size: 1024 };
  const withUser = (user) => ({ children }) => createElement(AuthContext.Provider, { value: { user } }, children);

  async function submitAs(user) {
    scansApi.uploadScan.mockResolvedValue({ message: "ok", scan: { id: 1 } });
    const { result } = renderHook(() => useScanUpload(), { wrapper: withUser(user) });
    act(() => result.current.handleFileChange({ target: { files: [small] } }));
    await act(async () => {
      await result.current.handleSubmit({ preventDefault: () => {} });
    });
  }

  afterEach(() => {
    delete navigator.geolocation;
  });

  test("sends the device position only when the farmer opted in", async () => {
    navigator.geolocation = {
      getCurrentPosition: vi.fn((ok) => ok({ coords: { latitude: 12.3051, longitude: 76.6551 } })),
    };
    await submitAs({ share_scan_location: true });
    expect(scansApi.uploadScan).toHaveBeenCalledWith(small, { latitude: 12.3051, longitude: 76.6551 });
  });

  test("never asks for the position when sharing is off", async () => {
    navigator.geolocation = { getCurrentPosition: vi.fn() };
    await submitAs({ share_scan_location: false });
    expect(navigator.geolocation.getCurrentPosition).not.toHaveBeenCalled();
    expect(scansApi.uploadScan).toHaveBeenCalledWith(small);
  });

  test("a denied permission still uploads, just without a position", async () => {
    navigator.geolocation = { getCurrentPosition: vi.fn((ok, fail) => fail({ code: 1 })) };
    await submitAs({ share_scan_location: true });
    expect(scansApi.uploadScan).toHaveBeenCalledWith(small);
  });
});
