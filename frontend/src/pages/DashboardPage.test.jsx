import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import DashboardPage from "./DashboardPage";
import { useAuth } from "../context/AuthContext";
import { fetchRiskAlerts, fetchTodaysTasks } from "../api/cropTracker";
import { listAdvisoryQueries } from "../api/advisory";
import { fetchFollowUps } from "../api/protection";

// AuthContext is partially mocked: useAuth() is replaced so tests can
// control the logged-in user, but the real AuthContext object export is
// kept (via importActual) since AppHeader's LanguageSwitcher reads it
// directly with useContext rather than useAuth().
vi.mock("../context/AuthContext", async () => {
  const actual = await vi.importActual("../context/AuthContext");
  return { ...actual, useAuth: vi.fn() };
});

// Task 13 -- auto-mocked the same way ScanHistoryPage.test.jsx mocks
// api/scans: every export of api/cropTracker becomes a vi.fn().
vi.mock("../api/cropTracker");
vi.mock("../api/advisory");
vi.mock("../api/protection");

const mockNavigate = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual("react-router-dom");
  return { ...actual, useNavigate: () => mockNavigate };
});

const farmerUser = {
  username: "farmer_ravi",
  role: "farmer",
  preferred_language: "en",
};

const adminUser = {
  username: "admin_lakshmi",
  role: "admin",
  preferred_language: "en",
};

