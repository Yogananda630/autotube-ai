import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import HomePage from "@/components/home-page";

afterEach(() => cleanup());
beforeEach(() => localStorage.removeItem("autotube-language"));

describe("landing page interactions", () => {
  it("switches the interface labels to Telugu", async () => {
    const user = userEvent.setup();
    render(<HomePage />);
    await user.selectOptions(screen.getByRole("combobox", { name: "Language" }), "te");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(/^\u0c2e/);
    expect(document.querySelector('a[href="/studio"]')?.textContent).toContain("\u0c38");
    expect(localStorage.getItem("autotube-language")).toBe("te");
  });

  it("opens and closes an honest storyboard explanation", async () => {
    const user = userEvent.setup();
    render(<HomePage />);
    await user.click(screen.getAllByRole("button", { name: "Studio preview" })[0]);
    expect(screen.getByRole("dialog").textContent).toContain("not generated footage");
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("scrolls to the how-it-works section", async () => {
    const user = userEvent.setup();
    HTMLElement.prototype.scrollIntoView = vi.fn();
    render(<HomePage />);
    await user.click(screen.getByRole("button", { name: /See how it works/ }));
    expect(HTMLElement.prototype.scrollIntoView).toHaveBeenCalled();
  });
});