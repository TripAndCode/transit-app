#!/usr/bin/env python3
"""Recaptures every screenshot in frontend/public/user-manual/{en,ja}.md
against the real running app, so the manual can be refreshed by running one
command instead of by hand, scene by scene -- the manual's screenshots have
no automated staleness check, so a UI change can drift out from under them
indefinitely otherwise.

Requires, in order:
  1. A production build served at --base (default http://localhost:8000,
     i.e. `cd frontend && npm run build && cd .. && make bake`, then a
     running `make serve`/uvicorn backend), so the manual shows the bundle
     a deployment actually serves.
  2. Agency 1 holding real data.

The manual is captured signed out, matching how a first-time visitor
actually sees it; every reader screen serves a signed-out visitor, so the
run needs no sign-in and no flag.

Usage:
    poetry run python scripts/capture_user_manual_screenshots.py [--locale ja|en|both] [--base URL]
"""

from __future__ import annotations

import argparse
import re
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import Page, ViewportSize, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

OUT_DIR = Path(__file__).resolve().parent.parent / "frontend" / "public" / "user-manual"
VIEWPORT: ViewportSize = {"width": 1440, "height": 812}
AGENCY_ID = 1
CERTIFICATE_DAYS_BACK = 14
CERTIFICATE_TRIPS_TRIED = 10

# One label per interactive step, per locale -- each is a real accessible
# name or visible string read back from the i18n locale files (never a
# value derived from the current dataset, like a date range, which would
# stop matching the next time this script runs against fresher data).
LABELS = {
    "ja": {
        "hint": "ヒント",
        "on_time": "定時率",
        "agencies_tab": "事業者どうし",
        "viewing_badge": "表示中",
        "ask_card": "遅延の大きい系統：上位5件",
        "returned_data": "取得したデータ",
        "council_tab": "協議会向け報告・遅延の記録",
        "certificate": "遅延の記録（参考）",
        "route_label": "系統",
        "route_placeholder": "系統を検索",
        "no_trips": "この日、この系統のリアルタイムデータはありません。",
        "recorded_stop": "（記録あり）",
        "playback_toggle": "1日の動きを再生",
    },
    "en": {
        "hint": "Hint",
        "on_time": "On-time rate",
        "agencies_tab": "Agencies",
        "viewing_badge": "Viewing",
        "ask_card": "most delayed routes",
        "returned_data": "View returned data",
        "council_tab": "Council report",
        "certificate": "Delay record (for reference)",
        "route_label": "Route",
        "route_placeholder": "Search routes",
        "no_trips": "There is no live-feed data for this route on this day.",
        "recorded_stop": " (recorded)",
        "playback_toggle": "Play the day",
    },
}


def shot(page: Page, name: str, locale: str) -> None:
    path = OUT_DIR / f"{name}.{locale}.png"
    page.screenshot(path=str(path))
    print(f"wrote {path}")


def assert_dashboard(page: Page) -> None:
    """Fails loudly if the signed-out session landed on the sign-in or
    welcome page instead of the dashboard, rather than silently capturing and
    shipping that as a scene: a server that sends a signed-out reader away
    would corrupt every screenshot in the same way."""
    path = urlparse(page.url).path
    if path in ("/login", "/welcome"):
        raise RuntimeError(f"the signed-out capture was sent to {path} instead of the dashboard")
    page.locator("[aria-label='Account menu'], [aria-label='アカウントメニュー']").first.wait_for(
        state="visible", timeout=15_000
    )


def first_route_code(page: Page, agency: str) -> str:
    """The top-ranked route on the delay-ranking report, read live off the
    page rather than a hardcoded code -- next time this runs, that week's
    top route will likely differ, and a code that no longer has any
    certificate-eligible departure would otherwise abort the whole run."""
    page.goto(f"{agency}/routes")
    page.wait_for_load_state("networkidle")
    row = page.locator("table tbody tr").first
    row.wait_for(timeout=15_000)
    # A row shows the route's readable label, not its code; the code is the
    # last path segment of the row's link to the route page.
    link = row.locator("a[href*='/routes/']")
    if link.count() == 0:
        raise RuntimeError(f"the top ranking row has no route link: {row.inner_text()!r}")
    href = link.first.get_attribute("href") or ""
    match = re.search(r"/routes/([^/?#]+)", href)
    if not match:
        raise RuntimeError(f"could not read a route code from the ranking row's link: {href!r}")
    return unquote(match.group(1))


