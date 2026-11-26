import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import SoilCard from "./SoilCard";
import { clearSoilCard, fetchSoil, saveSoilCard } from "../api/protection";

vi.mock("../api/protection");

const estimate = { ph: 5.8, clay_percent: 31.2, sand_percent: 45.5, organic_carbon_g_per_kg: 21.4, source: "soilgrids" };

describe("SoilCard", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows the SoilGrids estimate and says where it came from", async () => {
    fetchSoil.mockResolvedValue(estimate);
    render(<SoilCard />);
    expect(await screen.findByText("5.8")).toBeInTheDocument();
    expect(screen.getByText(/ISRIC SoilGrids/)).toBeInTheDocument();
  });

  it("saves Soil Health Card values in place of the estimate", async () => {
    fetchSoil.mockResolvedValue(estimate);
    saveSoilCard.mockResolvedValue({ ...estimate, ph: 6.9, source: "soil_health_card" });
    render(<SoilCard />);
    await userEvent.click(await screen.findByRole("button", { name: /enter soil health card/i }));
    await userEvent.type(screen.getByLabelText("pH"), "6.9");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(saveSoilCard).toHaveBeenCalledWith({ ph: 6.9, clay_percent: null, sand_percent: null, organic_carbon_g_per_kg: null });
    expect(await screen.findByText("6.9")).toBeInTheDocument();
    expect(screen.getByText(/From your Soil Health Card/)).toBeInTheDocument();
  });

  it("explains rejected values", async () => {
    fetchSoil.mockResolvedValue(estimate);
    saveSoilCard.mockRejectedValue({ response: { status: 400 } });
    render(<SoilCard />);
    await userEvent.click(await screen.findByRole("button", { name: /enter soil health card/i }));
    await userEvent.type(screen.getByLabelText("pH"), "15");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/pH 3–10/);
  });

  it("can go back to the estimate", async () => {
    fetchSoil.mockResolvedValueOnce({ ...estimate, ph: 7.1, source: "soil_health_card" }).mockResolvedValueOnce(estimate);
    clearSoilCard.mockResolvedValue();
    render(<SoilCard />);
    await userEvent.click(await screen.findByRole("button", { name: /use the estimate/i }));
    expect(clearSoilCard).toHaveBeenCalled();
    expect(await screen.findByText("5.8")).toBeInTheDocument();
  });

  it("asks for a location when the farm has no coordinates", async () => {
    fetchSoil.mockResolvedValue({ detail: "Set your location on your profile to see soil information." });
    render(<SoilCard />);
    expect(await screen.findByText(/Set your location on your profile to see soil data/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