describe("DashboardPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // Default: no active tracker / no alert, so the four pre-existing
    // tests below (which don't care about risk alerts) see the normal
    // fallback path rather than an unresolved promise.
    vi.mocked(fetchRiskAlerts).mockResolvedValue({ trackers: [] });
    // Task 18 default: no tasks for today, so the ten pre-existing tests
    // above (which don't care about today's tasks) don't see an
    // unresolved promise or an unexpected card.
    vi.mocked(fetchTodaysTasks).mockResolvedValue({ tasks: [] });
    // Admin dashboard default: no pending advisory queries, so admin
    // tests that don't care about the count don't see an unresolved
    // promise.
    vi.mocked(listAdvisoryQueries).mockResolvedValue([]);
  });

  it("greets the logged-in user by username", () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(screen.getByText(/good (morning|afternoon|evening), farmer_ravi/i)).toBeInTheDocument();
  });

  // Prefers the editable display name (first_name) over the fixed login
  // username wherever the dashboard greets or represents the user, since
  // the username is just an immutable login id and not meant to be shown
  // off as someone's name.
  it("greets the logged-in user by first name when one is set, not by username", () => {
    useAuth.mockReturnValue({
      user: { ...farmerUser, first_name: "Ravi" },
      logout: vi.fn(),
    });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(screen.getByText(/good (morning|afternoon|evening), Ravi/i)).toBeInTheDocument();
    expect(screen.queryByText(/farmer_ravi/i)).not.toBeInTheDocument();
  });

  it("shows the first letter of the first name as the avatar initial when a first name is set", () => {
    useAuth.mockReturnValue({
      user: { ...farmerUser, first_name: "Ravi" },
      logout: vi.fn(),
    });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(screen.getByTestId("dashboard-profile-avatar")).toHaveTextContent("R");
  });

  it("shows the farmer-facing 'Ask an Expert' link for a farmer, not the admin queries link", () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(screen.getByRole("link", { name: /ask an expert/i })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /advisory queries/i })).not.toBeInTheDocument();
  });

  it("shows the admin-facing 'Advisory Queries' link for an admin, not the farmer ask-an-expert link", () => {
    useAuth.mockReturnValue({ user: adminUser, logout: vi.fn() });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(screen.getByRole("link", { name: /advisory queries/i })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^ask an expert$/i })).not.toBeInTheDocument();
  });

  it("logs out and navigates to /login when Log Out is clicked", async () => {
    const mockLogout = vi.fn().mockResolvedValue(undefined);
    useAuth.mockReturnValue({ user: farmerUser, logout: mockLogout });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    await userEvent.click(screen.getByRole("button", { name: /log out/i }));

    expect(mockLogout).toHaveBeenCalledTimes(1);
    expect(mockNavigate).toHaveBeenCalledWith("/login");
  });

  // Task 13 -- the weather highlight card's description switches from the
  // static teaser to a real proactive risk alert when one exists.
  it("shows a real risk alert on the weather highlight card when one exists", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchRiskAlerts).mockResolvedValue({
      trackers: [{ disease_name: "Mahali / Koleroga (Bud Rot)", risk_level: "high" }],
    });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Koleroga/i)).toBeInTheDocument();
  });

  // Fix round 1 (review finding 1) -- the brief's given test above only
  // covers the flat shape (disease_name/risk_level directly on a tracker
  // entry). Nothing exercised the real Task 12 endpoint shape, where each
  // tracker nests its own alerts under "risk_alerts". Cover that branch
  // directly so a regression there isn't invisible to this suite.
  it("shows a risk alert from the real nested risk_alerts shape the production endpoint actually returns", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchRiskAlerts).mockResolvedValue({
      trackers: [
        {
          tracker_id: 1,
          crop_id: 1,
          crop_name: "Arecanut",
          current_stage: "Flowering",
          risk_alerts: [
            {
              disease_name: "Mahali / Koleroga (Bud Rot)",
              risk_level: "high",
              advisory_text: "Inspect for bud rot.",
              source_citation: "ICAR-CPCRI Kasaragod advisory.",
            },
          ],
        },
      ],
    });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Koleroga/i)).toBeInTheDocument();
  });

  // Fix round 1 (review finding 2) -- a farmer can have more than one
  // active tracker (no uniqueness constraint across different crops), each
  // with its own alerts. The dashboard must show the single most urgent
  // alert across ALL active trackers, not just whichever tracker happens
  // to come first in the response.
  it("shows the highest-risk alert across multiple active trackers, not just the first tracker's", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchRiskAlerts).mockResolvedValue({
      trackers: [
        {
          tracker_id: 1,
          crop_id: 1,
          crop_name: "Rice",
          current_stage: "Vegetative",
          risk_alerts: [{ disease_name: "Leaf Spot", risk_level: "low" }],
        },
        {
          tracker_id: 2,
          crop_id: 2,
          crop_name: "Arecanut",
          current_stage: "Flowering",
          risk_alerts: [{ disease_name: "Bud Rot Alpha", risk_level: "high" }],
        },
      ],
    });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Bud Rot Alpha/i)).toBeInTheDocument();
    expect(screen.queryByText(/Leaf Spot/i)).not.toBeInTheDocument();
  });

  it("falls back to the static teaser when there is no risk alert", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchRiskAlerts).mockResolvedValue({ trackers: [] });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/today.?s weather/i)).toBeInTheDocument(); // existing static copy
  });

  // Task 13's own addition, beyond the brief's two given tests: the
  // real endpoint (Task 12) returns a plain-language {"detail": ...}
  // (no "trackers" key at all) when the farmer has active trackers but
  // hasn't set home_location yet. This must not crash and must not nag
  // on every dashboard load -- just fall back to the static teaser,
  // same as the no-alert case.
  it("falls back to the static teaser when the response is the no-home-location detail shape", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchRiskAlerts).mockResolvedValue({
      detail: "Set your location on your profile to see risk alerts.",
    });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/today.?s weather/i)).toBeInTheDocument();
    expect(screen.getByText(/see current conditions for your area/i)).toBeInTheDocument();
  });

  it("falls back to the static teaser without crashing if fetchRiskAlerts rejects", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchRiskAlerts).mockRejectedValue(new Error("network error"));

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/see current conditions for your area/i)).toBeInTheDocument();
  });

  // Task 18
  it("shows today's tasks when the farmer has an active tracker", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchTodaysTasks).mockResolvedValue({
      tasks: [{ id: 1, category: "irrigation", instruction: "Irrigate every 3 days." }],
    });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/irrigate every 3 days/i)).toBeInTheDocument();
  });

  it("renders no tasks card when there are no tasks", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchTodaysTasks).mockResolvedValue({ tasks: [] });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(screen.queryByTestId("dashboard-tasks-card")).not.toBeInTheDocument();
  });

  it("shows multiple tasks across different categories, each with a translated category label", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchTodaysTasks).mockResolvedValue({
      tasks: [
        { id: 1, category: "irrigation", instruction: "Irrigate every 3 days." },
        { id: 2, category: "fertilizer", instruction: "Apply balanced NPK feed." },
      ],
    });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/irrigate every 3 days/i)).toBeInTheDocument();
    expect(screen.getByText(/apply balanced npk feed/i)).toBeInTheDocument();
    expect(screen.getByText("Irrigation")).toBeInTheDocument();
    expect(screen.getByText("Fertilizer")).toBeInTheDocument();
  });

  // Fix round 1 (review finding 3) -- the Today's Tasks card (and its
  // only "View all" link) used to be gated entirely behind
  // todaysTasks.length > 0, leaving a farmer with zero tasks due today
  // with no in-app way to reach /tasks at all.
  it("still offers a way to reach /tasks when there are zero tasks due today", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchTodaysTasks).mockResolvedValue({ tasks: [] });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    await waitFor(() => expect(fetchTodaysTasks).toHaveBeenCalled());

    const link = await screen.findByRole("link", { name: /view all/i });
    expect(link).toHaveAttribute("href", "/tasks");
  });

  it("falls back without crashing if fetchTodaysTasks rejects", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchTodaysTasks).mockRejectedValue(new Error("network error"));

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/good (morning|afternoon|evening), farmer_ravi/i)).toBeInTheDocument();
    expect(screen.queryByTestId("dashboard-tasks-card")).not.toBeInTheDocument();
  });

  // The admin dashboard was previously just the farmer dashboard with an
  // extra link appended -- every farmer-only card/link (weather highlight,
  // recent-activity highlight, today's-tasks card, and all the farmer
  // quick-links) showed up for admins too, even though none of it means
  // anything for an admin/expert account.
  it("hides every farmer-only highlight card and quick-link for an admin user", async () => {
    useAuth.mockReturnValue({ user: adminUser, logout: vi.fn() });
    vi.mocked(fetchRiskAlerts).mockResolvedValue({
      trackers: [{ disease_name: "Mahali / Koleroga (Bud Rot)", risk_level: "high" }],
    });
    vi.mocked(fetchTodaysTasks).mockResolvedValue({
      tasks: [{ id: 1, category: "irrigation", instruction: "Irrigate every 3 days." }],
    });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByRole("link", { name: /advisory queries/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /my profile/i })).toBeInTheDocument();

    expect(screen.queryByText(/today.?s weather/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/recent activity/i)).not.toBeInTheDocument();
    expect(screen.queryByTestId("dashboard-tasks-card")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /crop guidance/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /scan a crop/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /scan history/i })).not.toBeInTheDocument();
    // BottomNav (out of scope for this change -- it isn't role-gated) has
    // its own "Weather" nav item, so assert there's only that one link
    // named "Weather" rather than the dashboard's farmer quick-link too.
    expect(screen.getAllByRole("link", { name: /^weather$/i })).toHaveLength(1);
    expect(screen.queryByRole("link", { name: /learning videos/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /nearby services/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^chatbot$/i })).not.toBeInTheDocument();

    // Admin accounts have no crop tracker, so these farmer-only fetches
    // should never even be issued for an admin caller.
    expect(fetchRiskAlerts).not.toHaveBeenCalled();
    expect(fetchTodaysTasks).not.toHaveBeenCalled();
  });

  it("shows a count of pending advisory queries for an admin user", async () => {
    useAuth.mockReturnValue({ user: adminUser, logout: vi.fn() });
    vi.mocked(listAdvisoryQueries).mockResolvedValue([{ id: 1 }, { id: 2 }]);

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/2 questions awaiting your answer/i)).toBeInTheDocument();
    expect(listAdvisoryQueries).toHaveBeenCalledWith("pending");
  });

  it("falls back to generic copy, not a wrong zero, when the pending-queries fetch fails for an admin user", async () => {
    useAuth.mockReturnValue({ user: adminUser, logout: vi.fn() });
    vi.mocked(listAdvisoryQueries).mockRejectedValue(new Error("network error"));

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(await screen.findByRole("link", { name: /advisory queries/i })).toBeInTheDocument();
    expect(screen.queryByText(/questions awaiting your answer/i)).not.toBeInTheDocument();
  });

  it("gives a farmer the risk map link and any due follow-up questions", async () => {
    useAuth.mockReturnValue({ user: farmerUser, logout: vi.fn() });
    vi.mocked(fetchFollowUps).mockResolvedValue([
      { day: 7, treatment: { id: 4, product_name: "Neem oil 3%", applied_on: "2026-11-18" } },
    ]);
    render(<MemoryRouter><DashboardPage /></MemoryRouter>);

    expect(await screen.findByText(/Day 7 after applying Neem oil 3%/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /disease risk map/i })).toHaveAttribute("href", "/risk-map");
    expect(screen.queryByRole("link", { name: /expert review/i })).not.toBeInTheDocument();
  });

  it("gives an admin the expert review and risk map links, without farmer follow-ups", async () => {
    useAuth.mockReturnValue({ user: adminUser, logout: vi.fn() });
    render(<MemoryRouter><DashboardPage /></MemoryRouter>);

    expect(await screen.findByRole("link", { name: /expert review/i })).toHaveAttribute("href", "/review");
    expect(screen.getByRole("link", { name: /disease risk map/i })).toBeInTheDocument();
    expect(fetchFollowUps).not.toHaveBeenCalled();
  });
});
