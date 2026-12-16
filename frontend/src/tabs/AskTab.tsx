/**
 * AskTab — conversational analytics interface for an agency.
 *
 * Manages thread selection, filter context, message dispatch, and scroll
 * behaviour for the Ask feature. Until the open thread (if any) has a step,
 * it shows the landing: the analyses to start, beside the
 * {@link ThreadSidebar} history. Once it has, its messages, with a sticky
 * {@link QuestionDock} at the bottom. Handles anonymous-to-authenticated
 * conversation migration on first login.
 *
 * Message rendering lives in ./ask/ (MessageList, RichResult, FollowupChipsRow).
 */
import { use, useState, useRef, useEffect, useEffectEvent, useId } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  useConversation,
  useCreateConversation,
  useAppendMessage,
  useMigrateAnon,
  useIsAuthenticated,
  useIsLlmApproved,
  useThreadFilter,
  useFollowup,
  useFollowupEnabled,
} from "../api/hooks";
import { useFeatureOn } from "../api/config";
import { DataEndContext, isoDaysBefore, useScope } from "../api/scope";
import { useRouteNames } from "../api/useRouteNames";
import { useAgencyId } from "../api/useAgencyId";
import { conversationsAnon } from "../api/conversationsAnon";
import type { FilterCtx } from "../api/types";
import { ThreadSidebar } from "../components/ThreadSidebar";
import { ScopeBar } from "../components/scope/ScopeBar";
import { QuestionDock } from "../components/QuestionDock";
import { buildCardTemplates, defaultsFor, type CardSubmission, type CardTemplate } from "../components/askCardTemplates";
import { ErrorBanner } from "../components/ErrorBanner";
import { Skeleton } from "../components/Skeleton";
import { PageHeader } from "../components/ui/PageHeader";
import {
  notebookScope,
  patchThreadFilter,
  rangeCtxToFilterCtx,
  rerunFilter,
  resolvedFilterCtx,
  splitNotebookPatch,
  THREAD_SCOPE_APPLIED,
} from "./ask/filterCtx";
import { InvestigationCanvas } from "./ask/InvestigationCanvas";
import { FollowupChipsRow } from "./ask/FollowupChipsRow";
import { AskLandingCards } from "./ask/AskLandingCards";
import { notebookConditions } from "./ask/notebookConditions";
import type { NextStepAction } from "./ask/nextStepChips";
import { useInvestigationLocation } from "./ask/useInvestigationLocation";
import "./ask/landing.css";

/** Runs `run` and reports a rejection through `onError` instead of letting it
 *  escape as an unhandled rejection. It sits outside the component because the
 *  React Compiler skips a component whose `try` holds a conditional
 *  expression. */
async function settle(run: () => Promise<void>, onError: (error: unknown) => void): Promise<void> {
  try {
    await run();
  } catch (error) {
    onError(error);
  }
}

