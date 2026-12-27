import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import FileUpload from "../components/FileUpload";
import Navbar from "../components/Navbar";
import Pagination from "../components/Pagination";
import StatusBadge from "../components/StatusBadge";

vi.mock("../contexts/AuthContext", () => ({
  useAuth: () => ({
    user: { username: "qa_eng", role: "qa" },
    logout: vi.fn(),
  }),
}));

describe("FileUpload", () => {
  it("calls onUpload and resets file input so same file can be re-selected", () => {
    const onUpload = vi.fn();
    const { container } = render(
      <FileUpload onUpload={onUpload} accept=".xlsx" label="Upload Excel" loading={false} />
    );
    const input = container.querySelector('input[type="file"]');
    const file = new File(["hello"], "lines.xlsx", {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });

    fireEvent.change(input, { target: { files: [file] } });
    expect(onUpload).toHaveBeenCalledWith(file);
    expect(screen.getByText("lines.xlsx")).toBeInTheDocument();
    expect(input.value).toBe("");
  });
});

describe("Pagination", () => {
  it("calls onPageChange with next skip offset", () => {
    const onPageChange = vi.fn();
    render(<Pagination total={50} skip={0} limit={20} onPageChange={onPageChange} />);
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    expect(onPageChange).toHaveBeenCalledWith(20);
  });
});

describe("StatusBadge", () => {
  it("renders status label", () => {
    render(<StatusBadge status="processed" />);
    expect(screen.getByText(/processed/i)).toBeInTheDocument();
  });
});

describe("Navbar", () => {
  it("toggles accessible mobile drawer and closes on Escape", () => {
    render(
      <MemoryRouter>
        <Navbar />
      </MemoryRouter>
    );
    const toggle = screen.getByRole("button", { name: /toggle navigation menu/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });
});
