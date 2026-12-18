import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { AuthProvider, useAuth } from "./AuthContext";
import api from "../api/axios";
import { tokenStorage } from "../api/tokenStorage";

vi.mock("../api/axios", () => ({ default: { get: vi.fn(), post: vi.fn() } }));

function Who() {
  const { user, loading } = useAuth();
  if (loading) return <p>checking</p>;
  return <p>{user ? `signed in as ${user.username}` : "signed out"}</p>;
}

const ME = { id: 7, username: "farmer_ravi", role: "farmer" };

function serverError(status) {
  return Object.assign(new Error(`HTTP ${status}`), { response: { status } });
}

// Restoring a saved session on page load. A farmer on a patchy connection,
// or opening the app while the server is still starting (the CNN model
// takes ~20 s to load), must not be logged out by a temporary failure:
// only the server saying the session is invalid (401) should do that.
describe("AuthProvider session restore", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    localStorage.clear();
    tokenStorage.setTokens("access-token", "refresh-token");
    api.get.mockReset();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("keeps the saved login and retries when the server is briefly unavailable", async () => {
    api.get
      .mockRejectedValueOnce(serverError(502)) // auth/me while the server boots
      .mockResolvedValueOnce({ data: ME }) // auth/me once it's up
      .mockResolvedValueOnce({ data: { onboarding_status: "completed" } }); // profile

    render(<AuthProvider><Who /></AuthProvider>);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByText("checking")).toBeInTheDocument();
    expect(tokenStorage.getAccess()).toBe("access-token");

    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(screen.getByText("signed in as farmer_ravi")).toBeInTheDocument();
  });

  it("also retries a network error with no response at all", async () => {
    api.get
      .mockRejectedValueOnce(new Error("Network Error"))
      .mockResolvedValueOnce({ data: ME })
      .mockResolvedValueOnce({ data: {} });

    render(<AuthProvider><Who /></AuthProvider>);
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(screen.getByText("signed in as farmer_ravi")).toBeInTheDocument();
  });

  it("gives up after a while but still keeps the saved login for the next visit", async () => {
    api.get.mockRejectedValue(serverError(503));

    render(<AuthProvider><Who /></AuthProvider>);
    await act(() => vi.advanceTimersByTimeAsync(60000));
    expect(screen.getByText("signed out")).toBeInTheDocument();
    expect(tokenStorage.getAccess()).toBe("access-token");
  });

  it("clears the saved login straight away when the session is invalid (401)", async () => {
    api.get.mockRejectedValue(serverError(401));

    render(<AuthProvider><Who /></AuthProvider>);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByText("signed out")).toBeInTheDocument();
    expect(tokenStorage.getAccess()).toBeNull();
    expect(api.get).toHaveBeenCalledTimes(1);
  });
});
