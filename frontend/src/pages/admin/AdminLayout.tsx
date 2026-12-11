import { Outlet } from "react-router-dom";
import { AlertCenter } from "./AlertCenter";

export function AdminLayout() {
  return (
    <div style={{ display: "flex", minHeight: "100%", flex: 1 }}>
      <main style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column" }}>
        <header
          style={{
            display: "flex",
            justifyContent: "flex-end",
            alignItems: "center",
            padding: "8px 20px",
            borderBottom: "1px solid var(--border-soft)",
            flexShrink: 0,
          }}
        >
          <AlertCenter />
        </header>
        {/* Positioned so a page's Drawer can pin itself to this area's right edge. */}
        <div style={{ flex: 1, minWidth: 0, position: "relative" }}>
          <Outlet />
        </div>
      </main>
    </div>
  );
}
