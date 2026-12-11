import { useState, type ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../../test/renderWithProviders";
import * as hooks from "../../api/hooks";
import { DataEndContext } from "../../api/scope";
import { ShellSlotContext, type ShellSlot } from "../shellSlot";
import { ScopeBar } from "./ScopeBar";

function mount(page: ReactNode) {
  vi.spyOn(hooks, "useAgencies").mockReturnValue({
    data: [{ agency_id: 1, agency_name: "Aomori", feed_url: "", static_url: null, latest_data_date: "2026-09-30" }],
    isLoading: false,
  } as never);
  vi.spyOn(hooks, "useRoutes").mockReturnValue({ data: [], isPending: false, isLoading: false } as never);
  return renderWithProviders(
    <DataEndContext value="2026-09-30">
      <MemoryRouter initialEntries={["/agencies/1/time?from=2026-09-01&to=2026-09-30"]}>
        <Routes>
          <Route path="/agencies/:agencyId/time" element={page} />
        </Routes>
      </MemoryRouter>
    </DataEndContext>,
  );
}

const sections = (root: ParentNode) => root.querySelectorAll('section[aria-label="What you\'re viewing"]');

afterEach(() => {
  vi.restoreAllMocks();
  document.querySelectorAll("[data-test-slot]").forEach((el) => el.remove());
});

function slotElement(): HTMLElement {
  const el = document.createElement("div");
  el.setAttribute("data-test-slot", "");
  document.body.append(el);
  return el;
}

function inShell(shell: ShellSlot | null, page: ReactNode) {
  return shell ? <ShellSlotContext value={shell}>{page}</ShellSlotContext> : page;
}

describe("ScopeBar in the shell's strip", () => {
  it("renders into the strip's slot, once, when the strip is there", () => {
    const slot = slotElement();
    const { container } = mount(inShell({ strip: true, slot }, <ScopeBar />));
    expect(sections(slot)).toHaveLength(1);
    expect(sections(container)).toHaveLength(0);
    expect(slot).toContainElement(screen.getByRole("region", { name: "What you're viewing" }));
  });

  it("renders inline without a shell", () => {
    const { container } = mount(<ScopeBar />);
    expect(sections(container)).toHaveLength(1);
  });

  it("renders inline when the screen has no strip", () => {
    const { container } = mount(inShell({ strip: false, slot: null }, <ScopeBar />));
    expect(sections(container)).toHaveLength(1);
  });

  it("renders nothing until the strip's slot is attached", () => {
    const { container } = mount(inShell({ strip: true, slot: null }, <ScopeBar />));
    expect(sections(document)).toHaveLength(0);
    expect(container.textContent).not.toContain("Period");
  });

  it("leaves exactly one bar in the slot after the screen remounts", () => {
    const slot = slotElement();
    let remount: () => void = () => {};
    function Screen() {
      const [key, setKey] = useState(0);
      remount = () => setKey((k) => k + 1);
      return <ScopeBar key={key} />;
    }
    mount(inShell({ strip: true, slot }, <Screen />));
    act(() => remount());
    expect(sections(slot)).toHaveLength(1);
  });
});
