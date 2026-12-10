import { ActivityStrip } from "./ActivityStrip";
import { FeedHealthBanner } from "./FeedHealthBanner";

/**
 * The notices above the routed page: the feed-health banner, then the activity
 * strip. Scoped to the content area, not the whole app shell: they are about
 * the agency data being viewed, not app-wide chrome, so they don't span above
 * the sidebar.
 */
export function NoticeStack({ focused }: { focused: boolean }) {
  return (
    <div className="app-notice-stack">
      {!focused && <FeedHealthBanner />}
      <ActivityStrip />
    </div>
  );
}
