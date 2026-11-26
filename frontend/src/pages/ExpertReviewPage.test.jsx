import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import ExpertReviewPage from "./ExpertReviewPage";
import {
  fetchDiseaseChoices, fetchPendingOutcomes, fetchUnreviewedScans, labelScan, reviewOutcome,
} from "../api/protection";

vi.mock("../api/protection");

const outcome = {
  id: 11, farmer: "farmer_ravi", product_name: "Neem oil 3%", disease_name: "Bacterial Leaf Blight",
  day: 7, result: "better", note: "fewer spots", photo: null, photo_label: "", photo_confidence: null,
};
const scan = {
  id: 21, image: "/media/scans/a.jpg", predicted_disease: 2, predicted_disease_name: "Blast", confidence: 0.64,
};
const diseases = [{ id: 2, name: "Blast", crop: "Rice" }, { id: 3, name: "Brown Spot", crop: "Rice" }];

function renderPage() {
  return render(<MemoryRouter><ExpertReviewPage /></MemoryRouter>);
}

describe("ExpertReviewPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    fetchPendingOutcomes.mockResolvedValue([outcome]);
    fetchUnreviewedScans.mockResolvedValue([scan]);
    fetchDiseaseChoices.mockResolvedValue(diseases);
  });

  it("confirms an outcome report and removes it from the queue", async () => {
    reviewOutcome.mockResolvedValue({});
    renderPage();
    expect(await screen.findByText(/farmer_ravi · Neem oil 3% · day 7/)).toBeInTheDocument();
    expect(screen.getByText(/Farmer said: Better/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(reviewOutcome).toHaveBeenCalledWith(11, "confirmed");
    expect(await screen.findByText(/No outcome reports waiting/)).toBeInTheDocument();
  });

  it("rejecting failure keeps the report and shows an error", async () => {
    reviewOutcome.mockRejectedValue(new Error("x"));
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Reject" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByTestId("review-outcome")).toBeInTheDocument();
  });

  it("labels a scan, defaulting to the model's prediction", async () => {
    labelScan.mockResolvedValue({});
    renderPage();
    const select = await screen.findByLabelText(/Disease actually shown/);
    expect(select).toHaveValue("2");
    await userEvent.selectOptions(select, "3");
    await userEvent.click(screen.getByRole("button", { name: /save label/i }));
    expect(labelScan).toHaveBeenCalledWith(21, { expertLabel: 3, note: "" });
    expect(await screen.findByText(/No scan photos waiting/)).toBeInTheDocument();
  });

  it("can mark a scan as healthy / not a listed disease", async () => {
    labelScan.mockResolvedValue({});
    renderPage();
    await userEvent.selectOptions(await screen.findByLabelText(/Disease actually shown/), "");
    await userEvent.click(screen.getByRole("button", { name: /save label/i }));
    expect(labelScan).toHaveBeenCalledWith(21, { expertLabel: null, note: "" });
  });

  it("shows an error if the lists cannot load", async () => {
    fetchPendingOutcomes.mockRejectedValue(new Error("403"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load/);
  });
});
