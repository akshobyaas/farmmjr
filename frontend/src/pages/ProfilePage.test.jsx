import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import ProfilePage from "./ProfilePage";
import { useAuth } from "../context/AuthContext";

// AuthContext is partially mocked: useAuth() is replaced so tests can
// control the logged-in user, but the real AuthContext object export is
// kept (via importActual) since AppHeader's LanguageSwitcher reads it
// directly with useContext rather than useAuth().
vi.mock("../context/AuthContext", async () => {
  const actual = await vi.importActual("../context/AuthContext");
  return { ...actual, useAuth: vi.fn() };
});

const mockNavigate = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual("react-router-dom");
  return { ...actual, useNavigate: () => mockNavigate };
});

const mockProfile = {
  id: 1,
  username: "farmer_ravi",
  email: "ravi@test.com",
  first_name: "",
  last_name: "",
  phone_number: "",
  home_location: "",
  preferred_language: "en",
  units_area: "acre",
  units_weight: "kg",
  role: "farmer",
  is_verified: true,
};

describe("ProfilePage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("loads and displays the user's own profile", async () => {
    const mockGet = vi.fn().mockResolvedValue(mockProfile);
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: vi.fn(), logout: vi.fn() });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByLabelText(/username/i)).toHaveValue("farmer_ravi");
    });
    expect(mockGet).toHaveBeenCalledTimes(1);
  });

  it("submits only the editable fields on save — never username, email, role, or is_verified", async () => {
    const mockGet = vi.fn().mockResolvedValue(mockProfile);
    const mockUpdate = vi.fn().mockResolvedValue({ ...mockProfile, first_name: "Ravi" });
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: mockUpdate });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    await waitFor(() => screen.getByLabelText(/first name/i));
    await userEvent.type(screen.getByLabelText(/first name/i), "Ravi");
    await userEvent.click(screen.getByRole("button", { name: /save changes/i }));

    await waitFor(() => {
      expect(mockUpdate).toHaveBeenCalledWith({
        first_name: "Ravi",
        last_name: "",
        phone_number: "",
        home_location: "",
        units_area: "acre",
        units_weight: "kg",
      });
    });
    const sentPayload = mockUpdate.mock.calls[0][0];
    expect(sentPayload).not.toHaveProperty("username");
    expect(sentPayload).not.toHaveProperty("email");
    expect(sentPayload).not.toHaveProperty("role");
    expect(sentPayload).not.toHaveProperty("is_verified");
  });

  it("lets a farmer save their home location", async () => {
    const mockGet = vi.fn().mockResolvedValue(mockProfile);
    const mockUpdate = vi.fn().mockResolvedValue(mockProfile);
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: mockUpdate });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    await waitFor(() => screen.getByLabelText(/home location/i));
    await userEvent.type(screen.getByLabelText(/home location/i), "Puttur");
    await userEvent.click(screen.getByRole("button", { name: /save changes/i }));

    await waitFor(() => {
      expect(mockUpdate).toHaveBeenCalledWith(
        expect.objectContaining({ home_location: "Puttur" })
      );
    });
  });

  it("shows a success message after a successful save", async () => {
    const mockGet = vi.fn().mockResolvedValue(mockProfile);
    const mockUpdate = vi.fn().mockResolvedValue(mockProfile);
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: mockUpdate, logout: vi.fn() });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    // Save Changes only appears once there's an actual change to save (see
    // the "only shows Save Changes once something has changed" test below),
    // so make one first.
    await waitFor(() => screen.getByLabelText(/first name/i));
    await userEvent.type(screen.getByLabelText(/first name/i), "Ravi");
    await userEvent.click(screen.getByRole("button", { name: /save changes/i }));

    await waitFor(() => {
      expect(screen.getByText(/profile updated successfully/i)).toBeInTheDocument();
    });
  });

  it("shows area and weight unit selects, defaulting to acre and kilograms", async () => {
    const mockGet = vi.fn().mockResolvedValue(mockProfile);
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: vi.fn(), logout: vi.fn() });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    const areaSelect = await screen.findByLabelText(/area unit/i);
    const weightSelect = screen.getByLabelText(/weight unit/i);
    expect(areaSelect.tagName).toBe("SELECT");
    expect(areaSelect).toHaveValue("acre");
    expect(weightSelect.tagName).toBe("SELECT");
    expect(weightSelect).toHaveValue("kg");
  });

  it("saves both unit selections together with the other editable fields", async () => {
    const mockGet = vi.fn().mockResolvedValue(mockProfile);
    const mockUpdate = vi.fn().mockResolvedValue({ ...mockProfile, units_area: "hectare", units_weight: "tonne" });
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: mockUpdate, logout: vi.fn() });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    await waitFor(() => screen.getByLabelText(/area unit/i));
    await userEvent.selectOptions(screen.getByLabelText(/area unit/i), "hectare");
    await userEvent.selectOptions(screen.getByLabelText(/weight unit/i), "tonne");
    await userEvent.click(screen.getByRole("button", { name: /save changes/i }));

    await waitFor(() => {
      expect(mockUpdate).toHaveBeenCalledWith(
        expect.objectContaining({ units_area: "hectare", units_weight: "tonne" })
      );
    });
  });

  it("shows the username as a disabled field, not just as plain text, alongside the other profile fields", async () => {
    const mockGet = vi.fn().mockResolvedValue(mockProfile);
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: vi.fn(), logout: vi.fn() });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    const usernameField = await screen.findByLabelText(/username/i);
    expect(usernameField).toHaveValue("farmer_ravi");
    expect(usernameField).toBeDisabled();
  });

  it("no longer shows a Preferred Language field on the profile form -- the header's LanguageSwitcher is the only way to change it now", async () => {
    const mockGet = vi.fn().mockResolvedValue(mockProfile);
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: vi.fn(), logout: vi.fn() });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    await waitFor(() => screen.getByLabelText(/first name/i));
    expect(screen.queryByLabelText(/preferred language/i)).not.toBeInTheDocument();
  });

  it("only shows Save Changes once something has actually changed", async () => {
    const mockGet = vi.fn().mockResolvedValue(mockProfile);
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: vi.fn(), logout: vi.fn() });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    await waitFor(() => screen.getByLabelText(/first name/i));
    expect(screen.queryByRole("button", { name: /save changes/i })).not.toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(/first name/i), "R");
    expect(screen.getByRole("button", { name: /save changes/i })).toBeInTheDocument();
  });

  it("always shows a Log Out button, regardless of whether anything has changed", async () => {
    const mockGet = vi.fn().mockResolvedValue(mockProfile);
    const mockLogout = vi.fn().mockResolvedValue(undefined);
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: vi.fn(), logout: mockLogout });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    await waitFor(() => screen.getByLabelText(/first name/i));
    expect(screen.getByRole("button", { name: /log out/i })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /log out/i }));
    await waitFor(() => expect(mockLogout).toHaveBeenCalledTimes(1));
    expect(mockNavigate).toHaveBeenCalledWith("/login");
  });

  it("shows a plain-language error if loading the profile fails (e.g. a 403 from the backend)", async () => {
    const mockGet = vi.fn().mockRejectedValue({ response: { status: 403 } });
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: vi.fn() });

    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/could not load your profile/i);
    });
  });

  describe("Delete Account", () => {
    const authWithDelete = (deleteAccount) => ({
      getProfile: vi.fn().mockResolvedValue(mockProfile),
      updateProfile: vi.fn(),
      logout: vi.fn(),
      deleteAccount,
    });

    it("shows a Delete Account button, with no password field visible yet", async () => {
      useAuth.mockReturnValue(authWithDelete(vi.fn()));

      render(
        <MemoryRouter>
          <ProfilePage />
        </MemoryRouter>
      );

      await waitFor(() => screen.getByLabelText(/first name/i));
      expect(screen.getByRole("button", { name: /delete account/i })).toBeInTheDocument();
      expect(screen.queryByLabelText(/confirm.*password/i)).not.toBeInTheDocument();
    });

    it("reveals a password-confirm step when Delete Account is clicked, and Cancel hides it again", async () => {
      useAuth.mockReturnValue(authWithDelete(vi.fn()));

      render(
        <MemoryRouter>
          <ProfilePage />
        </MemoryRouter>
      );

      await waitFor(() => screen.getByLabelText(/first name/i));
      await userEvent.click(screen.getByRole("button", { name: /delete account/i }));
      expect(screen.getByLabelText(/confirm.*password/i)).toBeInTheDocument();

      await userEvent.click(screen.getByRole("button", { name: /cancel/i }));
      expect(screen.queryByLabelText(/confirm.*password/i)).not.toBeInTheDocument();
    });

    it("submits the typed password and navigates to login on success", async () => {
      const mockDelete = vi.fn().mockResolvedValue({});
      useAuth.mockReturnValue(authWithDelete(mockDelete));

      render(
        <MemoryRouter>
          <ProfilePage />
        </MemoryRouter>
      );

      await waitFor(() => screen.getByLabelText(/first name/i));
      await userEvent.click(screen.getByRole("button", { name: /delete account/i }));
      await userEvent.type(screen.getByLabelText(/confirm.*password/i), "FarmerPass#123");
      await userEvent.click(screen.getByRole("button", { name: /delete my account/i }));

      await waitFor(() => {
        expect(mockDelete).toHaveBeenCalledWith("FarmerPass#123");
        expect(mockNavigate).toHaveBeenCalledWith("/login");
      });
    });

    it("shows the server's error message on a wrong password, without navigating away", async () => {
      const mockDelete = vi.fn().mockRejectedValue({
        response: { status: 400, data: { password: ["Incorrect password."] } },
      });
      useAuth.mockReturnValue(authWithDelete(mockDelete));

      render(
        <MemoryRouter>
          <ProfilePage />
        </MemoryRouter>
      );

      await waitFor(() => screen.getByLabelText(/first name/i));
      await userEvent.click(screen.getByRole("button", { name: /delete account/i }));
      await userEvent.type(screen.getByLabelText(/confirm.*password/i), "wrong");
      await userEvent.click(screen.getByRole("button", { name: /delete my account/i }));

      await waitFor(() => {
        expect(screen.getByRole("alert")).toHaveTextContent(/incorrect password/i);
      });
      expect(mockNavigate).not.toHaveBeenCalledWith("/login");
    });
  });

  it("saves the scan-location sharing switch straight away (off by default)", async () => {
    const mockGet = vi.fn().mockResolvedValue({ ...mockProfile, share_scan_location: false });
    const mockUpdate = vi.fn().mockResolvedValue({ ...mockProfile, share_scan_location: true });
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: mockUpdate, logout: vi.fn() });
    render(<MemoryRouter><ProfilePage /></MemoryRouter>);

    const toggle = await screen.findByLabelText(/share scan locations/i);
    expect(toggle).not.toBeChecked();
    await userEvent.click(toggle);
    expect(mockUpdate).toHaveBeenCalledWith({ share_scan_location: true });
    expect(await screen.findByRole("status")).toHaveTextContent(/saved/i);
    expect(toggle).toBeChecked();
  });

  it("puts the switch back if saving it fails", async () => {
    const mockGet = vi.fn().mockResolvedValue({ ...mockProfile, share_scan_location: true });
    const mockUpdate = vi.fn().mockRejectedValue(new Error("x"));
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: mockUpdate, logout: vi.fn() });
    render(<MemoryRouter><ProfilePage /></MemoryRouter>);

    const toggle = await screen.findByLabelText(/share scan locations/i);
    await userEvent.click(toggle);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(toggle).toBeChecked();
  });

  it("does not show the switch to admin accounts", async () => {
    const mockGet = vi.fn().mockResolvedValue({ ...mockProfile, role: "admin" });
    useAuth.mockReturnValue({ getProfile: mockGet, updateProfile: vi.fn(), logout: vi.fn() });
    render(<MemoryRouter><ProfilePage /></MemoryRouter>);
    await screen.findByLabelText(/username/i);
    expect(screen.queryByLabelText(/share scan locations/i)).not.toBeInTheDocument();
  });
});
