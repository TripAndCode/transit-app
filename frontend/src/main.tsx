import React, { Suspense, lazy } from "react";
import ReactDOM from "react-dom/client";
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, RouterProvider, Navigate } from "react-router-dom";
import {
  RedirectAnalysisLens,
  RedirectForecast,
  RedirectNetworkToAgencyNetwork,
  RedirectReportType,
  RedirectSaved,
  RedirectTo,
  RedirectWhere,
} from "./routes/legacyRedirects";
import {
  loadAskTab,
  loadBusTownTab,
  loadCompareTab,
  loadMapTab,
  loadOverviewTab,
  loadRouteDossier,
  loadRoutesIndex,
  loadSavedExportTab,
  loadTimeTab,
  loadWhyTab,
} from "./routes/lazyTabs";
import { i18nReady } from "./i18n";
import { refreshAuthStateOn401, retryTransientOnce } from "./api/authExpiry";
import App from "./App";
import { OnboardingGate } from "./components/OnboardingGate";
import { RequireAdmin } from "./components/RequireAdmin";
import { LocaleUnavailable } from "./components/LocaleUnavailable";
import { RouteError } from "./components/RouteError";
import { ToastProvider } from "./components/ui/Toast";
import { ChunkLoading } from "./components/RoutePlaceholders";
import "./styles/global.css";
import { BannerDismissalsProvider } from "./components/BannerDismissals";

// Tabs and pages are code-split per route, which also keeps maplibre-gl out
// of the entry chunk: it is reached only through the Live tab (MapTab) and
// the route dossier's lazily loaded map sub-tab. The tab loaders live in
// routes/lazyTabs.ts so the sidebar can prefetch through the very same
// import expressions; see that module for why sharing them matters.
// OnboardingGate is a deliberate exception, imported eagerly above: it sits
// on the "/" redirect-critical path (hit by every visitor) and has no heavy
// deps of its own, so lazy-splitting it would only add a chunk-fetch delay
// with no bundle-size benefit.
const OverviewTab = lazy(loadOverviewTab);
const RoutesIndex = lazy(loadRoutesIndex);
const RouteDossier = lazy(loadRouteDossier);
const TimeTab = lazy(loadTimeTab);
const WhyTab = lazy(loadWhyTab);
const CompareTab = lazy(loadCompareTab);
const MapTab = lazy(loadMapTab);
const SavedExportTab = lazy(loadSavedExportTab);
const AskTab = lazy(loadAskTab);
const BusTownTab = lazy(loadBusTownTab);
const LandingPage = lazy(() => import("./pages/LandingPage").then((m) => ({ default: m.LandingPage })));
const LoginPage = lazy(() => import("./pages/LoginPage").then((m) => ({ default: m.LoginPage })));
const AccountPage = lazy(() => import("./pages/AccountPage").then((m) => ({ default: m.AccountPage })));
const HelpPage = lazy(() => import("./pages/HelpPage").then((m) => ({ default: m.HelpPage })));
const PlaceSearchPage = lazy(() => import("./pages/places/PlaceSearchPage").then((m) => ({ default: m.PlaceSearchPage })));
const PlacePage = lazy(() => import("./pages/places/PlacePage").then((m) => ({ default: m.PlacePage })));
const CorridorListPage = lazy(() =>
  import("./pages/corridors/CorridorListPage").then((m) => ({ default: m.CorridorListPage })),
);
const CorridorPage = lazy(() => import("./pages/corridors/CorridorPage").then((m) => ({ default: m.CorridorPage })));
const ExperimentListPage = lazy(() =>
  import("./pages/experiments/ExperimentListPage").then((m) => ({ default: m.ExperimentListPage })),
);
const ExperimentPage = lazy(() =>
  import("./pages/experiments/ExperimentPage").then((m) => ({ default: m.ExperimentPage })),
);
const ModelPage = lazy(() => import("./pages/ModelPage").then((m) => ({ default: m.ModelPage })));
const LegalPage = lazy(() => import("./pages/LegalPage").then((m) => ({ default: m.LegalPage })));
const SnapshotPage = lazy(() => import("./pages/SnapshotPage").then((m) => ({ default: m.SnapshotPage })));
const AdminUsersPage = lazy(() => import("./pages/admin/AdminUsersPage").then((m) => ({ default: m.AdminUsersPage })));
const AdminUserDetailPage = lazy(() =>
  import("./pages/admin/AdminUserDetailPage").then((m) => ({ default: m.AdminUserDetailPage })),
);
const AdminLayout = lazy(() =>
  import("./pages/admin/AdminLayout").then((m) => ({ default: m.AdminLayout }))
);
const AdminBoardPage = lazy(() =>
  import("./pages/admin/AdminBoardPage").then((m) => ({ default: m.AdminBoardPage }))
);
const AdminAgenciesPage = lazy(() =>
  import("./pages/admin/AdminAgenciesPage").then((m) => ({ default: m.AdminAgenciesPage }))
);
const AdminOpsPage = lazy(() =>
  import("./pages/admin/AdminOpsPage").then((m) => ({ default: m.AdminOpsPage }))
);
const AdminFlagsPage = lazy(() =>
  import("./pages/admin/AdminFlagsPage").then((m) => ({ default: m.AdminFlagsPage }))
);
const AdminCorridorsPage = lazy(() =>
  import("./pages/admin/AdminCorridorsPage").then((m) => ({ default: m.AdminCorridorsPage })),
);
const AdminExperimentsPage = lazy(() =>
  import("./pages/admin/AdminExperimentsPage").then((m) => ({ default: m.AdminExperimentsPage })),
);
const AdminRidershipPage = lazy(() =>
  import("./pages/admin/AdminRidershipPage").then((m) => ({ default: m.AdminRidershipPage })),
);
const AdminTransfersPage = lazy(() =>
  import("./pages/admin/AdminTransfersPage").then((m) => ({ default: m.AdminTransfersPage }))
);
const AdminArchitecturePage = lazy(() =>
  import("./pages/admin/AdminArchitecturePage").then((m) => ({ default: m.AdminArchitecturePage }))
);
const AdminAuditPage = lazy(() =>
  import("./pages/admin/AdminAuditPage").then((m) => ({ default: m.AdminAuditPage }))
);
const AdminAskOpsPage = lazy(() =>
  import("./pages/admin/AdminAskOpsPage").then((m) => ({ default: m.AdminAskOpsPage }))
);
const AdminUsagePage = lazy(() =>
  import("./pages/admin/AdminUsagePage").then((m) => ({ default: m.AdminUsagePage }))
);

