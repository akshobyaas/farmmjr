import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import BioRecommendations from "./BioRecommendations";
import { fetchRecommendations, logTreatment } from "../api/protection";

vi.mock("../api/protection");

const product = {
  id: 7,
  name: "Bacillus subtilis foliar spray 0.2% (rice blast)",
  agent: "Bacillus subtilis",
  dose: "0.2% spray (1 kg per hectare).",
  timing: "From 45 days after transplanting.",
  cautions: "Do not mix with fungicides.",
  source_title: "TNAU Agritech Portal",
  source_url: "https://agritech.tnau.ac.in/x",
  reasons: ["Recommended for your crop's current stage (Flowering / Panicle stage)."],
};

describe("BioRecommendations", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows each option with dose, reasons, caution and a source link", async () => {
    fetchRecommendations.mockResolvedValue({ products: [product], fallback_treatment: null });
    render(<BioRecommendations diseaseId={3} trackerId={5} />);

    expect(await screen.findByText(product.name)).toBeInTheDocument();
    expect(fetchRecommendations).toHaveBeenCalledWith({ disease: 3, tracker: 5 });
    expect(screen.getByText(product.dose)).toBeInTheDocument();
    expect(screen.getByText(product.reasons[0])).toBeInTheDocument();
    expect(screen.getByText(product.cautions)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "TNAU Agritech Portal" })).toHaveAttribute("href", product.source_url);
  });

  it("logs a treatment when the farmer taps 'I applied this'", async () => {
    fetchRecommendations.mockResolvedValue({ products: [product], fallback_treatment: null });
    logTreatment.mockResolvedValue({ id: 1 });
    render(<BioRecommendations diseaseId={3} trackerId={5} scanId={9} />);

    await userEvent.click(await screen.findByRole("button", { name: /i applied this/i }));
    expect(logTreatment).toHaveBeenCalledWith({ product: 7, disease: 3, tracker: 5, scan: 9 });
    expect(await screen.findByRole("status")).toHaveTextContent(/7 and 14 days/);
  });

  it("shows an error if logging fails", async () => {
    fetchRecommendations.mockResolvedValue({ products: [product], fallback_treatment: null });
    logTreatment.mockRejectedValue(new Error("x"));
    render(<BioRecommendations diseaseId={3} />);
    await userEvent.click(await screen.findByRole("button", { name: /i applied this/i }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });

  it("falls back to the standard advice when no biological option exists", async () => {
    fetchRecommendations.mockResolvedValue({ products: [], fallback_treatment: "Control leafhoppers." });
    render(<BioRecommendations diseaseId={3} />);
    expect(await screen.findByText(/None of our sources/)).toBeInTheDocument();
    expect(screen.getByText(/Control leafhoppers/)).toBeInTheDocument();
  });

  it("renders nothing when the request fails", async () => {
    fetchRecommendations.mockRejectedValue(new Error("down"));
    const { container } = render(<BioRecommendations diseaseId={3} />);
    await vi.waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it("renders nothing without a disease", () => {
    const { container } = render(<BioRecommendations diseaseId={null} />);
    expect(container).toBeEmptyDOMElement();
    expect(fetchRecommendations).not.toHaveBeenCalled();
  });
});
