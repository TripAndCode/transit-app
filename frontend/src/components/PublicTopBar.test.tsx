import { afterEach, describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import i18n from "../i18n";
import { clearLastAgency, readLastAgency, writeLastAgency } from "../api/lastAgency";
import { PublicTopBar } from "./PublicTopBar";

function renderBar(path = "/welcome") {
  return render(
    <I18nextProvider i18n={i18n}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/" element={<p>agency picker</p>} />
          <Route path="*" element={<PublicTopBar />} />
        </Routes>
      </MemoryRouter>
    </I18nextProvider>,
  );
}

describe("PublicTopBar", () => {
  afterEach(() => clearLastAgency());

  it("leads with the app's name, which opens the app", () => {
    renderBar();
    expect(screen.getByRole("link", { name: "Delay Dashboard" })).toHaveAttribute("href", "/");
  });

  it("links help and this page, and marks the page the reader is on", () => {
    renderBar();
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Help" })).toHaveAttribute("href", "/help");
    const about = within(nav).getByRole("link", { name: "About this app" });
    expect(about).toHaveAttribute("href", "/welcome");
    expect(about).toHaveAttribute("aria-current", "page");
  });

  it("marks no link as current on another public page", () => {
    renderBar("/login");
    expect(screen.getByRole("link", { name: "About this app" })).not.toHaveAttribute("aria-current");
  });

  it("offers the language switch", () => {
    renderBar();
    expect(screen.getByRole("group", { name: /language/i })).toBeInTheDocument();
  });

  it("opens the agency picker even when an agency was remembered", async () => {
    writeLastAgency(7);
    renderBar();
    await userEvent.click(screen.getByRole("link", { name: "Choose an agency" }));
    expect(readLastAgency()).toBeNull();
    expect(screen.getByText("agency picker")).toBeInTheDocument();
  });
});