export function AskTab() {
  const { t } = useTranslation();
  const id = useAgencyId();
  const navigate = useNavigate();
  const [rangeCtx, updateUrlScope] = useScope();
  const routeNames = useRouteNames(id);

  // ── Thread state ──────────────────────────────────────────────────────────
  const [activeId, setActiveId] = useInvestigationLocation();
  const historyId = useId();

  // The dock's composing state, lifted so a thread switch can clear it.
  const [composingId, setComposingId] = useState<string | null>(null);
  const [values, setValues] = useState<Record<string, unknown>>({});
  // Free-text follow-up draft, lifted so it survives FollowupChipsRow's
  // unmount while a follow-up request is in flight (row is hidden during
  // followup.isPending below).
  const [followupDraft, setFollowupDraft] = useState("");
  // The last failed attempt to create a thread, save its filter, or add a
  // question to it. `retry` is null when there is nothing to re-run;
  // otherwise it holds the submission to run again and the thread it already
  // has, if any.
  const [dispatchFailure, setDispatchFailure] = useState<{
    error: unknown;
    retry: { submission: CardSubmission; convId: string | null } | null;
  } | null>(null);
  // buildCardTemplates() returns static title_key/param specs (i18n-agnostic;
  // labels are translated later via t()), so it's cheap and safe to call
  // directly on every render — no useMemo (see AGENTS.md).
  const templates = buildCardTemplates();

  // ── Hooks ─────────────────────────────────────────────────────────────────
  const authed = useIsAuthenticated();
  const llmApproved = useIsLlmApproved();
  const migrateAnon = useMigrateAnon(id ?? 0);
  const migratedRef = useRef(false);

  // Anon → authed migration: fire once when an authenticated user actually has
  // local threads to import. Gating on the local count (not just a ref) means a
  // remount on agency switch can't re-fire it once localStorage has been cleared.
  const migrateIfNeeded = useEffectEvent(() => {
    if (!migratedRef.current && id != null && conversationsAnon.exportAll().length > 0) {
      migratedRef.current = true;
      migrateAnon.mutate();
    }
  });
  useEffect(() => {
    if (authed && id != null) migrateIfNeeded();
  }, [authed, id]);

  const convQuery = useConversation(id ?? 0, activeId);
  const createConv = useCreateConversation(id ?? 0);
  const appendMsg = useAppendMessage(id ?? 0);
  const followup = useFollowup(id ?? 0);
  const followupFlag = useFollowupEnabled(id);
  const llmEnabled = useFeatureOn("llm_enabled");
  // All three must hold: the deployment flag, a usable LLM provider, and this
  // caller's own approval. Without the last, an unapproved caller (the default
  // for every new account) is offered chips whose every submission 403s.
  const followupEnabled = followupFlag.data?.enabled === true && llmEnabled && llmApproved;

  // ── Filter context (derived, no sync effects) ─────────────────────────────
  // An open thread's filter is its stored one: each edit is saved as it is
  // made and shown at once through the conversation's cached copy
  // (`useThreadFilter`), so what the scope bar shows is what the thread's saves
  // leave it with. With no thread open, an edit stays on this screen and
  // seeds the next new thread; before any edit, that is the URL's scope.
  const threadFilter = useThreadFilter(id ?? 0);
  const [newThreadFilter, setNewThreadFilter] = useState<FilterCtx | null>(null);
  const storedFc = convQuery.data?.conversation?.filter_ctx;
  const dataEnd = use(DataEndContext);
  const filterCtx: FilterCtx = activeId
    ? storedFc
      ? resolvedFilterCtx(storedFc, dataEnd)
      : rangeCtxToFilterCtx(rangeCtx)
    : (newThreadFilter ?? rangeCtxToFilterCtx(rangeCtx));
  function handleFilterChange(next: FilterCtx) {
    if (activeId) threadFilter.save(activeId, next);
    else setNewThreadFilter(next);
  }
  // Waiting for a thread's saves before a dispatch counts as busy, so a
  // second press cannot send the question twice.
  const [flushing, setFlushing] = useState(false);
  const dispatching = useRef(false);

  const scrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: 0 });
  }, [convQuery.data?.messages]);

  // ── Event handlers ────────────────────────────────────────────────────────

  function handleSelectThread(threadId: string | null) {
    setActiveId(threadId);
    setNewThreadFilter(null);
    setFollowupDraft("");
    followup.reset();
    setDispatchFailure(null);
    // A template left composing must not open the next thread's dock with
    // the last thread's choices in it.
    setComposingId(null);
    setValues({});
  }

  const handleNewThread = () => handleSelectThread(null);

  // `createdConvId` is set only by a retry after the thread was created and
  // adding the question to it failed: the retry must append to that thread,
  // not create a second one.
  // `filter` is set only by a re-run that saved new conditions this same
  // event, which the render's `filterCtx` does not hold yet.
  async function handleCardSubmit(
    submission: CardSubmission,
    createdConvId: string | null = null,
    filter: FilterCtx | null = null,
  ) {
    if (id == null || dispatching.current) return;
    dispatching.current = true;
    // dispatchCard reports its own failures through `settle` and never throws.
    await dispatchCard(submission, createdConvId, filter ?? filterCtx);
    dispatching.current = false;
    setFlushing(false);
  }

  async function dispatchCard(submission: CardSubmission, createdConvId: string | null, filter: FilterCtx) {
    if (id == null) return;
    const { tool, args, user_summary } = submission;
    setDispatchFailure(null);
    const failWith = (convId: string | null) => (error: unknown) =>
      setDispatchFailure({ error, retry: { submission, convId } });

    await settle(async () => {
      let convId = createdConvId ?? activeId;
      // The authed path's backend reads the *persisted* filter_ctx, so the
      // thread's saves land before the dispatch. If the last one failed, the
      // error surfaces with a retry that repeats this whole submission, and
      // nothing is asked under the old filter.
      if (convId !== null) {
        setFlushing(true);
        await threadFilter.flush(convId);
      }

      if (convId === null) {
        const created = await createConv.mutateAsync({
          title: user_summary.slice(0, 60),
          filter_ctx: filter,
        });
        convId = created.conversation_id;
        setActiveId(convId);
        // The new conversation was created with the visible filter; drop the
        // no-thread edit so the derived ctx now reads from the conversation.
        setNewThreadFilter(null);
      }

      appendMsg.mutate(
        { conversationId: convId, tool, args, user_summary, filter_ctx: filter },
        { onError: failWith(convId) },
      );
    }, failWith(createdConvId));
  }

  const busy = appendMsg.isPending || createConv.isPending || flushing;

  function handleChipTap(tpl: CardTemplate) {
    if (busy) return;
    if (composingId === tpl.id) {
      setComposingId(null);
      setValues({});
      return;
    }
    setComposingId(tpl.id);
    setValues(defaultsFor(tpl));
  }

  function handleValueChange(name: string, next: unknown) {
    setValues((prev) => ({ ...prev, [name]: next }));
  }

  function handleRunComplete() {
    setComposingId(null);
    setValues({});
  }

  function handleNextStep(action: NextStepAction) {
    if (action.kind === "rerun") {
      if (dispatching.current) return;
      const next = rerunFilter(filterCtx, action.conditions, action.patch, dataEnd);
      handleFilterChange(next);
      void handleCardSubmit({ tool: action.tool, args: action.args, user_summary: action.summary }, null, next);
      return;
    }
    if (action.kind === "map") {
      if (id != null) navigate(`/agencies/${id}/live?routes=${encodeURIComponent(action.route)}`);
      return;
    }
    if (action.kind === "compare_previous") {
      // "先々週と比べる" -- re-run the same tool with the window shifted back
      // two weeks, as its own new step in the thread (never mutates the
      // original answer, so both remain in the history).
      const fromDate = action.args.from_date;
      const toDate = action.args.to_date;
      if (typeof fromDate !== "string" || typeof toDate !== "string") return;
      handleCardSubmit({
        tool: action.tool,
        args: { ...action.args, from_date: isoDaysBefore(fromDate, 14), to_date: isoDaysBefore(toDate, 14) },
        user_summary: t("ask.evidence.chip.compare_previous"),
      });
    }
  }

  // ── Derived state ─────────────────────────────────────────────────────────

  const messages = convQuery.data?.messages ?? [];
  const hasMessages = messages.length > 0;
  const unavailable = activeId !== null && !convQuery.isPending && (convQuery.isError || !convQuery.data);

  // The thread's own conditions, not the URL's: a new thread starts from the
  // screen's scope, and each change saves to the thread.
  const scope = notebookScope(filterCtx, activeId ? null : rangeCtx, dataEnd);
  const conditions = notebookConditions(scope, {
    t,
    agencyName: routeNames.agencyName ?? "",
    routeLabel: routeNames.format,
    routeGroup: (code) => routeNames.data.get(code),
  });

  // ── Render ────────────────────────────────────────────────────────────────

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        height: "100%",
        minHeight: 0,
      }}
    >
      {activeId !== null && (
        <button type="button" className="btn btn--ghost btn--sm ask-back" onClick={handleNewThread}>
          <span aria-hidden="true">← </span>
          {t("ask.workspace.investigations")}
        </button>
      )}
      <PageHeader title={t("nav.ask")} subtitle={t("ask.landing.question")} className="ask-page-header" />
      {(activeId === null || storedFc) && <p className="ask-conditions">{conditions}</p>}

      {/* ── Main area ────────────────────────────────────────────────────── */}
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          height: "100%",
          minHeight: 0,
          overflow: "hidden",
        }}
      >
        <ScopeBar
          source={{
            scope,
            update: (patch) => {
              const { thread, url } = splitNotebookPatch(patch);
              handleFilterChange(patchThreadFilter(filterCtx, thread, dataEnd));
              if (!activeId && Object.keys(url).length > 0) updateUrlScope(url);
            },
          }}
          applied={THREAD_SCOPE_APPLIED}
          actions={false}
          disabled={busy}
        />

        {dispatchFailure && (
          <div style={{ padding: "8px 16px 0", flexShrink: 0 }}>
            <ErrorBanner
              error={dispatchFailure.error}
              onRetry={
                dispatchFailure.retry
                  ? () => void handleCardSubmit(dispatchFailure.retry!.submission, dispatchFailure.retry!.convId)
                  : undefined
              }
            />
          </div>
        )}

        {/* ── Scrollable thread area ─────────────────────────────────────── */}
        <div
          ref={scrollRef}
          style={{
            flex: 1,
            minHeight: 0,
            overflowY: "auto",
            padding: "12px 16px",
            scrollbarGutter: "stable",
          }}
        >
          {activeId !== null && convQuery.isPending ? (
            // A selected thread shows a skeleton until its messages load: the
            // empty-state hint would otherwise read 'start a new conversation'
            // while a saved thread is still fetching.
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <Skeleton height={64} />
              <Skeleton height={120} />
              <Skeleton height={64} style={{ alignSelf: "flex-end", width: "60%" }} />
            </div>
          ) : unavailable ? (
            <div role="status">
              <p>{t("ask.workspace.unavailable")}</p>
              <button type="button" onClick={() => void convQuery.refetch()}>{t("ask.workspace.retry")}</button>
            </div>
          ) : hasMessages ? (
            <InvestigationCanvas
              key={`${id}:${activeId}`}
              agencyId={id ?? 0}
              agencyName={routeNames.agencyName ?? ""}
              routeGroup={(code) => routeNames.data.get(code)}
              messages={messages}
              formatRoute={routeNames.format}
              onStepChange={() => scrollRef.current?.scrollTo({ top: 0 })}
              onChip={handleNextStep}
            >
              {({ messages: contextMessages, focus }) => <>
              {(appendMsg.isPending || followup.isPending) && (
                <div
                  role="status"
                  aria-live="polite"
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: "var(--space-3)",
                    padding: 12,
                    color: "var(--text-tertiary)",
                    fontSize: "var(--text-sm)",
                  }}
                >
                  {t("ask.thinking")}
                  <div aria-hidden="true" style={{ display: "flex", flexDirection: "column", gap: "var(--space-1)" }}>
                    <Skeleton width={96} height={8} />
                    <Skeleton width={64} height={8} />
                  </div>
                </div>
              )}

              {/* Follow-up chips pinned after the latest message so the
                  conversation can continue indefinitely. Each follow-up is
                  grounded on the most recent tool result (not on prior LLM
                  answers) to avoid compounding LLM errors. */}
              {followupEnabled && !followup.isPending && !appendMsg.isPending && (
                <FollowupChipsRow
                  messages={contextMessages}
                  focus={focus}
                  compact
                  t={t}
                  onFollowup={(ctxMsgId, question, isDraft, rowIndex) => {
                    if (!activeId) return;
                    // Only clear the draft if this submission *was* the draft --
                    // a canned chip prompt shouldn't wipe text the user is
                    // still composing.
                    followup.mutate(
                      { conversationId: activeId, contextMessageId: ctxMsgId, contextRowIndex: rowIndex, question },
                      { onSuccess: () => isDraft && setFollowupDraft("") },
                    );
                  }}
                  draftValue={followupDraft}
                  onDraftChange={setFollowupDraft}
                  error={followup.isError ? followup.error : null}
                  maxChars={followupFlag.data?.max_question_chars}
                />
              )}
              </>}
            </InvestigationCanvas>
          ) : (
            <>
              {activeId !== null && <p className="ask-no-questions">{t("ask.workspace.no_questions")}</p>}
              <div className="ask-landing">
                <div className="ask-landing-main">
                  {id != null && (
                    <AskLandingCards
                      templates={templates}
                      agencyId={id}
                      onSubmit={(submission) => void handleCardSubmit(submission)}
                      routeName={routeNames.format}
                      busy={busy}
                      scopeRoutes={scope.routes}
                    />
                  )}
                </div>
                {id != null && (
                  <section className="ask-landing-history" aria-labelledby={historyId}>
                    <h2 id={historyId}>{t("ask.workspace.investigations")}</h2>
                    <p className="ask-landing-hint">{t("ask.landing.history_hint")}</p>
                    <ThreadSidebar agencyId={id} activeId={activeId} onSelect={handleSelectThread} />
                  </section>
                )}
              </div>
            </>
          )}
        </div>

        {hasMessages && id != null && !unavailable && (
          <details className="ask-tool-menu" open={composingId !== null}>
            <summary>{t("ask.workspace.new_analysis")}</summary>
            <QuestionDock
              agencyId={id}
              busy={busy}
              onSubmit={handleCardSubmit}
              composingId={composingId}
              values={values}
              onChipTap={handleChipTap}
              onValueChange={handleValueChange}
              onRunComplete={handleRunComplete}
              scopeRoutes={scope.routes}
            />
          </details>
        )}
      </div>
    </div>
  );
}