def choose_certificate_record(page: Page, labels: dict[str, str]) -> None:
    """Walk the delay record's date, trip and stop steps to a stop with a
    recorded departure, so the shot shows a record rather than a prompt.

    The newest day can lack live data for the chosen route, so the date steps
    back a day at a time until the route has trips; a trip whose stops carry
    no recorded departure gives way to the next one."""
    day_input = page.locator(".cert-lookup input[type=date]")
    selects = page.locator(".cert-lookup select")
    no_trips = page.get_by_text(labels["no_trips"], exact=True)
    newest = date.fromisoformat(day_input.input_value())
    for back in range(CERTIFICATE_DAYS_BACK):
        if back:
            day_input.fill((newest - timedelta(days=back)).isoformat())
            page.wait_for_timeout(300)
        selects.first.or_(no_trips).wait_for(timeout=30_000)
        if selects.count() == 0:
            continue
        trip_values = [option.get_attribute("value") for option in selects.first.locator("option").all()[1:]]
        for trip in trip_values[:CERTIFICATE_TRIPS_TRIED]:
            selects.first.select_option(value=trip)
            try:
                selects.nth(1).wait_for(timeout=20_000)
            except PlaywrightTimeoutError:
                continue
            recorded = selects.nth(1).locator("option", has_text=labels["recorded_stop"])
            if recorded.count():
                selects.nth(1).select_option(value=recorded.first.get_attribute("value"))
                # Typing the date leaves its field focused and a segment highlighted.
                page.evaluate("document.activeElement?.blur()")
                return
    raise RuntimeError(f"no recorded departure on the chosen route in the last {CERTIFICATE_DAYS_BACK} days")


def new_capture_context(browser, locale: str):
    """A browser context in *locale*, with the help hint and Pulse's tour already dismissed and
    the feed-health banner and the freshness chip's stale dot hidden: they reflect
    the capture data's state, not the screen being documented. The banner's
    dismissal lives in page state, so it is hidden by its `data-shell-banner`
    attribute instead."""
    ctx = browser.new_context(viewport=VIEWPORT, reduced_motion="reduce")
    ctx.add_init_script(
        f"window.localStorage.setItem('app.locale', '{locale}');"
        "window.localStorage.setItem('help_hint_dismissed', '1');"
        "window.localStorage.setItem('transit.pulseTourSeen', '1');"
        "document.addEventListener('DOMContentLoaded', () => {"
        "  const style = document.createElement('style');"
        "  style.textContent = '[data-shell-banner], .data-freshness__dot { display: none !important; }';"
        "  document.head.appendChild(style);"
        "});"
    )
    return ctx