/** Wrap a lazy route element in its own Suspense fallback. Only the
 *  routes that render outside <App /> need this — everything under "/"
 *  shares the one boundary App keeps above the Outlet, which is what lets
 *  a navigation's outgoing tab stay painted while the next chunk loads. */
function el(node: React.ReactNode) {
  return <Suspense fallback={<ChunkLoading />}>{node}</Suspense>;
}

const queryClient: QueryClient = new QueryClient({
  queryCache: new QueryCache({ onError: (err) => onAuthError(err) }),
  mutationCache: new MutationCache({ onError: (err) => onAuthError(err) }),
  defaultOptions: {
    queries: { retry: retryTransientOnce, refetchOnWindowFocus: false },
  },
});
const onAuthError = refreshAuthStateOn401(queryClient);

const router = createBrowserRouter([
  // /welcome, /login and the two legal pages render outside <App /> so they
  // own the full viewport (no Header or sidebar).
  { path: "/welcome", element: el(<LandingPage />), errorElement: <RouteError /> },
  { path: "/login", element: el(<LoginPage />), errorElement: <RouteError /> },
  { path: "/privacy", element: el(<LegalPage doc="privacy" />), errorElement: <RouteError /> },
  { path: "/terms", element: el(<LegalPage doc="terms" />), errorElement: <RouteError /> },
  // A frozen snapshot is read by whoever holds its link, an account or not,
  // and stands outside the app shell like the pages above.
  { path: "/s/:snapshotId", element: el(<SnapshotPage />), errorElement: <RouteError /> },
  {
    path: "/",
    element: <App />,
    // Catches render errors from any child route — a broken tab degrades to
    // an inline message instead of white-screening the whole app.
    errorElement: <RouteError />,
    children: [
      // Index has no static target — OnboardingGate owns the redirect once
      // agencies load. Sending Navigate to="pulse" here loops with the
      // catch-all because /pulse is not a registered route.
      { index: true, element: <OnboardingGate /> },
      { path: "agencies/:agencyId", element: <Navigate to="pulse" replace /> },
      { path: "agencies/:agencyId/pulse", element: <OverviewTab /> },
      { path: "agencies/:agencyId/routes", element: <RoutesIndex /> },
      { path: "agencies/:agencyId/routes/:routeCode", element: <RouteDossier /> },
      { path: "agencies/:agencyId/time", element: <TimeTab /> },
      { path: "agencies/:agencyId/why", element: <WhyTab /> },
      { path: "agencies/:agencyId/compare", element: <CompareTab /> },
      // The single canonical mount point for MapTab -- MapLibre owns
      // expensive GL context/tile state that must not be torn down and
      // rebuilt by navigating between sibling routes that both rendered it.
      { path: "agencies/:agencyId/live", element: <MapTab /> },
      { path: "agencies/:agencyId/reports", element: <SavedExportTab /> },
      { path: "agencies/:agencyId/ask", element: <AskTab /> },
      { path: "agencies/:agencyId/bus-town", element: <BusTownTab /> },
      // Legacy URLs, each replaced by the screen that serves it (routes/legacyRedirects).
      { path: "agencies/:agencyId/analysis", element: <RedirectTo dest="pulse" /> },
      { path: "agencies/:agencyId/analysis/:lens", element: <RedirectAnalysisLens /> },
      { path: "agencies/:agencyId/period-overview", element: <RedirectTo dest="pulse" /> },
      { path: "agencies/:agencyId/route-analysis", element: <RedirectWhere /> },
      { path: "agencies/:agencyId/network", element: <RedirectTo dest="compare" extra={{ by: "agencies" }} /> },
      { path: "agencies/:agencyId/operations", element: <RedirectTo dest="live" /> },
      { path: "agencies/:agencyId/overview", element: <RedirectTo dest="live" /> },
      { path: "agencies/:agencyId/map", element: <RedirectTo dest="live" /> },
      { path: "agencies/:agencyId/saved", element: <RedirectSaved /> },
      { path: "agencies/:agencyId/reports/:reportType", element: <RedirectReportType /> },
      { path: "agencies/:agencyId/forecast", element: <RedirectForecast /> },
      // Legacy bare /network bookmark, from before the route above existed.
      { path: "network", element: <RedirectNetworkToAgencyNetwork /> },
      { path: "me", element: <AccountPage /> },
      { path: "help", element: <HelpPage /> },
      // A place belongs to no one agency: every operator serving it is read there.
      { path: "places", element: <PlaceSearchPage /> },
      { path: "places/:placeId", element: <PlacePage /> },
      { path: "corridors", element: <CorridorListPage /> },
      { path: "corridors/:corridorId", element: <CorridorPage /> },
      { path: "experiments", element: <ExperimentListPage /> },
      { path: "experiments/:experimentId", element: <ExperimentPage /> },
      { path: "model", element: <RequireAdmin><ModelPage /></RequireAdmin> },
      {
        path: "admin",
        element: <RequireAdmin><AdminLayout /></RequireAdmin>,
        children: [
          { index: true, element: <AdminBoardPage /> },
          { path: "agencies", element: <AdminAgenciesPage /> },
          {
            path: "users",
            element: <AdminUsersPage />,
            // Nested rather than a sibling route: AdminUsersPage renders the
            // list plus an <Outlet/>, so navigating to users/:uid overlays
            // the drawer on top of the still-mounted list instead of
            // replacing it with a standalone detail page. `overlay` tells the
            // routed pane's scroll handling that the list is still the page.
            children: [{ path: ":uid", element: <AdminUserDetailPage />, handle: { overlay: true } }],
          },
          { path: "ops", element: <AdminOpsPage /> },
          { path: "ask", element: <AdminAskOpsPage /> },
          { path: "usage", element: <AdminUsagePage /> },
          { path: "architecture", element: <AdminArchitecturePage /> },
          { path: "audit", element: <AdminAuditPage /> },
          { path: "flags", element: <AdminFlagsPage /> },
          { path: "transfers", element: <AdminTransfersPage /> },
          { path: "corridors", element: <AdminCorridorsPage /> },
          { path: "experiments", element: <AdminExperimentsPage /> },
          { path: "ridership", element: <AdminRidershipPage /> },
        ],
      },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);

// Mounting waits for the active language's strings so the first paint is
// already translated. If they can't be fetched even after retries, a reload
// notice replaces an app that would show bare keys everywhere. Falling back
// to the other language is not attempted: whatever blocked one chunk (the
// network, a deploy that removed old chunks) blocks the other too, and
// switching would overwrite the visitor's stored language choice.
void i18nReady.then((stringsLoaded) => {
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      {stringsLoaded ? (
        <QueryClientProvider client={queryClient}>
          <ToastProvider>
            <BannerDismissalsProvider>
              <RouterProvider router={router} />
            </BannerDismissalsProvider>
          </ToastProvider>
        </QueryClientProvider>
      ) : (
        <LocaleUnavailable />
      )}
    </React.StrictMode>,
  );
});
