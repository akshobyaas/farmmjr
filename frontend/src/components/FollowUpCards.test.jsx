import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import FollowUpCards from "./FollowUpCards";
import { fetchFollowUps, submitOutcome } from "../api/protection";

vi.mock("../api/protection");

const due = [{ day: 7, treatment: { id: 4, product_name: "Neem oil 3%", applied_on: "2026-11-18" } }];

describe("FollowUpCards", () => {
  beforeEach(() => vi.clearAllMocks());

  it("renders nothing when no follow-up is due", async () => {
    fetchFollowUps.mockResolvedValue([]);
    const { container } = render(<FollowUpCards />);
    await vi.waitFor(() => expect(fetchFollowUps).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing when the fetch fails", async () => {
    fetchFollowUps.mockRejectedValue(new Error("down"));
    const { container } = render(<FollowUpCards />);
    await vi.waitFor(() => expect(fetchFollowUps).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("asks the day-N question and sends the chosen answer", async () => {
    fetchFollowUps.mockResolvedValue(due);
    submitOutcome.mockResolvedValue({ id: 1 });
    render(<FollowUpCards />);

    expect(await screen.findByText(/Day 7 after applying Neem oil 3% on 2026-11-18/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "Better" }));
    await userEvent.type(screen.getByLabelText(/Note/), "fewer spots");
    await userEvent.click(screen.getByRole("button", { name: /send answer/i }));

    expect(submitOutcome).toHaveBeenCalledWith(4, { day: 7, result: "better", note: "fewer spots", photo: null });
    expect(await screen.findByRole("status")).toHaveTextContent(/Thank you/);
    expect(screen.queryByTestId("followup-card")).not.toBeInTheDocument();
  });

  it("requires a result before sending", async () => {
    fetchFollowUps.mockResolvedValue(due);
    render(<FollowUpCards />);
    await userEvent.click(await screen.findByRole("button", { name: /send answer/i }));
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(submitOutcome).not.toHaveBeenCalled();
  });

  it("keeps the card and shows an error if sending fails", async () => {
    fetchFollowUps.mockResolvedValue(due);
    submitOutcome.mockRejectedValue(new Error("x"));
    render(<FollowUpCards />);
    await userEvent.click(await screen.findByRole("radio", { name: "Worse" }));
    await userEvent.click(screen.getByRole("button", { name: /send answer/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not send/);
    expect(screen.getByTestId("followup-card")).toBeInTheDocument();
  });
});