def capture(base: str, locale: str) -> None:
    L = LABELS[locale]
    with sync_playwright() as p:
        browser = p.chromium.launch()

        # 01: fresh context -- no agency chosen yet.
        ctx = new_capture_context(browser, locale)
        page = ctx.new_page()
        page.goto(f"{base}/")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(500)
        shot(page, "01-agency-select", locale)
        ctx.close()

        # Every other scene: agency already chosen via the URL.
        ctx = new_capture_context(browser, locale)
        page = ctx.new_page()
        agency = f"{base}/agencies/{AGENCY_ID}"
        route_code = first_route_code(page, agency)

        page.goto(f"{agency}/pulse")
        page.wait_for_load_state("networkidle")
        assert_dashboard(page)
        page.wait_for_timeout(500)
        shot(page, "02-pulse", locale)

        # 03: scope bar, period popover open. The period is the bar's first
        # control (period, days, time, routes, ...) -- located by that stable
        # structural position, never by its rendered text, which is the
        # dataset's own date range and moves every time this script runs.
        page.locator(".scope-bar__control").first.click()
        page.wait_for_timeout(400)
        shot(page, "03-scope-bar", locale)
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)

        page.goto(f"{agency}/routes")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(500)
        shot(page, "05-routes-ranking", locale)

        # 08: the Routes table sorted by on-time rate.
        page.get_by_role("button", name=L["on_time"], exact=True).click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(500)
        shot(page, "08-routes-ontime", locale)

        page.goto(f"{agency}/time")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(500)
        shot(page, "07-time-trend", locale)

        # 06: the report-list hint popover, beside the list a report screen
        # opens with.
        page.get_by_label(L["hint"]).first.click()
        page.wait_for_timeout(400)
        shot(page, "06-reports-hint", locale)
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)

        page.goto(f"{agency}/why")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(500)
        shot(page, "09-why", locale)

        # 10: compare -> agencies tab, waiting for the ranked table (not
        # just the tab switch) to actually render.
        page.goto(f"{agency}/compare")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(300)
        page.get_by_text(L["agencies_tab"], exact=True).first.click()
        page.get_by_text(L["viewing_badge"], exact=True).first.wait_for(timeout=15_000)
        page.wait_for_timeout(300)
        shot(page, "10-compare-agencies", locale)

        # 11: live map. Prefer a populated replay of the latest observed
        # day over the live feed's own instant, which can be quiet at
        # capture time and would otherwise ship an empty map that neither
        # matches the manual's own description of it nor demonstrates
        # anything about how markers render.
        page.goto(f"{agency}/live")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)
        empty_state = page.locator(".ops-map__empty")
        if empty_state.count() > 0:
            empty_state.get_by_text(L["playback_toggle"], exact=False).first.click()
            page.wait_for_timeout(1500)
            # Jump the scrubber past the service day's start (where there is
            # rarely any service yet) to a mid-afternoon frame, instead of
            # waiting out real-time autoplay to get there.
            scrubber = page.locator("input.scrub-input")
            if scrubber.count() > 0:
                max_index = int(scrubber.get_attribute("max") or 0)
                if max_index > 0:
                    scrubber.fill(str(int(max_index * 0.65)))
                    page.wait_for_timeout(1500)
        shot(page, "11-live", locale)

        page.goto(f"{agency}/ask")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(500)
        shot(page, "12-ask-landing", locale)

        # 13: answer a ready-made question, waiting for the real result
        # (not just the loading state) before capturing.
        page.get_by_text(L["ask_card"], exact=False).first.click()
        page.get_by_text(L["returned_data"], exact=False).first.wait_for(timeout=20_000)
        page.wait_for_timeout(300)
        shot(page, "13-ask-answer", locale)

        # 15: the delay record's four steps through to a record -- the same
        # top-ranked route read off the ranking report earlier, then the
        # first trip and stop its own data records a departure for.
        page.goto(f"{agency}/reports")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(300)
        page.get_by_text(L["council_tab"], exact=False).first.click()
        page.wait_for_timeout(300)
        page.get_by_text(L["certificate"], exact=True).first.click()
        page.wait_for_timeout(500)
        page.get_by_label(L["route_label"], exact=True).click()
        page.wait_for_timeout(300)
        page.get_by_placeholder(L["route_placeholder"], exact=False).fill(route_code)
        page.wait_for_timeout(500)
        option = page.get_by_role("option").first
        option.wait_for(timeout=15_000)
        option.click()
        choose_certificate_record(page, L)
        page.wait_for_timeout(500)
        shot(page, "15-reports-certificate", locale)

        ctx.close()
        browser.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--locale", choices=["ja", "en", "both"], default="both")
    parser.add_argument("--base", default="http://localhost:8000")
    args = parser.parse_args()
    locales = ["ja", "en"] if args.locale == "both" else [args.locale]
    for locale in locales:
        capture(args.base, locale)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
