import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import RiskMapPage from "./RiskMapPage";
import { useAuth } from "../context/AuthContext";
import { fetchRecommendations, fetchRiskMap, fetchRiskOutlook, fetchSoil } from "../api/protection";

vi.mock("../context/AuthContext", async () => {
  const actual = await vi.importActual("../context/AuthContext");
  return { ...actual, useAuth: vi.fn() };
});
vi.mock("../api/protection");

// Same approach as LocatorPage.test.jsx: jsdom has no real layout, so the
// map library is stubbed and we check what OUR page hands to it.
vi.mock("react-leaflet", () => ({
  MapContainer: ({ center, children }) => (
    <div data-testid="map-container" data-center={JSON.stringify(center)}>{children}</div>
  ),
  TileLayer: () => <div data-testid="tile-layer" />,
  CircleMarker: ({ center, pathOptions, children }) => (
    <div data-testid="circle" data-center={JSON.stringify(center)} data-color={pathOptions.fillColor}>{children}</div>
  ),
  Popup: ({ children }) => <div>{children}</div>,
}));

const days = ["2026-11-25", "2026-11-26", "2026-11-27", "2026-11-28", "2026-11-29"].map((date) => ({
  date, max_humidity_percent: 90, min_temp_celsius: 21, max_temp_celsius: 29, rainfall_mm: 5,
}));

const outlook = {
  location: "Mysuru",
  days,
  trackers: [{
    tracker_id: 5, crop_name: "Arecanut", current_stage: "Fruit development", highest_risk: "high",
    rules: [{
      disease_id: 2, disease_name: "Mahali / Koleroga (Bud Rot)", risk_level: "high",
      consecutive_days_required: 3, days: [true, true, true, false, false], alert_on: "2026-11-27",
      advisory_text: "Spray 1% Bordeaux mixture before the rains.", source_citation: "ICAR-CPCRI ext17",
    }],
  }],
};

const riskMap = {
  farms: [{ is_own: true, farmer: null, location: "Mysuru", lat: 12.3, lon: 76.64,
    trackers: [{ tracker_id: 5, crop_name: "Arecanut", highest_risk: "high" }] }],
  nearby_scans: [{ disease_name: "Mahali / Koleroga (Bud Rot)", count: 2 }],
  scan_clusters: [{ lat: 12.3, lon: 76.6, disease_name: "Mahali / Koleroga (Bud Rot)", count: 2 }],
};

function renderPage() {
  return render(<MemoryRouter><RiskMapPage /></MemoryRouter>);
}

describe("RiskMapPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuth.mockReturnValue({ user: { username: "farmer_ravi", role: "farmer" } });
    fetchSoil.mockResolvedValue({ ph: 5.8, clay_percent: 31.2, sand_percent: 45.5, organic_carbon_g_per_kg: 21.4, source: "soilgrids" });
    fetchRecommendations.mockResolvedValue({ products: [], fallback_treatment: "Spray Bordeaux." });
  });

  it("shows the farm on the map coloured by its highest risk, plus scan clusters", async () => {
    fetchRiskOutlook.mockResolvedValue(outlook);
    fetchRiskMap.mockResolvedValue(riskMap);
    renderPage();

    const mapEl = await screen.findByTestId("map-container");
    expect(mapEl).toHaveAttribute("data-center", JSON.stringify([12.3, 76.64]));
    const circles = screen.getAllByTestId("circle");
    expect(circles).toHaveLength(2);
    expect(circles[0]).toHaveAttribute("data-color", "#c0392b");
    expect(within(circles[0]).getByText("Your farm")).toBeInTheDocument();
  });

  it("has a legend naming every risk colour, so the map isn't decoded by colour alone", async () => {
    fetchRiskOutlook.mockResolvedValue(outlook);
    fetchRiskMap.mockResolvedValue(riskMap);
    renderPage();

    const legend = await screen.findByRole("list", { name: /map key/i });
    for (const label of ["High", "Moderate", "Low", "No alert"]) {
      expect(within(legend).getByText(label)).toBeInTheDocument();
    }
    expect(within(legend).getByText(/disease found nearby/i)).toBeInTheDocument();
  });

  it("shows the 5-day strip, alert day, advisory and source for each rule", async () => {
    fetchRiskOutlook.mockResolvedValue(outlook);
    fetchRiskMap.mockResolvedValue(riskMap);
    renderPage();

    const rule = await screen.findByTestId("risk-rule");
    expect(within(rule).getByText("Mahali / Koleroga (Bud Rot)")).toBeInTheDocument();
    expect(within(rule).getByText(/Alert from 2026-11-27/)).toBeInTheDocument();
    expect(within(rule).getByText(/Needs 3 day\(s\) in a row/)).toBeInTheDocument();
    expect(within(rule).getByText(/Bordeaux mixture before the rains/)).toBeInTheDocument();
    expect(within(rule).getByText(/ICAR-CPCRI ext17/)).toBeInTheDocument();
    expect(within(rule).getAllByLabelText(/Weather conditions met$/)).toHaveLength(3);
  });

  it("opens biological options for a rule with the tracker's stage", async () => {
    fetchRiskOutlook.mockResolvedValue(outlook);
    fetchRiskMap.mockResolvedValue(riskMap);
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /show biological options/i }));
    expect(fetchRecommendations).toHaveBeenCalledWith({ disease: 2, tracker: 5 });
    expect(await screen.findByText(/Spray Bordeaux/)).toBeInTheDocument();
  });

  it("lists nearby reports and the soil card", async () => {
    fetchRiskOutlook.mockResolvedValue(outlook);
    fetchRiskMap.mockResolvedValue(riskMap);
    renderPage();
    expect(await screen.findByText("Mahali / Koleroga (Bud Rot): 2", { selector: "li" })).toBeInTheDocument();
    expect(await screen.findByText("5.8")).toBeInTheDocument();
  });

  it("asks for a location when none is set", async () => {
    fetchRiskOutlook.mockResolvedValue({ detail: "Set your location on your profile to see the risk outlook." });
    fetchRiskMap.mockResolvedValue({ farms: [], nearby_scans: [], scan_clusters: [] });
    renderPage();
    expect(await screen.findByText(/Set your village or town/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /open profile/i })).toHaveAttribute("href", "/profile");
  });

  it("shows a friendly message when the forecast is down", async () => {
    fetchRiskOutlook.mockRejectedValue({ response: { status: 503 } });
    fetchRiskMap.mockResolvedValue({ farms: [], nearby_scans: [], scan_clusters: [] });
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent(/unavailable/);
  });

  it("admin sees all farms without the farmer outlook", async () => {
    useAuth.mockReturnValue({ user: { username: "expert", role: "admin" } });
    fetchRiskMap.mockResolvedValue({ ...riskMap, farms: [
      { ...riskMap.farms[0], is_own: false, farmer: "farmer_ravi" },
      { is_own: false, farmer: "farmer_asha", location: "Mandya", lat: 12.52, lon: 76.9, trackers: [] },
    ] });
    renderPage();
    expect(await screen.findByText("farmer_asha")).toBeInTheDocument();
    expect(fetchRiskOutlook).not.toHaveBeenCalled();
    expect(screen.queryByText(/Reported near you/)).not.toBeInTheDocument();
  });
});
