import { ActivityStrip } from "./ActivityStrip";
import { FeedHealthBanner } from "./FeedHealthBanner";

/**
 * The notices above the routed page: the feed-health banner, then the activity
 * strip. Scoped to the content area, not the whole app shell: they are about
 * the agency data being viewed, not app-wide chrome, so they don't span above
 * the sidebar.
 *
 * A focused tab hides the banner rather than unmounting it, so its query keeps
 * its state across a visit to one.
 */
export function NoticeStack({ focused }: { focused: boolean }) {
  return (
    <div className="app-notice-stack">
      <FeedHealthBanner hidden={focused} />
      <ActivityStrip />
    </div>
  );
}
