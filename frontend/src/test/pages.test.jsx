import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mockApi = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
}));

const mockShowToast = vi.hoisted(() => vi.fn());

vi.mock("../services/api", () => ({ default: mockApi }));
vi.mock("../contexts/ToastContext", () => ({
  useToast: () => ({ showToast: mockShowToast }),
}));

import { AuthProvider, useAuth } from "../contexts/AuthContext";
import Dashboard from "../pages/Dashboard";
import ISODetail from "../pages/ISODetail";
import Login from "../pages/Login";

function AuthProbe() {
  const { user, loading, login, logout } = useAuth();
  if (loading) return <div>auth-loading</div>;
  return (
    <div>
      <span data-testid="auth-user">{user ? user.username : "anon"}</span>
      <button onClick={() => login("admin", "secret")}>do-login</button>
      <button onClick={logout}>do-logout</button>
    </div>
  );
}

describe("AuthContext", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
  });

  it("restores user on mount when token exists and revokes refresh_token on logout", async () => {
    localStorage.setItem("token", "tok-1");
    localStorage.setItem("refresh_token", "ref-1");
    mockApi.get.mockResolvedValueOnce({ data: { username: "admin", role: "admin" } });
    mockApi.post.mockResolvedValueOnce({ data: { status: "ok" } });

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>
    );

    await waitFor(() => expect(screen.getByTestId("auth-user")).toHaveTextContent("admin"));

    fireEvent.click(screen.getByRole("button", { name: "do-logout" }));
    expect(mockApi.post).toHaveBeenCalledWith("/auth/logout", { refresh_token: "ref-1" });
    expect(localStorage.getItem("token")).toBeNull();
    expect(localStorage.getItem("refresh_token")).toBeNull();
    expect(screen.getByTestId("auth-user")).toHaveTextContent("anon");
  });

  it("stores access and refresh tokens on login and clears stale token when /auth/me fails", async () => {
    localStorage.setItem("token", "expired-tok");
    mockApi.get.mockRejectedValueOnce(new Error("401"));

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>
    );

    await waitFor(() => expect(screen.getByTestId("auth-user")).toHaveTextContent("anon"));
    expect(localStorage.getItem("token")).toBeNull();

    mockApi.post.mockResolvedValueOnce({
      data: { access_token: "new-acc", refresh_token: "new-ref" },
    });
    mockApi.get.mockResolvedValueOnce({ data: { username: "qa_lead", role: "qa" } });

    fireEvent.click(screen.getByRole("button", { name: "do-login" }));
    await waitFor(() => expect(screen.getByTestId("auth-user")).toHaveTextContent("qa_lead"));
    expect(localStorage.getItem("token")).toBe("new-acc");
    expect(localStorage.getItem("refresh_token")).toBe("new-ref");
  });
});

describe("Login page", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
  });

  it("uses accessible labels and submits credentials", async () => {
    mockApi.post.mockResolvedValueOnce({
      data: { access_token: "a", refresh_token: "r" },
    });
    mockApi.get.mockResolvedValueOnce({ data: { username: "admin", role: "admin" } });

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/login"]}>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/" element={<div>home-screen</div>} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => expect(screen.getByLabelText(/username/i)).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText(/username/i), { target: { value: "admin" } });
    fireEvent.change(screen.getByLabelText(/password/i), { target: { value: "admin123" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => expect(screen.getByText("home-screen")).toBeInTheDocument());
  });
});

describe("Dashboard page", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
    window.URL.createObjectURL = vi.fn(() => "blob:mock-pdf");
    window.URL.revokeObjectURL = vi.fn();
  });

  it("renders summary KPIs and triggers PDF QC dossier export", async () => {
    localStorage.setItem("token", "tok");
    mockApi.get.mockImplementation((url) => {
      if (url === "/auth/me") return Promise.resolve({ data: { username: "admin", role: "admin" } });
      if (url === "/dashboard/summary") {
        return Promise.resolve({
          data: {
            total_isos: 12,
            total_lines: 40,
            total_validations: 10,
            total_errors: 2,
            pass_count: 8,
            warning_count: 0,
            pass_rate: 80.0,
          },
        });
      }
      if (url === "/dashboard/errors") return Promise.resolve({ data: [] });
      if (url === "/dashboard/line-status") return Promise.resolve({ data: [] });
      if (url === "/dashboard/anomaly-report") {
        return Promise.resolve({
          data: { summary: { total_isos: 12, flagged_isos: 0, overall_risk_score: 0 }, iso_reports: [] },
        });
      }
      if (url === "/reports/qc-report?format=pdf") {
        return Promise.resolve({ data: new Uint8Array([37, 80, 68, 70]) });
      }
      return Promise.resolve({ data: [] });
    });

    render(
      <AuthProvider>
        <MemoryRouter>
          <Dashboard />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => expect(screen.getByText("80%")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /export pdf dossier/i }));

    await waitFor(() =>
      expect(mockApi.get).toHaveBeenCalledWith("/reports/qc-report?format=pdf", {
        responseType: "blob",
      })
    );
    expect(mockShowToast).toHaveBeenCalledWith("PDF QA/QC dossier downloaded", "success");
  });
});

describe("ISODetail page", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
  });

  it("switches to BOM tab and imports CSV entries", async () => {
    localStorage.setItem("token", "tok");
    mockApi.get.mockImplementation((url) => {
      if (url === "/auth/me") return Promise.resolve({ data: { username: "qa_eng", role: "qa" } });
      if (url === "/iso/iso-1") {
        return Promise.resolve({
          data: {
            id: "iso-1",
            file_name: "drawing_1.pdf",
            line_number: "L-100",
            pipe_size: '4"',
            spec: "A1B",
            revision: "0",
            status: "processed",
            created_at: "2026-12-01T00:00:00Z",
          },
        });
      }
      if (url === "/iso/iso-1/results") return Promise.resolve({ data: { results: [] } });
      if (url === "/iso/iso-1/revisions") return Promise.resolve({ data: [] });
      if (url === "/iso/iso-1/bom") return Promise.resolve({ data: [] });
      if (url === "/iso/iso-1/welds") return Promise.resolve({ data: [] });
      return Promise.resolve({ data: [] });
    });
    mockApi.post.mockResolvedValueOnce({
      data: {
        imported: 1,
        items: [
          {
            id: "b-1",
            item_no: "1",
            component_type: "Elbow",
            pipe_size: '4"',
            spec: "A1B",
            material: "Carbon Steel",
            quantity: 2,
            validation_status: "pending",
          },
        ],
      },
    });

    const { container } = render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/iso/iso-1"]}>
          <Routes>
            <Route path="/iso/:id" element={<ISODetail />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => expect(screen.getByText(/drawing_1\.pdf/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /^bom/i }));

    const fileInput = container.querySelector('input[type="file"][accept=".csv,.xlsx,.xls"]');
    expect(fileInput).not.toBeNull();
    const csvFile = new File(['Item,Component\n1,Elbow\n'], "bom.csv", { type: "text/csv" });
    fireEvent.change(fileInput, { target: { files: [csvFile] } });

    await waitFor(() => expect(screen.getByText("Elbow")).toBeInTheDocument());
    expect(mockShowToast).toHaveBeenCalledWith("Imported 1 BOM item(s)", "success");
  });
});
