import { getMergedCellFocus } from "./excelMergeLookup.js";
import WorkbenchIcon from "./WorkbenchIcon.jsx";
import useGridGeometry from "./useGridGeometry.js";
import useGridFill from "./useGridFill.js";
import usePersonalFreeze from "./personalFreeze.js";
import { autoFitOperations } from "./gridAutoFit.js";
import { contextualPrompts } from "./contextualPrompts.js";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Canvas, Rect, Text } from "fabric";
import { useWorkbooks, WorkbookNavigation, WorkbookTabs, TemplateOption } from "./workbooks/Workbook.jsx";
import GridEditToolbar from "./GridEditToolbar.jsx";
import GridNameBox from "./GridNameBox.jsx";
import SelectionStatusBar from "./SelectionStatusBar.jsx";
import { historyCandidates, isCommittedChange } from "./humanHistory.js";
import { submitReviewedChange } from "./changeSubmission.js";
import "./userWorkspace.css";
import TableNavigation, { useNavigationHistory } from "./TableNavigation.jsx";
import useGridEditing, { getGridCellColumn } from "./useGridEditing.js";
import { applyGridView } from "./gridEditing.js";
import AgentProgress from "./AgentProgress.jsx";
import LargeImport from "./largeTables/LargeImport.jsx";
import LargeTableReader, { needsReader } from "./LargeTableReader.jsx";
import { loadInitialWorkspace, loadTableEnvelope } from "./tableLoading.js";
import {
  API_BASE,
  acceptWorkspaceInviteV2,
  acquireTableEditLeaseV2,
  commitChangeSetV2,
  createWorkspaceInviteV2,
  createChangeSetV2,
  createUndoChangeSetV2,
  createRedoChangeSetV2,
  deleteTableV2,
  deleteWorkspaceV2,
  discardPreviewV2,
  exportTableExcelV2,
  bootstrapTableV2,
  getDebugConversationTraceV2,
  getDebugPreviewDiffV2,
  getDebugWorkspaceStateV2,
  getHistoryV2,
  getAuthSession,
  getHostedAgentRuntimeV2,
  getChangeSetV2,
  getTableEditLeaseV2,
  getTableVersionV2,
  getPreviewDiffPageV2,
  getWorkspaceContextV2,
  listExcelImportAuditEventsV2,
  listTablesV2,
  listWorkspaceMembersV2,
  listWorkspacesV2,
  logoutAccount,
  updateAccountProfile,
  previewExcelImportV2,
  preflightExcelImportV2,
  publishExcelImportPlanV2,
  getPreviewSummaryV2,
  previewTransactionV2,
  getPreviewWindowV2,
  getTableV2,
  replayTableV2,
  reviewChangeSetV2,
  removeWorkspaceMemberV2,
  renewTableEditLeaseV2,
  runDebugTestcaseV2,
  runHostedAgentChatV2,
  setApiClientAuth,
  releaseTableEditLeaseV2,
  switchTableV2,
  subscribeTableEventsV2,
  updateWorkspaceMemberV2,
} from "./api.js";
import AccountDialog from "./AccountDialog.jsx";
import CollectionFormDialog from "./CollectionFormDialog.jsx";
import GridResizeHandle from "./GridResizeHandle.jsx";
import SafeMarkdown from "./SafeMarkdown.jsx";
import SelectionStructureActions from "./SelectionStructureActions.jsx";
import SpreadsheetFormulaBar from "./SpreadsheetFormulaBar.jsx";
import { registerAITableWebMcpTools } from "./webmcpTools.js";
import {
  canExportExcelForRole,
  formatExcelExportError,
  parseExcelExportFilename,
  triggerExcelBlobDownload,
} from "./excelExport.js";
import { buildDemoTable, DEMO_TABLE_ID } from "./demoTable.js";
import {
  getHomeUrl,
  clearLocalSessionSignedOut,
  isLocalSessionSignedOut,
  markLocalSessionSignedOut,
  redirectToLogin,
  redirectToRegistration,
} from "./authGate.js";

import {
  MAX_EXCEL_IMPORT_BYTES,
  QUICK_ACTIONS,
  DEBUG_TABS,
  AGENT_CONFIG_STORAGE_KEY,
  EXCEL_IMPORT_COLUMN_TYPES,
  DEFAULT_AGENT_CONFIG,
  HOSTED_AGENT_LABEL,
  HOSTED_AGENT_STATUS,
  UI_TEXT,
  ACTION_TEXT,
} from "./appConfig.js";

import {
  nextTxId,
  getOrCreatePlanApplyTxId,
  buildAgentRetryKey,
  getOrCreateAgentRetryRequestId,
  clearAgentRetryRequestId,
  readAgentConfig,
  writeAgentConfig,
  readEnvelope,
  isEnvelopeSuccess,
  shouldRetainPendingPlanAfterApply,
  getPlanContextMismatchForContext,
  makeClientEnvelope,
  prettyJson,
} from "./appRuntime.js";

import {
  buildExcelImportSheetOption,
  saveCurrentExcelImportSheetOption,
  applyExcelImportSheetOption,
  getExcelImportDecisionKey,
} from "./excelImportDraft.js";

import {
  getOrderedColumns,
  getCellMap,
  getVisibleRows,
  getAutoFilter,
  getExcelDataRange,
  getMergedCells,
  getExcelHyperlinks,
  getExcelDataValidations,
  getExcelComments,
  getExcelImages,
  getExcelCharts,
  getExcelPivotTables,
  getCellHyperlink,
  getCellComment,
  getCellImages,
  getCellCharts,
  getCellPivotTables,
  getExcelCellDomId,
  getSafeHyperlinkHref,
  getHyperlinkDisplayHint,
  getExcelRowIndex,
  getExcelColumnIndex,
  getCellDataValidation,
  formatDataValidationTitle,
  formatDataValidationUnsupportedSource,
  getDataValidationOptions,
} from "./excelTableModel.js";

import {
  normalizeExcelValidationFormulaValue,
  parseExcelValidationNumber,
  buildExcelValidationUtcDate,
  parseExcelValidationDate,
  parseExcelValidationTime,
  compareExcelValidationValue,
  parseExcelCustomValidationLiteral,
  excelUtcDateToSerial,
  parseExcelValueDateTimeNumber,
  parseExcelDateValueNumber,
  parseExcelTimeValueNumber,
  parseExcelDateTimeFunctionComparisonNumber,
  parseExcelValueNumber,
  compareExcelCustomValidationValue,
  splitExcelFormulaArgs,
  evaluateExcelCustomValidationExpression,
  evaluateBasicExcelCustomValidationFormula,
  describeExcelValidationRule,
  formatExcelValidationFailureMessage,
  validateExcelDataValidationValue,
  getExcelValidationFailure,
} from "./excelValidation.js";

import {
  formatExcelCommentTitle,
  getCellCommentPreview,
  formatExcelImagesTitle,
  getCellImageThumbnail,
  formatExcelChartsTitle,
  getCellChartPreview,
  formatChartTypeLabel,
  formatExcelPivotTablesTitle,
  getCellPivotTablePreview,
  joinCellTitles,
  getMergedCellRenderInfo,
} from "./excelCellPresentation.jsx";

import {
  getAutoFilterColumns,
  applyExcelColumnFilters,
  compareExcelCellValues,
  getPreviewColumns,
  getPreviewRows,
  formatValue,
  renderCellValue,
} from "./excelGridData.jsx";

import {
  isHexColor,
  FONT_FAMILY_BY_EXCEL_NAME,
  getSafeFontFamily,
  getBorderSideCss,
  getDiagonalBorderImage,
  getFillPatternStyle,
  getColumnWidthStyle,
  GRID_HEADER_HEIGHT_PX,
  GRID_ROW_HEADER_WIDTH_PX,
  GRID_DEFAULT_ROW_HEIGHT_PX,
  GRID_DEFAULT_COLUMN_WIDTH_PX,
  isExcelWrapText,
  getFreezePane,
  getColumnRenderWidth,
  getRowRenderHeight,
  mergeCellStyles,
  getFrozenColumnLeft,
  getFrozenRowTop,
  getFrozenCellStyle,
  getRowHeightStyle,
  getHiddenColumnCount,
  getHiddenRowCount,
  getFreezePaneLabel,
  getAutoFilterLabel,
} from "./excelGridStyle.js";

import {
  buildGridResizeOperation,
  clampGridResizeValue,
  getGridResizeValue,
} from "./gridResize.js";

import {
  buildInsertRowOperation,
  buildMergeOperation,
  getSelectionMergeAction,
} from "./gridMerge.js";

import {
  formatExcelWarningSummaryValue,
  formatExcelWarningSummary,
  truncateExcelStatusText,
  formatExcelImportWarningsStatus,
  formatExcelImportResultStatus,
  formatExcelImportErrorStatus,
  formatExcelWarningDetail,
  formatBytes,
  formatExcelDiagnosticsItems,
  buildExcelImportDiagnosticsPayload,
  formatImportedAutoFilterSummaries,
  ExcelDiagnosticsSummary,
  formatExcelAuditEventTime,
  formatExcelAuditCountMap,
  formatExcelAuditWindow,
  ExcelImportAuditSummary,
  ExcelImportAuditList,
  ExcelAutoFilterControls,
} from "./excelImportPresentation.jsx";

import {
  getColumnLabel,
  parseValueByColumn,
  humanWriteSet,
  dedupeRefs,
  getRangeFromCells,
} from "./tableInteraction.js";

import {
  parseEmbedConfig,
  detectLang,
  detectPageMode,
  postEmbedEvent,
  getQuickAction,
  buildPlanForAction,
  inferPlanFromPrompt,
  parseCommandPlan,
  buildLiveEmbedUrl,
  buildPageUrl,
  buildExternalAgentHeaders,
  buildExternalAgentRequestBody,
  extractPlanCandidateFromExternalResponse,
  normalizeExternalPlan,
  alignPlanSummaryConfirmationId,
  buildHostedAgentChatHistory,
  getPreviewImpactSummary,
  getPreviewChangeLabel,
  formatPreviewChange,
  buildActionTransactionPayload,
} from "./agentSupport.js";

function getWebMcpConfirmationId(plan) {
  return (
    plan?.changeSetId ||
    plan?.previewEnvelope?.data?.previewRef?.previewId ||
    plan?.previewEnvelope?.data?.previewId ||
    plan?.preview?.previewId ||
    null
  );
}

function waitForWebMcpUiUpdate() {
  return new Promise((resolve) => {
    if (typeof window === "undefined" || typeof window.requestAnimationFrame !== "function") {
      setTimeout(resolve, 0);
      return;
    }
    window.requestAnimationFrame(() => window.requestAnimationFrame(resolve));
  });
}

function SignedOutScreen({ homeUrl, lang }) {
  const copy = (zh, en) => (lang === "zh" ? zh : en);
  return (
    <main className="signed-out-shell">
      <section className="signed-out-card" aria-labelledby="signed-out-title">
        <p className="eyebrow">AITable</p>
        <h1 id="signed-out-title">{copy("你已退出登录", "You are signed out")}</h1>
        <p>{copy("本设备上的工作台访问已结束。", "Workspace access on this device has ended.")}</p>
        <a className="mode-link" href={homeUrl}>{copy("返回首页", "Back to home")}</a>
      </section>
    </main>
  );
}

export default function App() {
  const embedConfig = useMemo(() => parseEmbedConfig(), []);
  const [lang, setLang] = useState(() => detectLang(embedConfig.lang));
  const [isSignedOut, setIsSignedOut] = useState(
    () => isLocalSessionSignedOut() && !embedConfig.token,
  );
  const copy = (zh, en) => (lang === "zh" ? zh : en);
  const switchLanguage = useCallback(() => {
    const nextLang = lang === "zh" ? "en" : "zh";
    setLang(nextLang);
    try {
      window.localStorage.setItem("aitable.locale", nextLang === "en" ? "en" : "zh-CN");
    } catch {
      // The URL still preserves the choice when storage is unavailable.
    }
    const url = new URL(window.location.href);
    url.searchParams.set("lang", nextLang);
    window.history.replaceState(null, "", `${url.pathname}${url.search}${url.hash}`);
  }, [lang]);
  const [tableId, setTableId] = useState(embedConfig.tableId);
  const [workspaceId, setWorkspaceId] = useState(embedConfig.workspaceId);
  const [conversationId, setConversationId] = useState(embedConfig.conversationId);
  const [table, setTable] = useState(null);
  const [history, setHistory] = useState([]);
  const historySessionRef = useRef(`human_${crypto.randomUUID()}`);
  const mutationRetryRef = useRef(null);
  const historyRetryRef = useRef(null);
  const approvalRetryRef = useRef(null);
  const editingDraftsRef = useRef(new Map());
  const [recoverableDraft, setRecoverableDraft] = useState(null);
  const busyLockRef = useRef(false);
  const activeTableRef = useRef(tableId);
  activeTableRef.current = tableId;
  const [previewSummary, setPreviewSummary] = useState(null);
  const [previewWindow, setPreviewWindow] = useState(null);
  const [busy, setBusy] = useState(false);
  const [agentProgress, setAgentProgress] = useState(null);
  const chatListRef = useRef(null);
  const followChatRef = useRef(true);
  useLayoutEffect(() => {
    const list = chatListRef.current;
    if (list && followChatRef.current) list.scrollTop = list.scrollHeight;
  }, [agentProgress]);
  useEffect(() => {
    if (!busy) setAgentProgress(null);
  }, [busy]);
  const [status, setStatus] = useState("Waiting for bootstrap");
  const [authSession, setAuthSession] = useState(null);
  const [accountDialogOpen, setAccountDialogOpen] = useState(false);
  const [error, setError] = useState("");
  const [replayInfo, setReplayInfo] = useState("");
  const [lastEnvelope, setLastEnvelope] = useState(null);
  const [editorValue, setEditorValue] = useState("");
  const [directCellEditor, setDirectCellEditor] = useState(null);
  const [cellSaveState, setCellSaveState] = useState({ tone: "idle", message: "" });
  const [highlightRefs, setHighlightRefs] = useState([]);
  const [overlayTick, setOverlayTick] = useState(0);
  const [selectionAnchor, setSelectionAnchor] = useState(null);
  const [selectionFocus, setSelectionFocus] = useState(null);
  const [gridView, setGridView] = useState({ filters: [], filterJoin: "and", sorts: [] });
  const [isSelecting, setIsSelecting] = useState(false);
  const [gridResizePreview, setGridResizePreview] = useState(null);
  const [inputMode, setInputMode] = useState("natural");
  const [promptValue, setPromptValue] = useState("");
  const [pendingPlan, setPendingPlan] = useState(null);
  const [pageMode, setPageMode] = useState(() => detectPageMode());
  const [stageMode, setStageMode] = useState("preview");
  const [debugTab, setDebugTab] = useState("agent");
  const [executionLog, setExecutionLog] = useState([]);
  const [conversation, setConversation] = useState([]);
  const [userMobileSection, setUserMobileSection] = useState("table");
  const [chatCollapsed, setChatCollapsed] = useState(() => window.matchMedia("(max-width: 1279px)").matches);
  const [reviewFocusTarget, setReviewFocusTarget] = useState(null);
  const reviewHeadingRef = useRef(null);
  const userComposerRef = useRef(null);
  const [contextEpoch, setContextEpoch] = useState(0);
  const [navigationVersion, setNavigationVersion] = useState(() => new URLSearchParams(window.location.search).get("navigation") === "legacy" ? "legacy" : "new");
  const [navigationCollapsed, setNavigationCollapsed] = useState(() => window.matchMedia("(max-width: 1080px)").matches);
  const navigationToggleRef = useRef(null);
  const [navigationRefresh, setNavigationRefresh] = useState(0);
  const [tableSwitchPending, setTableSwitchPending] = useState(false);
  const tableSwitchLock = useRef(false);
  const [workspaceNextOffset, setWorkspaceNextOffset] = useState(null);
  const [workspaceMoreLoading, setWorkspaceMoreLoading] = useState(false);
  const [workspaceMoreError, setWorkspaceMoreError] = useState("");
  const [workspaceDraft, setWorkspaceDraft] = useState(embedConfig.workspaceId);
  const [workspaceOptions, setWorkspaceOptions] = useState([]);
  const [workspaceOptionsStatus, setWorkspaceOptionsStatus] = useState("Loading workspaces...");
  const [tableSearchQuery, setTableSearchQuery] = useState("");
  const [workspaceTables, setWorkspaceTables] = useState([]);
  const [workspaceTablesStatus, setWorkspaceTablesStatus] = useState("Loading tables...");
  const [workspaceSidebarCollapsed, setWorkspaceSidebarCollapsed] = useState(false);
  const [collaborationOpen, setCollaborationOpen] = useState(false);
  const [collectionFormsOpen, setCollectionFormsOpen] = useState(false);
  const [resourceMenuOpen, setResourceMenuOpen] = useState(false);
  const [deleteDialog, setDeleteDialog] = useState(null);
  const [deleteConfirmation, setDeleteConfirmation] = useState("");
  const [deleteStatus, setDeleteStatus] = useState("");
  const [collaborationMembers, setCollaborationMembers] = useState([]);
  const [collaborationRole, setCollaborationRole] = useState(null);
  const [collaborationStatus, setCollaborationStatus] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("editor");
  const [createdInvite, setCreatedInvite] = useState(null);
  const [editLeaseState, setEditLeaseState] = useState(null);
  const [agentSidebarCollapsed, setAgentSidebarCollapsed] = useState(false);
  const [showDevTools, setShowDevTools] = useState(() => Boolean(embedConfig.debug));
  const [agentConfigDraft, setAgentConfigDraft] = useState(() => readAgentConfig());
  const [agentConfig, setAgentConfig] = useState(() => readAgentConfig());
  const [agentDialogOpen, setAgentDialogOpen] = useState(false);
  const [agentConnectionStatus, setAgentConnectionStatus] = useState("idle");
  const [agentConnectionMessage, setAgentConnectionMessage] = useState("");
  const [debugApiResult, setDebugApiResult] = useState(null);
  const [excelImportDialogOpen, setExcelImportDialogOpen] = useState(false);
  const [excelImportDraft, setExcelImportDraft] = useState(null);
  const [excelImportStatus, setExcelImportStatus] = useState("");
  const [excelExporting, setExcelExporting] = useState(false);
  const [excelAuditDialogOpen, setExcelAuditDialogOpen] = useState(false);
  const [excelAuditEvents, setExcelAuditEvents] = useState([]);
  const [excelAuditSummary, setExcelAuditSummary] = useState(null);
  const [excelAuditStatus, setExcelAuditStatus] = useState("");
  const [excelAuditAction, setExcelAuditAction] = useState("");
  const [excelColumnFilters, setExcelColumnFilters] = useState({});
  const excelInputRef = useRef(null);
  const directCellInputRef = useRef(null);
  const directCellEditorRef = useRef(null);
  const directCellCommitRef = useRef(false);
  const resourceMenuRef = useRef(null);
  const agentRetryRequestIdsRef = useRef(new Map());
  const productInitializationStartedRef = useRef(false);
  const [productInitialized, setProductInitialized] = useState(false);
  const hydratedWorkspaceTablesKeyRef = useRef("");
  const tableLoadRequestIdRef = useRef(0);
  const webMcpBridgeRef = useRef(null);

  const isEmbed = embedConfig.isEmbed;
  const embedReadOnly = embedConfig.mode === "view";
  const collaborationReadOnly = Boolean(
    editLeaseState?.required &&
      (editLeaseState.actorRole === "viewer" || !editLeaseState.heldByMe),
  );
  const isReadOnly = embedReadOnly || collaborationReadOnly || tableSwitchPending;
  const canImportExcel = !embedReadOnly && editLeaseState?.actorRole !== "viewer";
  const isTestMode = Boolean(embedConfig.debug);
  const accountUser = authSession?.authKind === "saas" ? authSession.user : null;
  const historyActorId = accountUser?.id || accountUser?.userId || embedConfig.debugUserId || "playground_owner";
  const historyScope = `${historyActorId}:${workspaceId}:${tableId}`;
  const liveHistoryScope = useRef(historyScope);
  liveHistoryScope.current = historyScope;
  const historyActions = useMemo(() => historyCandidates(history, historyActorId, historySessionRef.current), [history, historyActorId, historyScope]);
  const viewerIdentity = accountUser || (!isSignedOut && !isEmbed && embedConfig.debugUserId
    ? {
        displayName: embedConfig.debugUserId,
        email: copy("本地调试身份", "Local development identity"),
        isDebug: true,
      }
    : null);
  const canAccountActions = Boolean(viewerIdentity);
  const isGuest = authSession?.authKind === "guest";
  const currentWorkspaceRole =
    editLeaseState?.actorRole ||
    workspaceOptions.find((item) => item?.workspaceId === workspaceId)?.role ||
    null;
  const canExportExcel = canExportExcelForRole({
    role: currentWorkspaceRole,
    isGuest,
  });
  const canManageCollectionForms = !isGuest && ["owner", "editor"].includes(currentWorkspaceRole);
  const ui = UI_TEXT[lang] || UI_TEXT.en;
  useEffect(() => {
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
    document.title = lang === "zh" ? "AITable｜AI 表格工作台" : "AITable | AI Table Workspace";
  }, [lang]);

  useEffect(() => {
    if (pageMode === "user" && pendingPlan) {
      setUserMobileSection("changes");
    }
  }, [pageMode, pendingPlan]);

  useLayoutEffect(() => {
    if (!reviewFocusTarget) return;
    const target = reviewFocusTarget === "preview" ? reviewHeadingRef.current : userComposerRef.current;
    target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: reviewFocusTarget === "preview" ? "start" : "nearest" });
    setReviewFocusTarget(null);
  }, [reviewFocusTarget]);

  useEffect(() => {
    const activeDialog = accountDialogOpen
      ? { selector: ".account-dialog", close: () => setAccountDialogOpen(false) }
      : deleteDialog
      ? { selector: ".resource-delete-dialog", close: () => !busy && setDeleteDialog(null) }
      : collectionFormsOpen
      ? { selector: ".collection-form-dialog", close: () => setCollectionFormsOpen(false) }
      : collaborationOpen
      ? { selector: ".collaboration-dialog", close: () => setCollaborationOpen(false) }
      : excelImportDialogOpen
        ? { selector: ".excel-import-dialog", close: () => setExcelImportDialogOpen(false) }
        : excelAuditDialogOpen
          ? { selector: ".excel-audit-dialog", close: () => setExcelAuditDialogOpen(false) }
            : agentDialogOpen
              ? { selector: ".agent-settings-dialog", close: () => setAgentDialogOpen(false) }
              : null;
    if (!activeDialog) {
      return undefined;
    }

    const previousFocus = document.activeElement;
    const previousBodyOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const dialog = document.querySelector(activeDialog.selector);
    const frame = window.requestAnimationFrame(() => {
      const initialFocus = dialog?.querySelector("[data-dialog-initial-focus]") || dialog;
      initialFocus?.focus();
    });

    function getFocusableElements() {
      if (!dialog) {
        return [];
      }
      return Array.from(
        dialog.querySelectorAll(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) => element.getClientRects().length > 0);
    }

    function handleDialogKeyDown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        activeDialog.close();
        return;
      }
      if (event.key !== "Tab") {
        return;
      }
      const focusable = getFocusableElements();
      if (!focusable.length) {
        event.preventDefault();
        dialog?.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && (document.activeElement === first || !dialog?.contains(document.activeElement))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (document.activeElement === last || !dialog?.contains(document.activeElement))) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleDialogKeyDown);
    return () => {
      window.cancelAnimationFrame(frame);
      document.removeEventListener("keydown", handleDialogKeyDown);
      document.body.style.overflow = previousBodyOverflow;
      if (previousFocus instanceof HTMLElement && previousFocus.isConnected) {
        previousFocus.focus();
      }
    };
  }, [accountDialogOpen, agentDialogOpen, busy, collaborationOpen, collectionFormsOpen, deleteDialog, excelAuditDialogOpen, excelImportDialogOpen]);

  useEffect(() => {
    if (!resourceMenuOpen) {
      return undefined;
    }
    function closeResourceMenu(event) {
      if (!resourceMenuRef.current?.contains(event.target)) {
        setResourceMenuOpen(false);
      }
    }
    function closeResourceMenuWithEscape(event) {
      if (event.key === "Escape") {
        setResourceMenuOpen(false);
      }
    }
    document.addEventListener("pointerdown", closeResourceMenu);
    document.addEventListener("keydown", closeResourceMenuWithEscape);
    return () => {
      document.removeEventListener("pointerdown", closeResourceMenu);
      document.removeEventListener("keydown", closeResourceMenuWithEscape);
    };
  }, [resourceMenuOpen]);
  const pageText =
    lang === "zh"
      ? {
          agentPage: "Agent 对话测试",
          enginePage: "引擎按钮测试",
          pageSwitch: "测试页面",
          agentHint: "测试 agent 如何对话、规划、预览并决定是否调用 table skills。",
          engineHint: "测试事务内核、按钮动作、undo/replay 与基础 command 执行。",
          basicOps: "基础操作",
          directRun: "直接执行按钮动作",
          commandWorkbench: "事务与命令测试",
          clearDraft: "清空草稿",
          recentRuns: "最近执行",
        }
      : {
          agentPage: "Agent Chat Test",
          enginePage: "Engine Button Test",
          pageSwitch: "Test pages",
          agentHint: "Chat like GPT first. The agent decides whether to call table skills, and only confirmed changes are applied to the table on the right.",
          engineHint: "Test the transaction kernel, button actions, undo/replay, and raw command execution.",
          basicOps: "Basic Operations",
          directRun: "Run direct button actions",
          commandWorkbench: "Transaction & Command Test",
          clearDraft: "Clear Draft",
          recentRuns: "Recent Runs",
        };

  if (lang === "zh") {
    Object.assign(pageText, {
      agentPage: "Agent 对话",
      enginePage: "引擎测试",
      pageSwitch: "页面",
      agentHint: "左侧选择 workspace 和表格，在这里和 Agent 对话。Agent 生成的变更会先进入右侧待确认区。",
      engineHint: "直接测试事务、撤销、重放和结构操作。",
      basicOps: "基础操作",
      directRun: "直接执行",
      commandWorkbench: "事务与命令",
      clearDraft: "清空草稿",
      recentRuns: "最近执行",
    });
  }

  const agentSendLabel =
    busy
      ? lang === "zh"
        ? "Agent 处理中..."
        : "Agent is thinking..."
      : inputMode === "command"
        ? ui.generatePlan
        : lang === "zh"
          ? "发送"
          : "Send";
  const agentExecuteLabel = lang === "zh" ? "应用到表格" : "Apply to Table";
  const agentBusyHint =
    lang === "zh"
      ? agentConfig.mode === "hosted"
        ? "Hosted Agent 正在规划中。模型响应可能需要 10 到 20 秒，请稍等。"
        : agentConfig.mode === "external"
          ? "外部 Agent 正在返回计划，请稍等。"
          : "正在生成计划，请稍等。"
      : agentConfig.mode === "hosted"
        ? "Qwen agent is planning. Model responses may take 10 to 20 seconds."
        : agentConfig.mode === "external"
          ? "External agent is returning a plan. Please wait."
          : "Generating a plan. Please wait.";
  const agentPendingHint =
    busy
      ? agentBusyHint
      : pendingPlan && pendingPlan.summary
        ? pendingPlan.summary
        : lang === "zh"
          ? "先发送消息，Agent 会先回复。只有出现待确认操作后，右侧表格才会更新。"
          : "Send a message first. The agent replies before any table change is applied.";

  const readableAgentSendLabel =
    busy
      ? lang === "zh"
        ? "Agent 处理中..."
        : "Agent is thinking..."
      : inputMode === "command"
        ? ui.generatePlan
        : lang === "zh"
          ? "发送"
          : "Send";
  const readableAgentExecuteLabel = lang === "zh" ? "应用到表格" : "Apply to Table";
  const readableAgentPendingHint =
    busy
      ? lang === "zh"
        ? "Agent 正在生成回复或变更计划。"
        : agentBusyHint
      : pendingPlan && pendingPlan.summary
        ? pendingPlan.summary
        : lang === "zh"
          ? "输入需求后发送。出现待确认操作时，右侧会展示变更预览。"
          : agentPendingHint;

  const gridViewportRef = useRef(null);
  const canvasRef = useRef(null);
  const fabricCanvasRef = useRef(null);
  const gridResizeCleanupRef = useRef(null);

  const orderedColumns = useMemo(() => getOrderedColumns(table), [table]);
  const baseVisibleRows = useMemo(() => getVisibleRows(table), [table]);
  const filteredRows = useMemo(
    () => applyExcelColumnFilters(baseVisibleRows, excelColumnFilters),
    [baseVisibleRows, excelColumnFilters],
  );
  const visibleRows = useMemo(() => pageMode === "user" ? applyGridView(filteredRows, gridView) : filteredRows, [filteredRows, gridView, pageMode]);
  const cellMap = useMemo(() => getCellMap(table), [table]);
  const currentVersion = table?.version ?? previewSummary?.version ?? 0;

  function getPreviewedColumnWidthStyle(column) {
    if (gridResizePreview?.kind !== "column" || gridResizePreview.targetId !== column.id) {
      return getColumnWidthStyle(column);
    }
    return getColumnWidthStyle({
      ...column,
      format: { ...(column.format || {}), widthPx: gridResizePreview.size },
    });
  }

  function getPreviewedRowHeightStyle(row) {
    if (gridResizePreview?.kind !== "row" || gridResizePreview.targetId !== row.id) {
      return getRowHeightStyle(row);
    }
    return getRowHeightStyle({
      ...row,
      format: { ...(row.format || {}), heightPx: gridResizePreview.size },
    });
  }

  useEffect(() => () => {
    gridResizeCleanupRef.current?.();
  }, []);

  useEffect(() => {
    setExcelColumnFilters({});
    setGridView({ filters: [], filterJoin: "and", sorts: [] });
  }, [tableId]);

  const handleExcelFilterChange = useCallback((columnKey, value) => {
    setExcelColumnFilters((current) => {
      const next = { ...current };
      if (value.trim()) {
        next[columnKey] = value;
      } else {
        delete next[columnKey];
      }
      return next;
    });
  }, []);

  const clearExcelFilters = useCallback(() => {
    setExcelColumnFilters({});
  }, []);

  const rowIndexById = useMemo(() => {
    const map = new Map();
    for (const [index, row] of visibleRows.entries()) {
      map.set(row.id, index);
    }
    return map;
  }, [visibleRows]);

  const columnIndexByKey = useMemo(() => {
    const map = new Map();
    for (const [index, column] of orderedColumns.entries()) {
      map.set(column.key, index);
    }
    return map;
  }, [orderedColumns]);

  const selectionRange = useMemo(
    () =>
      getRangeFromCells(
        selectionAnchor,
        selectionFocus || selectionAnchor,
        rowIndexById,
        columnIndexByKey,
      ),
    [selectionAnchor, selectionFocus, rowIndexById, columnIndexByKey],
  );

  const selectedCells = useMemo(() => {
    if (!selectionRange || !visibleRows.length || !orderedColumns.length) {
      return [];
    }

    const cells = [];
    for (let rowIndex = selectionRange.rowStart; rowIndex <= selectionRange.rowEnd; rowIndex += 1) {
      const row = visibleRows[rowIndex];
      if (!row) {
        continue;
      }

      for (
        let columnIndex = selectionRange.colStart;
        columnIndex <= selectionRange.colEnd;
        columnIndex += 1
      ) {
        const column = orderedColumns[columnIndex];
        if (!column) {
          continue;
        }

        cells.push({
          rowId: row.id,
          columnKey: column.key,
          column,
          row,
          rowIndex,
          columnIndex,
          value: row.cells?.[column.key],
        });
      }
    }

    return cells;
  }, [selectionRange, visibleRows, orderedColumns]);

  const singleSelectedCell = selectedCells.length === 1 ? selectedCells[0] : null;
  const gridEditor = useGridEditing({
    table, tableId, rows: visibleRows, columns: orderedColumns, range: selectionRange, selectionFocus,
    selectedCells, busy, isReadOnly, lang, runTransaction, onUndo: handleUndoFromToolbar, onRedo: handleRedoFromToolbar,
    canUndo: Boolean(historyActions.undo), canRedo: Boolean(historyActions.redo),
    setSelectionAnchor, setSelectionFocus, focusCell: focusSelectedCell, setError, setStatus, gridViewport: gridViewportRef,
    editing: Boolean(directCellEditor), formulaDirty: hasPendingFormulaEdit(),
    view: gridView, setView: setGridView,
  });
  const personalFreeze = usePersonalFreeze({ scope: historyScope, table, rows: visibleRows, columns: orderedColumns });
  const gridGeometry = useGridGeometry(gridViewportRef, visibleRows, orderedColumns, currentVersion);
  const personalFreezeTable = { ...table, view: { ...table?.view, excel: { ...table?.view?.excel, freezePane: personalFreeze.counts } } };
  const gridFill = useGridFill({ rows: visibleRows, columns: orderedColumns, range: selectionRange, tableId, version: currentVersion, editor: gridEditor, viewport: gridViewportRef });
  gridEditor.freeze = personalFreeze;
  gridEditor.autoFit = autoFitGrid;
  gridEditor.toggleNavigation = toggleNavigationPanel;
  gridEditor.toggleChat = toggleChatPanel;
  const selectionMergeAction = useMemo(() => {
    const action = getSelectionMergeAction(table, selectedCells);
    if (action.action !== "merge") {
      return action;
    }

    const overlapsImportedMerge = selectedCells.some((cell) => {
      const mergeInfo = getMergedCellRenderInfo({
        table,
        rows: visibleRows,
        columns: orderedColumns,
        row: cell.row,
        column: cell.column,
        rowIndex: cell.rowIndex,
        columnIndex: cell.columnIndex,
      });
      if (!mergeInfo) {
        return false;
      }
      return !table?.merges?.some((merge) =>
        merge?.rowIds?.includes(cell.rowId) && merge?.columnIds?.includes(cell.column?.id),
      );
    });
    return overlapsImportedMerge
      ? {
          action: "merge",
          enabled: false,
          reasonCode: "imported_merge",
          reason: "The selection overlaps an imported merged region.",
        }
      : action;
  }, [table, selectedCells, visibleRows, orderedColumns]);
  const selectedTopRow = selectionRange ? visibleRows[selectionRange.rowStart] : null;
  const selectedBottomRow = selectionRange ? visibleRows[selectionRange.rowEnd] : null;
  const activeValidationOptions = useMemo(() => {
    const optionSignatures = selectedCells
      .map((cell) =>
        getDataValidationOptions(
          getCellDataValidation(table, cell.row, cell.column, cell.rowIndex, cell.columnIndex),
        ),
      )
      .filter((options) => options.length);
    if (!optionSignatures.length || optionSignatures.length !== selectedCells.length) {
      return [];
    }
    const [firstOptions] = optionSignatures;
    const firstSignature = firstOptions.join("\u0001");
    return optionSignatures.every((options) => options.join("\u0001") === firstSignature) ? firstOptions : [];
  }, [selectedCells, table]);
  const activeValidationOptionsId = activeValidationOptions.length ? "excel-validation-options" : undefined;

  const selectionSummary = useMemo(() => {
    if (!selectionRange) {
      return "No selection";
    }

    const rowCount = selectionRange.rowEnd - selectionRange.rowStart + 1;
    const colCount = selectionRange.colEnd - selectionRange.colStart + 1;
    return `${rowCount} row x ${colCount} col · ${selectedCells.length} cells`;
  }, [selectionRange, selectedCells.length]);

  const sheetName = previewSummary?.name || table?.meta?.name || "Sheet1";
  const tableDescription = table?.meta?.description || ui.awaitingLoad;
  const tableRowCount = previewSummary?.rowCount ?? table?.rows?.length ?? 0;
  const tableColumnCount = orderedColumns.length;
  const hiddenColumnCount = getHiddenColumnCount(table);
  const hiddenRowCount = getHiddenRowCount(table);
  const freezePaneLabel = getFreezePaneLabel(table);
  const autoFilterLabel = getAutoFilterLabel(table);
  const activeTableName = previewSummary?.name || table?.meta?.name || tableId;

  function buildAgentContextSnapshot(overrides = {}) {
    return {
      workspaceId: overrides.workspaceId ?? workspaceId,
      conversationId: overrides.conversationId ?? conversationId,
      tableId: overrides.tableId ?? tableId,
      tableName: overrides.tableName ?? activeTableName,
      currentVersion: overrides.currentVersion ?? currentVersion,
      contextEpoch: overrides.contextEpoch ?? contextEpoch,
      selection: overrides.selection ?? selectionSummary,
    };
  }

  function bindPlanToCurrentContext(plan, overrides = {}) {
    if (!plan || typeof plan !== "object") {
      return plan;
    }
    const snapshot = buildAgentContextSnapshot(overrides);
    return {
      ...plan,
      workspaceId: plan.workspaceId || snapshot.workspaceId,
      conversationId: plan.conversationId || snapshot.conversationId,
      tableId: plan.tableId || snapshot.tableId,
      tableName: plan.tableName || snapshot.tableName,
      contextEpoch: plan.contextEpoch ?? snapshot.contextEpoch,
    };
  }

  function getPlanContextMismatch(plan) {
    return getPlanContextMismatchForContext(plan, {
      workspaceId,
      tableId,
      contextEpoch,
      lang,
    });
  }

  const activeCellAddress = useMemo(() => {
    if (singleSelectedCell) {
      const columnIndex = columnIndexByKey.get(singleSelectedCell.columnKey);
      const rowIndex = rowIndexById.get(singleSelectedCell.rowId);
      if (columnIndex !== undefined && rowIndex !== undefined) {
        return `${getColumnLabel(columnIndex)}${rowIndex + 1}`;
      }
    }

    if (selectionRange) {
      return `${getColumnLabel(selectionRange.colStart)}${selectionRange.rowStart + 1}`;
    }

    return "A1";
  }, [singleSelectedCell, selectionRange, columnIndexByKey, rowIndexById]);

  const latestRun = executionLog[0] || null;
  const pendingPreviewEnvelope = pendingPlan?.previewEnvelope || null;
  const pendingPreview = pendingPlan?.preview || null;
  const pendingPreviewRef = pendingPreviewEnvelope?.data?.previewRef || null;
  const pendingPreviewSummaryLarge = pendingPreviewEnvelope?.data?.previewSummary || pendingPreviewRef?.summary || null;
  const pendingPreviewWindowLarge = pendingPreviewEnvelope?.data?.previewWindow || pendingPreviewRef?.window || null;
  const pendingPlanHasError =
    Boolean(pendingPreviewEnvelope?.data?.error) || pendingPreviewEnvelope?.code !== 0;
  const pendingPreviewCanApply = pendingPreview?.canApply !== false;
  const pendingPreviewChanges = Array.isArray(pendingPreview?.changes)
    ? pendingPreview.changes
    : [];
  const visiblePendingPreviewChanges = Array.isArray(pendingPreviewWindowLarge?.changes)
    ? pendingPreviewWindowLarge.changes
    : pendingPreviewChanges;
  const currentWriteSet =
    pendingPreviewEnvelope?.data?.preview?.writeSet ||
    pendingPreviewEnvelope?.data?.appliedTx?.original_tx?.write_set ||
    lastEnvelope?.data?.appliedTx?.original_tx?.write_set ||
    [];
  const userSelectionLabel =
    selectedCells.length || selectionRange
      ? activeCellAddress || selectionSummary
      : lang === "zh"
        ? "未选择单元格"
        : "No selection";
  const aiEditStatusLabel = cellSaveState.tone !== "idle" ? cellSaveState.message : pendingPlan ? copy("有待确认变更", "Pending changes") : busy ? copy("处理中", "Working") : copy("就绪", "Ready");
  const userHasActivePrompt = Boolean(promptValue.trim() || pendingPlan || conversation.some((message) => message.role === "user"));
  const showCellSaveState = ["editing", "saving", "conflict", "error"].includes(cellSaveState.tone) ||
    (!pendingPlan && ["saved", "cancelled"].includes(cellSaveState.tone));
  const userWorkflowState = showCellSaveState
    ? { label: cellSaveState.label || { editing: copy("草稿", "Draft"), saving: copy("保存中", "Saving"), saved: copy("已保存", "Saved"), conflict: copy("版本冲突", "Conflict"), error: copy("保存未完成", "Save incomplete") }[cellSaveState.tone], tone: cellSaveState.tone === "saving" ? "busy" : ["error", "conflict"].includes(cellSaveState.tone) ? "danger" : "ready", description: cellSaveState.message }
    : agentConnectionStatus === "error" && !busy
    ? { label: copy("AI 暂不可用", "AI unavailable"), tone: "danger", description: copy("可继续人工编辑；请在设置中检查 AI 连接。", "Manual editing is available. Check the AI connection in settings.") }
    : error && !busy
    ? {
        label: lang === "zh" ? "生成失败" : "Failed",
        tone: "danger",
        description:
          lang === "zh"
            ? "当前操作没有完成，可调整指令或查看诊断信息。"
            : "The current action did not complete. Adjust the prompt or inspect diagnostics.",
      }
    : busy
      ? {
          label: pendingPlan
            ? lang === "zh"
              ? "执行中"
              : "Applying"
            : userHasActivePrompt
              ? lang === "zh"
                ? "分析中"
                : "Analyzing"
              : lang === "zh"
                ? "同步中"
                : "Syncing",
          tone: "busy",
          description:
            userHasActivePrompt
              ? lang === "zh"
                ? "AI 正在处理你的请求。"
                : "AI is working on your request."
              : lang === "zh"
                ? "正在连接表格和工作区数据。"
                : "Connecting table and workspace data.",
        }
      : pendingPlan
        ? {
            label: lang === "zh" ? "待确认" : "Pending",
            tone: "pending",
            description:
              lang === "zh"
                ? "确认后才会写入表格。"
                : "The table changes only after confirmation.",
          }
        : {
            label: lang === "zh" ? "就绪" : "Ready",
            tone: "ready",
            description:
              lang === "zh"
                ? "说说要创建或修改的表格。"
                : "Describe the table you want to create or change.",
          };
  const pendingImpact = getPreviewImpactSummary(
    pendingPreview?.changeSummary,
    pendingPreviewChanges,
  );
  const pendingChangeSummary = pendingPreview?.changeSummary
    ? lang === "zh"
      ? `AI 将更新 ${pendingImpact.cellCount} 个单元格，涉及 ${pendingImpact.affectedRowCount} 行；另有 ${pendingImpact.rowStructureCount} 项行结构变更、${pendingImpact.columnStructureCount} 项列结构变更、${pendingImpact.mergeCount} 项合并区域变更。`
      : `AI will update ${pendingImpact.cellCount} cells across ${pendingImpact.affectedRowCount} rows, with ${pendingImpact.rowStructureCount} row-structure, ${pendingImpact.columnStructureCount} column-structure, and ${pendingImpact.mergeCount} merged-region changes.`
    : pendingPlan?.summary || (lang === "zh" ? "暂无待确认变更。" : "No pending changes.");
  const localizedActions = QUICK_ACTIONS.map((action) => ({
    ...action,
    label: ACTION_TEXT[lang]?.[action.id] || action.label,
  }));
  const localizedDebugTabs = DEBUG_TABS.map((tab) => ({
    ...tab,
    label:
      tab.id === "agent"
        ? ui.agentOutput
        : tab.id === "transaction"
          ? ui.transaction
          : ui.logs,
  }));
  const selectableWorkspaces = useMemo(() => {
    const byId = new Map();
    for (const item of workspaceOptions) {
      if (item?.workspaceId) {
        byId.set(item.workspaceId, item);
      }
    }
    if (workspaceId && !byId.has(workspaceId)) {
      byId.set(workspaceId, {
        workspaceId,
        name: workspaceId,
      });
    }
    return Array.from(byId.values());
  }, [workspaceId, workspaceOptions]);
  const selectableTables = useMemo(() => {
    const byId = new Map();
    for (const item of workspaceTables) {
      if (item?.tableId) {
        byId.set(item.tableId, item);
      }
    }
    if (tableId && !byId.has(tableId)) {
      byId.set(tableId, {
        tableId,
        name: activeTableName || tableId,
        workspaceId,
      });
    }
    return Array.from(byId.values());
  }, [activeTableName, tableId, workspaceId, workspaceTables]);
  const currentWorkspace = selectableWorkspaces.find((item) => item.workspaceId === workspaceId) || null;
  const navigationHistory = useNavigationHistory(
    accountUser?.id || accountUser?.userId || (!isSignedOut && !embedConfig.token ? (embedConfig.debugUserId || "playground_owner") : ""),
    workspaceId, tableId, activeTableName, productInitialized && Boolean(table) && !busy && !tableSwitchPending,
  );
  const panelPreferenceRef = useRef({ navigation: null, chat: null });
  function toggleNavigationPanel() {
    setNavigationCollapsed((value) => { panelPreferenceRef.current.navigation = !value; return !value; });
  }
  function toggleChatPanel() {
    setChatCollapsed((value) => { panelPreferenceRef.current.chat = !value; if (window.matchMedia("(max-width: 1080px)").matches) setUserMobileSection(value ? "chat" : "table"); return !value; });
  }
  useEffect(() => {
    const narrow = window.matchMedia("(max-width: 1080px)");
    const compact = window.matchMedia("(max-width: 1279px)");
    const change = () => {
      setNavigationCollapsed(narrow.matches ? true : panelPreferenceRef.current.navigation ?? false);
      setChatCollapsed(narrow.matches ? true : panelPreferenceRef.current.chat ?? compact.matches);
      if (narrow.matches) setUserMobileSection("table");
    };
    narrow.addEventListener("change", change);
    compact.addEventListener("change", change);
    change();
    return () => {
      narrow.removeEventListener("change", change);
      compact.removeEventListener("change", change);
    };
  }, []);
  const closeNavigation = () => { setNavigationCollapsed(true); navigationToggleRef.current?.focus(); };
  async function loadMoreWorkspaces() {
    if (workspaceMoreLoading || workspaceNextOffset === null) return;
    setWorkspaceMoreLoading(true); setWorkspaceMoreError("");
    try {
      const envelope = readEnvelope(await listWorkspacesV2(50, workspaceNextOffset));
      if (!isEnvelopeSuccess(envelope)) throw new Error(envelope.message);
      setWorkspaceOptions((previous) => [...new Map([...previous, ...(envelope.data?.workspaces || [])].map((item) => [item.workspaceId, item])).values()]);
      setWorkspaceNextOffset(envelope.data?.hasMore ? envelope.data.nextOffset : null);
    } catch (failure) { setWorkspaceMoreError(failure.message); }
    finally { setWorkspaceMoreLoading(false); }
  }
  const [reader, setReader] = useState(null);
  async function selectNavigationTable(item, full = false) {
    const details = workspaceTables.find(entry => entry.tableId === item.tableId) || item;
    if (!full && needsReader(details)) {
      setReader({ ...details, workspaceId });
      return;
    }
    const switched = await switchActiveTable(item.tableId, item.name, { workspaceId });
    if (switched && window.matchMedia("(max-width: 1080px)").matches) closeNavigation();
  }
  async function createNavigationTable() {
    if (busy || tableSwitchPending || isReadOnly) return;
    setBusy(true);
    try { await createStarterTableInWorkspace(workspaceId, conversationId); setNavigationRefresh((value) => value + 1); }
    catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }


  webMcpBridgeRef.current = {
    readActiveTable({ offset, limit }) {
      if (!table || !tableId) {
        throw new Error("The active AITable table is still loading.");
      }
      const pageRows = visibleRows.slice(offset, offset + limit);
      return {
        status: "ok",
        workspaceId,
        tableId,
        tableName: activeTableName,
        version: currentVersion,
        readOnly: isReadOnly,
        selection: userSelectionLabel,
        columns: orderedColumns.map((column) => ({
          id: column.id,
          key: column.key,
          title: column.title || column.key,
          type: column.type || "text",
        })),
        rows: pageRows.map((row) => ({
          rowId: row.id,
          values: Object.fromEntries(
            orderedColumns.map((column) => [column.key, row.cells?.[column.key] ?? null]),
          ),
        })),
        page: {
          offset,
          limit,
          returned: pageRows.length,
          total: visibleRows.length,
          hasMore: offset + pageRows.length < visibleRows.length,
        },
      };
    },
    listAvailableTables() {
      return {
        status: "ok",
        workspaceId,
        activeTableId: tableId,
        tables: selectableTables.map((item) => ({
          tableId: item.tableId,
          name: item.name || item.tableId,
          workspaceId: item.workspaceId || workspaceId,
          active: item.tableId === tableId,
        })),
      };
    },
    async selectActiveTable({ tableId: nextTableId }) {
      if (busy) {
        throw new Error("AITable is busy. Wait for the visible operation to finish.");
      }
      if (pendingPlan) {
        throw new Error("Cancel or commit the visible staged change before switching tables.");
      }
      const nextTable = selectableTables.find((item) => item.tableId === nextTableId);
      if (!nextTable) {
        throw new Error(`Table ${nextTableId} is not available in the current workspace.`);
      }
      if (nextTableId !== tableId) {
        await switchActiveTable(nextTableId, nextTable.name, nextTable);
        await waitForWebMcpUiUpdate();
      }
      return {
        status: "selected",
        workspaceId: nextTable.workspaceId || workspaceId,
        tableId: nextTableId,
        tableName: nextTable.name || nextTableId,
      };
    },
    async stageTableChanges({ instruction }) {
      if (busy) {
        throw new Error("AITable is busy. Wait for the visible operation to finish.");
      }
      if (isReadOnly) {
        throw new Error("The active AITable table is read-only for this user.");
      }
      if (pendingPlan) {
        throw new Error("A staged change is already visible. Commit or cancel it first.");
      }
      const plan = await handleGeneratePlan({ promptText: instruction, source: "webmcp" });
      await waitForWebMcpUiUpdate();
      if (!plan || ["error", "draft", "event"].includes(plan.kind)) {
        throw new Error(plan?.summary || "AITable did not generate a reviewable change preview.");
      }
      const envelope = plan.previewEnvelope;
      if (envelope && !isEnvelopeSuccess(envelope)) {
        throw new Error(envelope.message || "AITable failed to generate the change preview.");
      }
      const confirmationId = getWebMcpConfirmationId(plan);
      if (!confirmationId) {
        setPendingPlan(null);
        setHighlightRefs([]);
        throw new Error("The staged change did not provide a confirmation identifier.");
      }
      return {
        status: "pending_confirmation",
        confirmationId,
        workspaceId: plan.workspaceId || workspaceId,
        tableId: plan.tableId || tableId,
        tableName: plan.tableName || activeTableName,
        summary: plan.summary || envelope?.data?.content || "Change preview generated.",
        canApply: plan.preview?.canApply !== false,
      };
    },
    async commitStagedChanges({ confirmationId }) {
      if (busy) {
        throw new Error("AITable is busy. Wait for the visible operation to finish.");
      }
      if (isReadOnly) {
        throw new Error("The active AITable table is read-only for this user.");
      }
      const activeConfirmationId = getWebMcpConfirmationId(pendingPlan);
      if (!activeConfirmationId) {
        throw new Error("There is no visible staged change to commit.");
      }
      if (activeConfirmationId !== confirmationId) {
        throw new Error("confirmationId does not match the visible staged change.");
      }
      const targetTableId = pendingPlan?.tableId || tableId;
      const envelope = await handleExecutePlan();
      await waitForWebMcpUiUpdate();
      if (!isEnvelopeSuccess(envelope)) {
        throw new Error(envelope?.message || "AITable failed to commit the staged change.");
      }
      return {
        status: "committed",
        confirmationId,
        tableId: targetTableId,
        version: envelope.data?.currentVersion ?? envelope.data?.table?.version ?? null,
        summary: envelope.data?.content || envelope.message || "Staged change committed.",
      };
    },
    async cancelStagedChanges({ confirmationId }) {
      if (busy) {
        throw new Error("AITable is busy. Wait for the visible operation to finish.");
      }
      const activeConfirmationId = getWebMcpConfirmationId(pendingPlan);
      if (!activeConfirmationId) {
        throw new Error("There is no visible staged change to cancel.");
      }
      if (activeConfirmationId !== confirmationId) {
        throw new Error("confirmationId does not match the visible staged change.");
      }
      const targetTableId = pendingPlan?.tableId || tableId;
      const envelope = await handleCancelPendingPlan();
      await waitForWebMcpUiUpdate();
      if (!isEnvelopeSuccess(envelope)) {
        throw new Error(envelope?.message || "AITable failed to cancel the staged change.");
      }
      return {
        status: "cancelled",
        confirmationId,
        tableId: targetTableId,
        summary: envelope.data?.content || envelope.message || "Staged change cancelled.",
      };
    },
  };

  useEffect(
    () => registerAITableWebMcpTools({
      getBridge: () => webMcpBridgeRef.current,
      onError: (registrationError) => {
        console.warn("AITable WebMCP registration failed", registrationError);
      },
    }),
    [],
  );

  const liveEmbedUrl = useMemo(
    () =>
      buildLiveEmbedUrl({
        tableId,
        workspaceId,
        conversationId,
        mode: isReadOnly ? "view" : "edit",
        debugUserId: embedConfig.debugUserId,
        token: embedConfig.token,
        title: "Playground Live Embed",
        lang,
      }),
    [conversationId, embedConfig.debugUserId, embedConfig.token, isReadOnly, lang, tableId, workspaceId],
  );
  const agentPageUrl = useMemo(() => buildPageUrl("agent"), [pageMode, tableId, workspaceId, conversationId]);
  const enginePageUrl = useMemo(() => buildPageUrl("engine"), [pageMode, tableId, workspaceId, conversationId]);
  const userPageUrl = useMemo(() => buildPageUrl("user"), [pageMode, tableId, workspaceId, conversationId]);
  const homeUrl = useMemo(() => getHomeUrl(), []);

  useEffect(() => {
    const viewport = gridViewportRef.current;
    if (!viewport) {
      return undefined;
    }

    const onScroll = () => setOverlayTick((value) => value + 1);
    const onResize = () => setOverlayTick((value) => value + 1);
    const onMouseUp = () => setIsSelecting(false);

    const observer = new ResizeObserver(onResize);
    observer.observe(viewport);
    viewport.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onResize);
    window.addEventListener("mouseup", onMouseUp);

    return () => {
      observer.disconnect();
      viewport.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("mouseup", onMouseUp);
    };
  }, []);

  useEffect(() => {
    return () => {
      if (fabricCanvasRef.current) {
        fabricCanvasRef.current.dispose();
        fabricCanvasRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    setApiClientAuth({
      token: isSignedOut ? "" : embedConfig.token,
      debugUserId: isSignedOut ? "" : embedConfig.debugUserId,
    });
  }, [embedConfig.debugUserId, embedConfig.token, isSignedOut]);

  useEffect(() => {
    if (embedConfig.token) {
      clearLocalSessionSignedOut();
    }
  }, [embedConfig.token]);

  useEffect(() => {
    if (!embedConfig.token) {
      return undefined;
    }
    let cancelled = false;
    getAuthSession()
      .then((json) => {
        const envelope = readEnvelope(json);
        if (!cancelled && envelope.code === 0) {
          setAuthSession(envelope.data || null);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setAuthSession(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [embedConfig.token]);

  useEffect(() => {
    if (!isEmbed) return undefined;
    let cancelled = false;
    async function resolveWorkspaceContext() {
      try {
        const json = await getWorkspaceContextV2({
          workspaceId: embedConfig.workspaceId,
          conversationId: embedConfig.conversationId,
          activeTableId: tableId,
        });
        if (cancelled || json?.code !== 0) {
          return;
        }
        const data = json.data || {};
        if (data.workspaceId) {
          setWorkspaceId(data.workspaceId);
        }
        if (data.conversationId) {
          setConversationId(data.conversationId);
        }
        if (data.activeTableId && data.activeTableId !== tableId) {
          setTableId(data.activeTableId);
        }
      } catch {
        // Workspace context is progressive enhancement; table loading still works without it.
      }
    }
    resolveWorkspaceContext();
    return () => {
      cancelled = true;
    };
  }, [embedConfig.conversationId, embedConfig.workspaceId]);

  useEffect(() => {
    writeAgentConfig(agentConfig);
  }, [agentConfig]);

  useEffect(() => {
    let cancelled = false;
    async function loadWorkspaceOptions() {
      setWorkspaceOptionsStatus("Loading workspaces...");
      try {
        const json = await listWorkspacesV2(50);
        const envelope = readEnvelope(json);
        if (cancelled) {
          return;
        }
        if (envelope.code !== 0) {
          setWorkspaceOptionsStatus(envelope.message || "Failed to load workspaces.");
          return;
        }
        const options = Array.isArray(envelope.data?.workspaces)
          ? envelope.data.workspaces
          : [];
        setWorkspaceOptions(options);
        setWorkspaceNextOffset(envelope.data?.hasMore ? envelope.data.nextOffset : null);
        setWorkspaceOptionsStatus(options.length ? "" : "No workspaces found.");
      } catch (error) {
        if (!cancelled) {
          setWorkspaceOptionsStatus(error instanceof Error ? error.message : String(error));
        }
      }
    }
    loadWorkspaceOptions();
    return () => {
      cancelled = true;
    };
  }, [embedConfig.debugUserId, embedConfig.token]);

  useEffect(() => {
    if (!authSession || authSession.authKind === "guest") {
      return undefined;
    }
    const url = new URL(window.location.href);
    const inviteToken = url.searchParams.get("invite");
    if (!inviteToken) {
      return undefined;
    }
    let cancelled = false;
    async function acceptInvite() {
      const json = await acceptWorkspaceInviteV2(inviteToken);
      const envelope = readEnvelope(json);
      if (cancelled) {
        return;
      }
      if (!isEnvelopeSuccess(envelope)) {
        setError(envelope.message || "邀请链接无效或已过期。");
        return;
      }
      url.searchParams.delete("invite");
      window.history.replaceState({}, "", url.toString());
      const acceptedWorkspaceId = envelope.data?.workspaceId;
      setStatus("已加入共享工作区。");
      if (acceptedWorkspaceId) {
        await applyWorkspaceSelection(acceptedWorkspaceId);
      }
    }
    acceptInvite().catch((inviteError) => {
      if (!cancelled) {
        setError(inviteError instanceof Error ? inviteError.message : String(inviteError));
      }
    });
    return () => {
      cancelled = true;
    };
  }, [authSession?.user?.userId]);

  useEffect(() => {
    if (!tableId || !workspaceId || isGuest) {
      setEditLeaseState(null);
      return undefined;
    }
    let cancelled = false;
    async function loadEditLease() {
      const json = await getTableEditLeaseV2(tableId);
      let envelope = readEnvelope(json);
      if (cancelled || !isEnvelopeSuccess(envelope)) {
        return;
      }
      let nextState = envelope.data;
      if (nextState?.required && nextState?.canEdit && !nextState?.heldByMe) {
        const activeOtherEditor =
          nextState.lease?.status === "active" &&
          nextState.lease?.holderUserId;
        if (!activeOtherEditor) {
          const acquired = await acquireTableEditLeaseV2(tableId);
          envelope = readEnvelope(acquired);
          if (isEnvelopeSuccess(envelope)) {
            nextState = envelope.data;
          }
        }
      }
      if (!cancelled) {
        setEditLeaseState(nextState || null);
      }
    }
    loadEditLease().catch(() => {
      if (!cancelled) {
        setEditLeaseState(null);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [tableId, workspaceId, authSession?.user?.userId, isGuest]);

  useEffect(() => {
    const lease = editLeaseState?.lease;
    if (!editLeaseState?.required || !editLeaseState?.heldByMe || !lease) {
      return undefined;
    }
    const timerId = window.setInterval(async () => {
      const json = await renewTableEditLeaseV2(tableId, lease);
      const envelope = readEnvelope(json);
      if (isEnvelopeSuccess(envelope)) {
        setEditLeaseState(envelope.data);
      } else {
        setEditLeaseState((current) => (current ? { ...current, heldByMe: false } : current));
        setError(envelope.message || "编辑权已失效，请重新获取。");
      }
    }, 30000);
    return () => window.clearInterval(timerId);
  }, [editLeaseState?.lease?.leaseId, editLeaseState?.heldByMe, editLeaseState?.required, tableId]);

  useEffect(() => {
    if (!editLeaseState?.required || !tableId) {
      return undefined;
    }
    const timerId = window.setInterval(async () => {
      if (document.hidden || busy) {
        return;
      }
      const [leaseJson, versionJson] = await Promise.all([
        getTableEditLeaseV2(tableId),
        getTableVersionV2(tableId),
      ]);
      const leaseEnvelope = readEnvelope(leaseJson);
      if (isEnvelopeSuccess(leaseEnvelope)) {
        setEditLeaseState(leaseEnvelope.data);
      }
      const versionEnvelope = readEnvelope(versionJson);
      const remoteVersion = Number(versionEnvelope.data?.currentVersion ?? 0);
      if (isEnvelopeSuccess(versionEnvelope) && remoteVersion > Number(currentVersion || 0)) {
        const tableEnvelope = readEnvelope(await getTableV2(tableId));
        if (!isEnvelopeSuccess(tableEnvelope) || !tableEnvelope.data?.table) {
          return;
        }
        setTable(tableEnvelope.data.table);
        setOverlayTick((value) => value + 1);
        setStatus(`发现协作者提交的新版本 v${remoteVersion}，已刷新。`);
        const historyEnvelope = readEnvelope(await getHistoryV2(tableId));
        if (isEnvelopeSuccess(historyEnvelope)) {
          setHistory(Array.isArray(historyEnvelope.data?.history) ? historyEnvelope.data.history.slice().reverse() : []);
        }
      }
    }, 8000);
    return () => window.clearInterval(timerId);
  }, [busy, currentVersion, editLeaseState?.required, tableId]);

  useEffect(() => {
    if (!tableId) {
      return undefined;
    }
    let disposed = false;
    let seenVersion = Number(currentVersion || 0);
    let pendingReviewRequest = 0;
    let requestedChangeSetId = "";
    let linkedReviewId = embedConfig.tableId === tableId
      ? new URLSearchParams(window.location.search).get("changeSetId")
      : null;
    const clearReviewLink = () => {
      const url = new URL(window.location.href);
      if (url.searchParams.get("changeSetId") === linkedReviewId) {
        url.searchParams.delete("changeSetId");
        window.history.replaceState(window.history.state, "", url);
      }
      linkedReviewId = null;
    };
    const openPendingReview = async (changeSetId, affectedRefs) => {
      requestedChangeSetId = changeSetId;
      const requestId = ++pendingReviewRequest;
      const envelope = readEnvelope(await getChangeSetV2(changeSetId));
      const changeSet = envelope.data?.changeSet;
      if (disposed || requestId !== pendingReviewRequest || !isEnvelopeSuccess(envelope)) return;
      if (changeSet?.tableId !== tableId || changeSet.status !== "awaiting_approval"
        || !["awaiting_confirmation", "needs_human"].includes(changeSet.approvalState)
        || changeSet.meta?.history_session_id === historySessionRef.current) {
        if (changeSetId === linkedReviewId) clearReviewLink();
        return;
      }
      setPendingPlan({
        kind: "change_set_approval",
        title: lang === "zh" ? "Agent 变更待确认" : "Agent change requires approval",
        summary: changeSet.userIntent || (lang === "zh" ? "Agent 请求修改表格。" : "Agent requested a table edit."),
        tableId: changeSet.tableId,
        changeSetId: changeSet.changeSetId,
        transaction: { ops: changeSet.ops || [], baseVersion: changeSet.baseVersion },
        preview: changeSet.preview,
        previewEnvelope: {
          ...envelope,
          data: {
            ...envelope.data,
            preview: changeSet.preview,
            previewRef: changeSet.previewRef,
            previewId: changeSet.previewRef?.previewId,
          },
        },
      });
      setHighlightRefs(affectedRefs || changeSet.preview?.affectedRefs || []);
      setStageMode("preview");
      if (changeSetId === linkedReviewId) setReviewFocusTarget("preview");
      setStatus(lang === "zh" ? "Agent 变更需要确认，已打开变更预览。" : "Change preview ready for review.");
    };
    if (linkedReviewId) void openPendingReview(linkedReviewId);
    const stop = subscribeTableEventsV2(tableId, {
      onStatus: ({ state }) => {
        if (!disposed && state === "reconnecting") {
          setStatus("实时同步暂时断开，正在重连；版本轮询仍在工作。");
        }
      },
      onEvent: async (event) => {
        if (disposed || event.tableId !== tableId) return;
        if (event.type === "change_set.updated") {
          if (linkedReviewId && event.changeSetId !== linkedReviewId) return;
          const awaitingConfirmation =
            event.status === "awaiting_approval" &&
            ["awaiting_confirmation", "needs_human"].includes(event.approvalState);
          if (awaitingConfirmation && event.changeSetId) {
            await openPendingReview(event.changeSetId, event.affectedRefs);
          } else if (
            ["committed", "rejected", "failed", "conflicted", "cancelled"].includes(event.status)
          ) {
            if (requestedChangeSetId === event.changeSetId) pendingReviewRequest += 1;
            if (linkedReviewId === event.changeSetId) clearReviewLink();
            setPendingPlan((current) =>
              current?.changeSetId === event.changeSetId ? null : current,
            );
          }
        }
        if (!["table.sync", "table.updated"].includes(event.type)) return;
        const remoteVersion = Number(event.tableVersion || 0);
        if (remoteVersion <= seenVersion) return;
        const [tableJson, historyJson] = await Promise.all([
          getTableV2(tableId),
          getHistoryV2(tableId),
        ]);
        const tableEnvelope = readEnvelope(tableJson);
        if (disposed || !isEnvelopeSuccess(tableEnvelope) || !tableEnvelope.data?.table) return;
        seenVersion = Number(tableEnvelope.data.currentVersion || remoteVersion);
        setTable(tableEnvelope.data.table);
        setHighlightRefs(event.affectedRefs || []);
        setOverlayTick((value) => value + 1);
        setStatus(`Agent 已提交表格版本 v${seenVersion}，右侧表格已刷新。`);
        const historyEnvelope = readEnvelope(historyJson);
        if (isEnvelopeSuccess(historyEnvelope)) {
          setHistory(
            Array.isArray(historyEnvelope.data?.history)
              ? historyEnvelope.data.history.slice().reverse()
              : [],
          );
        }
      },
    });
    return () => {
      disposed = true;
      stop();
    };
  }, [embedConfig.debugUserId, embedConfig.tableId, embedConfig.token, lang, tableId]);

  useEffect(() => {
    setWorkspaceDraft(workspaceId || "");
  }, [workspaceId]);

  useEffect(() => {
    if (!isEmbed && !productInitialized) return undefined;
    let cancelled = false;
    async function loadWorkspaceTables() {
      if (!workspaceId) {
        setWorkspaceTables([]);
        setWorkspaceTablesStatus("Workspace is not resolved yet.");
        return;
      }
      const requestKey = `${workspaceId}\n${tableSearchQuery}`;
      if (hydratedWorkspaceTablesKeyRef.current === requestKey) {
        hydratedWorkspaceTablesKeyRef.current = "";
        return;
      }
      setWorkspaceTablesStatus("Loading tables...");
      try {
        const json = await listTablesV2(tableSearchQuery, 30, { workspaceId });
        const envelope = readEnvelope(json);
        if (cancelled) {
          return;
        }
        if (envelope.code !== 0) {
          setWorkspaceTables([]);
          setWorkspaceTablesStatus(envelope.message || "Failed to load workspace tables.");
          return;
        }
        const tables = Array.isArray(envelope.data?.tables) ? envelope.data.tables : [];
        setWorkspaceTables(tables);
        setWorkspaceTablesStatus(tables.length ? "" : "No tables found in this workspace.");
      } catch (error) {
        if (!cancelled) {
          setWorkspaceTables([]);
          setWorkspaceTablesStatus(error instanceof Error ? error.message : String(error));
        }
      }
    }
    loadWorkspaceTables();
    return () => {
      cancelled = true;
    };
  }, [tableSearchQuery, workspaceId, productInitialized]);

  useEffect(() => {
    if (!selectionAnchor) {
      setEditorValue("");
      return;
    }

    if (directCellEditor) {
      setEditorValue(directCellEditor.value);
      return;
    }

    if (singleSelectedCell) {
      setEditorValue(formatValue(singleSelectedCell.value, singleSelectedCell.column));
    } else {
      setEditorValue("");
    }
  }, [directCellEditor, selectionAnchor, singleSelectedCell]);

  useEffect(() => {
    if (!directCellEditor) {
      return undefined;
    }
    const frame = window.requestAnimationFrame(() => {
      const input = directCellInputRef.current;
      if (!input) {
        return;
      }
      input.focus({ preventScroll: true });
      scrollCellIntoView(directCellEditor.rowId, directCellEditor.columnKey);
      if (directCellEditor.selectOnFocus) {
        input.select();
      } else {
        const end = input.value.length;
        input.setSelectionRange(end, end);
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [directCellEditor?.columnKey, directCellEditor?.rowId]);

  useEffect(() => {
    if (cellSaveState.tone !== "saved") {
      return undefined;
    }
    const timeout = window.setTimeout(() => {
      setCellSaveState({ tone: "idle", message: "" });
    }, 1800);
    return () => window.clearTimeout(timeout);
  }, [cellSaveState]);

  useEffect(() => {
    if (!selectionAnchor) {
      return;
    }

    const rowExists = rowIndexById.has(selectionAnchor.rowId);
    const columnExists = columnIndexByKey.has(selectionAnchor.columnKey);
    if (!rowExists || !columnExists) {
      updateDirectCellEditor(null);
      setSelectionAnchor(null);
      setSelectionFocus(null);
      return;
    }

    if (
      selectionFocus &&
      (!rowIndexById.has(selectionFocus.rowId) ||
        !columnIndexByKey.has(selectionFocus.columnKey))
    ) {
      setSelectionFocus(selectionAnchor);
    }
  }, [selectionAnchor, selectionFocus, rowIndexById, columnIndexByKey]);

  useEffect(() => {
    if (!isEmbed || !table) {
      return;
    }
    postEmbedEvent("ready", {
      tableId,
      workspaceId,
      conversationId,
      mode: embedConfig.mode,
      currentVersion: table.version,
    });
  }, [conversationId, embedConfig.mode, isEmbed, table, tableId, workspaceId]);

  useEffect(() => {
    if (!isEmbed) {
      return undefined;
    }

    const onMessage = async (event) => {
      const data = event.data;
      if (!data || data.source !== "aitable-host") {
        return;
      }

      if (data.type === "refresh") {
        await refreshTable();
        return;
      }

      if (data.type === "replay") {
        await runReplay();
        return;
      }

      if (data.type === "set-auth") {
        setApiClientAuth({
          token: data.payload?.token || "",
          debugUserId: data.payload?.debugUserId || embedConfig.debugUserId,
        });
      }
    };

    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [embedConfig.debugUserId, isEmbed]);

  useLayoutEffect(() => {
    const viewport = gridViewportRef.current;
    const canvasElement = canvasRef.current;
    if (!viewport || !canvasElement || stageMode !== "preview") {
      return;
    }

    let canvas = fabricCanvasRef.current;
    if (!canvas) {
      canvas = new Canvas(canvasElement, {
        selection: false,
        skipTargetFind: true,
      });
      fabricCanvasRef.current = canvas;
    }

    canvas.setDimensions({
      width: viewport.clientWidth,
      height: viewport.clientHeight,
    });
    canvas.clear();

    const viewportRect = viewport.getBoundingClientRect();

    const measureCell = (rowId, columnKey) => {
      const node = viewport.querySelector(
        `td[data-row-id="${rowId}"][data-column-key="${columnKey}"]`,
      );
      if (!node) {
        return null;
      }

      const rect = node.getBoundingClientRect();
      const left = rect.left - viewportRect.left;
      const top = rect.top - viewportRect.top;

      if (
        left + rect.width < 0 ||
        top + rect.height < 0 ||
        left > viewport.clientWidth ||
        top > viewport.clientHeight
      ) {
        return null;
      }

      return { left, top, width: rect.width, height: rect.height };
    };

    for (const ref of highlightRefs) {
      const rect = measureCell(ref.rowId, ref.columnKey);
      if (!rect) {
        continue;
      }

      canvas.add(
        new Rect({
          originX: "left",
          originY: "top",
          left: rect.left,
          top: rect.top,
          width: rect.width,
          height: rect.height,
          fill: "rgba(247, 148, 29, 0.18)",
          stroke: "rgba(247, 148, 29, 0.82)",
          strokeWidth: 1,
          selectable: false,
          evented: false,
          rx: 8,
          ry: 8,
        }),
      );
    }

    if (selectedCells.length && !directCellEditor) {
      const measuredRects = selectedCells
        .map((cell) => measureCell(cell.rowId, cell.columnKey))
        .filter(Boolean);

      if (measuredRects.length) {
        const bounds = measuredRects.reduce(
          (acc, rect) => ({
            left: Math.min(acc.left, rect.left),
            top: Math.min(acc.top, rect.top),
            right: Math.max(acc.right, rect.left + rect.width),
            bottom: Math.max(acc.bottom, rect.top + rect.height),
          }),
          {
            left: Number.POSITIVE_INFINITY,
            top: Number.POSITIVE_INFINITY,
            right: Number.NEGATIVE_INFINITY,
            bottom: Number.NEGATIVE_INFINITY,
          },
        );

        const width = bounds.right - bounds.left;
        const height = bounds.bottom - bounds.top;

        canvas.add(
          new Rect({
            originX: "left",
            originY: "top",
            left: bounds.left,
            top: bounds.top,
            width,
            height,
            fill: "rgba(37, 99, 235, 0.055)",
            stroke: "#2563eb",
            strokeWidth: 2,
            selectable: false,
            evented: false,
            rx: 0,
            ry: 0,
          }),
        );


      }
    }

    if (highlightRefs.length) {
      const anchor = measureCell(highlightRefs[0].rowId, highlightRefs[0].columnKey);
      if (anchor) {
        canvas.add(
          new Text("last tx", {
            originX: "left",
            originY: "top",
            left: anchor.left,
            top: Math.max(4, anchor.top - 22),
            fontSize: 14,
            fill: "#8a4b00",
            backgroundColor: "rgba(255, 238, 204, 0.94)",
            selectable: false,
            evented: false,
          }),
        );
      }
    }

    canvas.requestRenderAll();
  }, [directCellEditor, selectedCells, highlightRefs, overlayTick, stageMode, table, gridResizePreview]);

  function pushExecutionLog(entry) {
    setExecutionLog((previous) => [entry, ...previous].slice(0, 12));
  }

  function appendConversationMessage(message) {
    setConversation((previous) => [
      ...previous,
      {
        id: message.id || `msg_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
        workspaceId: message.workspaceId ?? workspaceId,
        conversationId: message.conversationId ?? conversationId,
        tableId: message.tableId ?? tableId,
        tableName: message.tableName ?? activeTableName,
        contextEpoch: message.contextEpoch ?? contextEpoch,
        ...message,
      },
    ]);
  }

  function appendContextSwitchMessage(snapshot) {
    appendConversationMessage({
      role: "system",
      title: lang === "zh" ? "上下文切换" : "Context changed",
      body:
        lang === "zh"
          ? `当前上下文已切换到表格：${snapshot.tableName || snapshot.tableId}。后续 Agent 操作将默认作用于这张表。`
          : `The active context switched to table: ${snapshot.tableName || snapshot.tableId}. Future agent actions target this table by default.`,
      workspaceId: snapshot.workspaceId,
      conversationId: snapshot.conversationId,
      tableId: snapshot.tableId,
      tableName: snapshot.tableName,
      contextEpoch: snapshot.contextEpoch,
    });
  }

  function buildPlanConversationBody(plan, preview) {
    const lines = [];
    if (plan?.summary) {
      lines.push(plan.summary);
    }

    if (preview?.changeSummary) {
      const impact = getPreviewImpactSummary(preview.changeSummary, preview.changes);
      lines.push(
        lang === "zh"
          ? `预计更新 ${impact.cellCount} 个单元格，涉及 ${impact.affectedRowCount} 行；行结构变更 ${impact.rowStructureCount} 项，列结构变更 ${impact.columnStructureCount} 项，合并区域变更 ${impact.mergeCount} 项。`
          : `This plan updates ${impact.cellCount} cells across ${impact.affectedRowCount} rows, with ${impact.rowStructureCount} row-structure, ${impact.columnStructureCount} column-structure, and ${impact.mergeCount} merged-region changes.`,
      );
    }

    lines.push(
      lang === "zh"
        ? "确认后才会执行到预览标明的目标表格。"
        : "Only the indicated target table will change after you confirm execution.",
    );

    return lines.join("\n");
  }

  async function refreshHistory(targetTableId = tableId) {
    const json = readEnvelope(await getHistoryV2(targetTableId));
    const items = Array.isArray(json.data?.history) ? json.data.history : [];
    if (activeTableRef.current === targetTableId && isEnvelopeSuccess(json)) setHistory(items.slice().reverse());
  }

  async function refreshPreviewViews(targetTableId = tableId) {
    const [summaryJson, windowJson] = await Promise.all([
      getPreviewSummaryV2(targetTableId),
      getPreviewWindowV2(targetTableId, {
        startRow: 0,
        endRow: 19,
        startCol: 0,
        endCol: 7,
      }),
    ]);

    const summaryEnvelope = readEnvelope(summaryJson);
    const windowEnvelope = readEnvelope(windowJson);
    if (activeTableRef.current !== targetTableId) return;

    if (summaryEnvelope.code === 0 && summaryEnvelope.data?.preview) {
      setPreviewSummary(summaryEnvelope.data.preview);
    }

    if (windowEnvelope.code === 0 && windowEnvelope.data?.preview) {
      setPreviewWindow(windowEnvelope.data.preview);
    }
  }

  async function withBusy(task) {
    if (busy || busyLockRef.current) {
      return makeClientEnvelope("Playground is busy.");
    }

    const busyScope = liveHistoryScope.current;
    busyLockRef.current = true;
    setBusy(true);
    setError("");
    try {
      return await task();
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      if (busyScope === liveHistoryScope.current) setError(message);
      return makeClientEnvelope(message, { reason: "client_exception" });
    } finally {
      busyLockRef.current = false;
      setBusy(false);
    }
  }

  async function ensureEditLease(targetTableId = tableId) {
    let nextState =
      editLeaseState?.tableId === targetTableId
        ? editLeaseState
        : readEnvelope(await getTableEditLeaseV2(targetTableId)).data;
    if (!nextState?.required) {
      setEditLeaseState(nextState || null);
      return null;
    }
    if (!nextState.canEdit) {
      throw new Error("你在这个工作区中只有查看权限。");
    }
    if (!nextState.heldByMe) {
      const acquired = readEnvelope(await acquireTableEditLeaseV2(targetTableId));
      if (!isEnvelopeSuccess(acquired)) {
        throw new Error(acquired.message || "其他成员正在编辑，请稍后重试。");
      }
      nextState = acquired.data;
    }
    setEditLeaseState(nextState);
    return nextState?.lease || null;
  }

  async function handleAcquireEditLease(force = false) {
    return withBusy(async () => {
      const json = await acquireTableEditLeaseV2(tableId, { force });
      const envelope = readEnvelope(json);
      if (isEnvelopeSuccess(envelope)) {
        setEditLeaseState(envelope.data);
        setStatus(force ? "已接管编辑权。" : "已获取编辑权。");
      } else {
        setError(envelope.message || "暂时无法获取编辑权。");
      }
      return json;
    });
  }

  async function handleReleaseEditLease() {
    const lease = editLeaseState?.lease;
    if (!lease || !editLeaseState?.heldByMe) {
      return;
    }
    return withBusy(async () => {
      const json = await releaseTableEditLeaseV2(tableId, lease);
      const envelope = readEnvelope(json);
      if (isEnvelopeSuccess(envelope)) {
        setEditLeaseState(envelope.data);
        setStatus("已释放编辑权，当前为只读状态。");
      }
      return json;
    });
  }

  async function loadCollaborationMembers() {
    if (!workspaceId || isGuest) {
      return;
    }
    setCollaborationStatus(copy("正在加载成员…", "Loading members…"));
    const json = await listWorkspaceMembersV2(workspaceId);
    const envelope = readEnvelope(json);
    if (!isEnvelopeSuccess(envelope)) {
      setCollaborationStatus(envelope.message || copy("成员加载失败。", "Failed to load members."));
      return;
    }
    setCollaborationMembers(envelope.data?.members || []);
    setCollaborationRole(envelope.data?.actorRole || null);
    setCollaborationStatus("");
  }

  async function openCollaborationPanel() {
    setCollaborationOpen(true);
    setCreatedInvite(null);
    await loadCollaborationMembers();
  }

  async function handleCreateInvite() {
    if (!inviteEmail.trim()) {
      setCollaborationStatus(copy("请输入受邀人的邮箱。", "Enter the invitee's email."));
      return;
    }
    setCollaborationStatus(copy("正在创建邀请…", "Creating invite…"));
    const json = await createWorkspaceInviteV2(workspaceId, {
      email: inviteEmail.trim(),
      role: inviteRole,
    });
    const envelope = readEnvelope(json);
    if (!isEnvelopeSuccess(envelope)) {
      setCollaborationStatus(envelope.message || copy("邀请创建失败。", "Failed to create invite."));
      return;
    }
    const invitation = envelope.data;
    const acceptUrl = new URL(invitation.acceptPath, window.location.origin).toString();
    setCreatedInvite({ ...invitation, acceptUrl });
    setInviteEmail("");
    setCollaborationStatus(copy("邀请已创建，请复制链接发给对方。", "Invite created. Copy the link and send it to the invitee."));
  }

  async function handleMemberRoleChange(userId, role) {
    setCollaborationStatus(copy("正在更新成员权限…", "Updating member permissions…"));
    const envelope = readEnvelope(await updateWorkspaceMemberV2(workspaceId, userId, role));
    if (!isEnvelopeSuccess(envelope)) {
      setCollaborationStatus(envelope.message || copy("成员权限更新失败。", "Failed to update member permissions."));
      return;
    }
    await loadCollaborationMembers();
  }

  async function handleRemoveMember(userId) {
    if (!window.confirm("确定从工作区移除这位成员吗？")) {
      return;
    }
    setCollaborationStatus(copy("正在移除成员…", "Removing member…"));
    const envelope = readEnvelope(await removeWorkspaceMemberV2(workspaceId, userId));
    if (!isEnvelopeSuccess(envelope)) {
      setCollaborationStatus(envelope.message || copy("成员移除失败。", "Failed to remove member."));
      return;
    }
    await loadCollaborationMembers();
  }

  function applyEnvelope(json, targetTableId = tableId) {
    if (targetTableId !== activeTableRef.current) return;
    const envelope = readEnvelope(json);
    const succeeded = isEnvelopeSuccess(envelope);
    setLastEnvelope(envelope);
    setStatus(envelope.data?.content || envelope.message);

    const nextError = envelope.data?.error
      ? JSON.stringify(envelope.data.error)
      : succeeded
        ? ""
        : envelope.message;
    setError(nextError);

    if (envelope.data?.type === "conflict") {
      setPendingPlan(null);
      setHighlightRefs([]);
    }

    if (envelope.data?.table) {
      setPendingPlan(null);
      setTable(envelope.data.table);
      setOverlayTick((value) => value + 1);
    }

    if (isEmbed) {
      if (succeeded && envelope.data?.table) {
        postEmbedEvent("table-updated", {
          tableId: targetTableId,
          mode: embedConfig.mode,
          currentVersion: envelope.data.currentVersion ?? envelope.data.table?.version,
          appliedTx: envelope.data.appliedTx || null,
        });
      } else if (!succeeded) {
        postEmbedEvent("error", {
          tableId: targetTableId,
          message: envelope.message,
          error: envelope.data?.error || null,
        });
      }
    }
  }

  async function loadTableState(targetTableId, tableResponse = null) {
    const requestId = tableLoadRequestIdRef.current + 1;
    tableLoadRequestIdRef.current = requestId;
    const tableEnvelope = await loadTableEnvelope(targetTableId, tableResponse, getTableV2);

    if (requestId !== tableLoadRequestIdRef.current) {
      return tableEnvelope;
    }

    setLastEnvelope(tableEnvelope);
    if (!isEnvelopeSuccess(tableEnvelope)) {
      const message = tableEnvelope.message || `Failed to load table ${targetTableId}`;
      setError(message);
      setStatus(message);
      return tableEnvelope;
    }

    setTable(tableEnvelope.data?.table || null);
    setHistory([]);
    setPreviewSummary(null);
    setPreviewWindow(null);
    setOverlayTick((value) => value + 1);
    setStatus(tableEnvelope.data?.content || "Table loaded");
    setError("");

    Promise.allSettled([
      getHistoryV2(targetTableId),
      getPreviewSummaryV2(targetTableId),
      getPreviewWindowV2(targetTableId, {
        startRow: 0,
        endRow: 19,
        startCol: 0,
        endCol: 7,
      }),
    ]).then(([historyResult, summaryResult, windowResult]) => {
      if (requestId !== tableLoadRequestIdRef.current) {
        return;
      }
      if (historyResult.status === "fulfilled") {
        const historyEnvelope = readEnvelope(historyResult.value);
        setHistory(Array.isArray(historyEnvelope.data?.history) ? historyEnvelope.data.history.slice().reverse() : []);
      }

      if (summaryResult.status === "fulfilled") {
        const summaryEnvelope = readEnvelope(summaryResult.value);
        setPreviewSummary(summaryEnvelope.data?.preview || null);
      }

      if (windowResult.status === "fulfilled") {
        const windowEnvelope = readEnvelope(windowResult.value);
        setPreviewWindow(windowEnvelope.data?.preview || null);
      }
    });

    return tableEnvelope;
  }

  function rememberEditingDraft() {
    if (directCellEditor || hasPendingFormulaEdit()) editingDraftsRef.current.set(historyScope, { anchor: selectionAnchor, focus: selectionFocus, value: editorValue, editor: directCellEditor });
    else if (cellSaveState.tone === "saved") editingDraftsRef.current.delete(historyScope);
    if (editingDraftsRef.current.size > 30) editingDraftsRef.current.delete(editingDraftsRef.current.keys().next().value);
  }
  function restoreEditingDraft() {
    const draft = editingDraftsRef.current.get(historyScope);
    if (!draft?.anchor || !visibleRows.some((row) => row.id === draft.anchor.rowId) || !orderedColumns.some((col) => col.key === draft.anchor.columnKey)) {
      setError(copy("草稿目标已不在当前视图，请调整筛选后再恢复。", "Draft target is outside the current view. Adjust filters before restoring.")); return;
    }
    setSelectionAnchor(draft.anchor); setSelectionFocus(draft.focus || draft.anchor); setEditorValue(draft.value);
    updateDirectCellEditor(draft.editor); setCellSaveState({ tone: "editing", message: copy("草稿已恢复，确认后再保存。", "Draft restored. Review it before saving.") }); setRecoverableDraft(null);
  }
  useEffect(() => {
    setRecoverableDraft(editingDraftsRef.current.get(historyScope) || null);
    setCellSaveState({ tone: "idle", message: "" });
  }, [historyScope]);
  async function switchActiveTable(nextTableId, tableName = "", eventContext = {}) {
    if (!nextTableId || tableSwitchLock.current) return false;
    if (table && nextTableId === tableId && (!eventContext.workspaceId || eventContext.workspaceId === workspaceId)) return true;
    rememberEditingDraft();
    tableSwitchLock.current = true;
    const requestId = ++tableLoadRequestIdRef.current;
    setTableSwitchPending(true);
    setPendingPlan(null);
    try {
      const nextWorkspaceId = eventContext.workspaceId || workspaceId;
      const nextConversationId = eventContext.conversationId || conversationId;
      const response = readEnvelope(await switchTableV2(nextTableId, { workspaceId: nextWorkspaceId, conversationId: nextConversationId }));
      if (!isEnvelopeSuccess(response)) throw new Error(response.message || `Failed to switch table ${nextTableId}`);
      const loaded = await loadTableEnvelope(nextTableId, response, getTableV2);
      if (requestId !== tableLoadRequestIdRef.current) return false;
      if (!isEnvelopeSuccess(loaded) || !loaded.data?.table) throw new Error(loaded.message || "Table could not be loaded");
      const resolvedWorkspaceId = response.data?.workspaceId || nextWorkspaceId;
      const resolvedConversationId = response.data?.conversationId || nextConversationId;
      setWorkspaceId(resolvedWorkspaceId);
      setConversationId(resolvedConversationId);
      setTableId(nextTableId);
      setContextEpoch((value) => value + 1);
      setPendingPlan(null);
      setHighlightRefs([]);
      clearSelection(); setEditorValue(""); setReplayInfo("");
      await loadTableState(nextTableId, { ...loaded, data: { ...loaded.data, tableId: nextTableId } });
      appendContextSwitchMessage({ workspaceId: resolvedWorkspaceId, conversationId: resolvedConversationId, tableId: nextTableId, tableName: loaded.data.table?.meta?.name || tableName || nextTableId, contextEpoch: contextEpoch + 1 });
      if (!isEmbed) {
        const url = new URL(window.location.href);
        url.searchParams.set("tableId", nextTableId);
        url.searchParams.set("workspaceId", resolvedWorkspaceId);
        url.searchParams.set("conversationId", resolvedConversationId);
        window.history.replaceState({}, "", url.toString());
      } else { postEmbedEvent("switch_table", { tableId: nextTableId, tableName: loaded.data.table?.meta?.name || tableName || nextTableId, workspaceId: resolvedWorkspaceId, conversationId: resolvedConversationId }); }
      return true;
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
      return false;
    } finally { tableSwitchLock.current = false; setTableSwitchPending(false); }
  }

  async function applyWorkspaceSelection(selectedWorkspaceId = workspaceDraft) {
    const nextWorkspaceId = String(selectedWorkspaceId || "").trim();
    if (!nextWorkspaceId) {
      setWorkspaceTablesStatus("Enter one workspaceId first.");
      return;
    }

    rememberEditingDraft();
    setBusy(true);
    setError("");
    setWorkspaceTablesStatus("Resolving workspace...");
    try {
      const [contextJson, selectedWorkspaceTablesJson] = await Promise.all([
        getWorkspaceContextV2({
          workspaceId: nextWorkspaceId,
          conversationId,
        }),
        listTablesV2("", 30, {
          workspaceId: nextWorkspaceId,
        }),
      ]);
      const contextEnvelope = readEnvelope(contextJson);
      if (contextEnvelope.code !== 0) {
        throw new Error(contextEnvelope.message || "Failed to resolve workspace.");
      }

      const context = contextEnvelope.data || {};
      const resolvedWorkspaceId = context.workspaceId || nextWorkspaceId;
      const resolvedConversationId = context.conversationId || conversationId;
      const tablesJson = resolvedWorkspaceId === nextWorkspaceId
        ? selectedWorkspaceTablesJson
        : await listTablesV2("", 30, {
            workspaceId: resolvedWorkspaceId,
          });
      const tablesEnvelope = readEnvelope(tablesJson);
      if (tablesEnvelope.code !== 0) {
        throw new Error(tablesEnvelope.message || "Failed to load workspace tables.");
      }

      const tables = Array.isArray(tablesEnvelope.data?.tables) ? tablesEnvelope.data.tables : [];
      const activeTableId = context.activeTableId;
      const nextTable =
        tables.find((item) => item.tableId === activeTableId) ||
        (activeTableId ? { tableId: activeTableId } : null) ||
        tables[0] ||
        null;
      const workspaceContextChanged =
        resolvedWorkspaceId !== workspaceId ||
        resolvedConversationId !== conversationId ||
        (nextTable?.tableId && nextTable.tableId !== tableId);
      const nextContextEpoch = workspaceContextChanged ? contextEpoch + 1 : contextEpoch;
      const nextTableName =
        nextTable?.name ||
        nextTable?.tableName ||
        nextTable?.meta?.name ||
        nextTable?.tableId ||
        "";

      const showReader = !isEmbed && pageMode === "user" && needsReader(nextTable);
      let selectedTableEnvelope = null;
      if (nextTable?.tableId && !showReader) {
        const switchResponse = context.activeTableId === nextTable.tableId ? null : await switchTableV2(nextTable.tableId, { workspaceId: resolvedWorkspaceId, conversationId: resolvedConversationId });
        selectedTableEnvelope = await loadTableEnvelope(nextTable.tableId, switchResponse, getTableV2);
        if (!isEnvelopeSuccess(selectedTableEnvelope) || !selectedTableEnvelope.data?.table) throw new Error(selectedTableEnvelope.message || "Table could not be loaded");
      }
      setTableSearchQuery("");
      hydratedWorkspaceTablesKeyRef.current = resolvedWorkspaceId !== workspaceId
        ? `${resolvedWorkspaceId}\n`
        : "";
      setWorkspaceId(resolvedWorkspaceId);
      setConversationId(resolvedConversationId);
      setWorkspaceTables(tables);
      setWorkspaceTablesStatus(tables.length ? "" : "No tables found in this workspace.");
      if (workspaceContextChanged) {
        setContextEpoch(nextContextEpoch);
      }
      setPendingPlan(null);
      setHighlightRefs([]);
      clearSelection();
      setEditorValue("");
      setReplayInfo("");

      if (!isEmbed) {
        const url = new URL(window.location.href);
        url.searchParams.set("workspaceId", resolvedWorkspaceId);
        if (resolvedConversationId) {
          url.searchParams.set("conversationId", resolvedConversationId);
        }
        if (nextTable?.tableId) {
          url.searchParams.set("tableId", nextTable.tableId);
        }
        window.history.replaceState({}, "", url.toString());
      }

      if (showReader) {
        ++tableLoadRequestIdRef.current;
        setTableId(""); setTable(null); setHistory([]); setPreviewSummary(null); setPreviewWindow(null);
        setReader({ ...nextTable, workspaceId: resolvedWorkspaceId });
        setNavigationCollapsed(false);
        return;
      }
      if (nextTable?.tableId) {
        setTableId(nextTable.tableId);
        if (workspaceContextChanged) {
          appendContextSwitchMessage({
            workspaceId: resolvedWorkspaceId,
            conversationId: resolvedConversationId,
            tableId: nextTable.tableId,
            tableName: nextTableName,
            contextEpoch: nextContextEpoch,
          });
        }
        const tableEnvelope = await loadTableState(nextTable.tableId, { ...selectedTableEnvelope, data: { ...selectedTableEnvelope.data, tableId: nextTable.tableId } });
        if (!isEnvelopeSuccess(tableEnvelope)) return;
        setStatus(`Workspace switched to ${resolvedWorkspaceId}.`);
      } else {
        ++tableLoadRequestIdRef.current;
        setTableId(""); setTable(null); setHistory([]); setPreviewSummary(null); setPreviewWindow(null);
        const url = new URL(window.location.href); url.searchParams.delete("tableId"); window.history.replaceState({}, "", url.toString());
        setStatus(`Workspace switched to ${resolvedWorkspaceId}.`);
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      setError(message);
      setWorkspaceTablesStatus(message);
    } finally {
      setBusy(false);
    }
  }

  function openResourceDeleteDialog(kind) {
    if (currentWorkspaceRole !== "owner") {
      return;
    }
    const dialog = kind === "workspace"
      ? {
          kind,
          id: workspaceId,
          name: currentWorkspace?.name || workspaceId,
          tableCount: workspaceTables.length,
        }
      : {
          kind: "table",
          id: tableId,
          name: activeTableName || tableId,
          rowCount: tableRowCount,
          columnCount: tableColumnCount,
        };
    setResourceMenuOpen(false);
    setDeleteConfirmation("");
    setDeleteStatus("");
    setDeleteDialog(dialog);
  }

  function closeResourceDeleteDialog() {
    if (busy) {
      return;
    }
    setDeleteDialog(null);
    setDeleteConfirmation("");
    setDeleteStatus("");
  }

  async function createStarterTableInWorkspace(targetWorkspaceId, targetConversationId) {
    const nextTableId = nextTxId("tbl");
    const seedTable = buildDemoTable();
    seedTable.meta = {
      ...(seedTable.meta || {}),
      name: copy("未命名表格", "Untitled table"),
      description: copy("新的空白表格", "New blank table"),
    };
    seedTable.rows = [];
    seedTable.version = 1;
    const bootstrapEnvelope = readEnvelope(
      await bootstrapTableV2(nextTableId, seedTable, { workspaceId: targetWorkspaceId }),
    );
    if (bootstrapEnvelope.code !== 0) {
      throw new Error(bootstrapEnvelope.message || copy("无法创建新的空白表格。", "Could not create a new blank table."));
    }
    const switchResult = readEnvelope(await switchTableV2(nextTableId, {
      workspaceId: targetWorkspaceId,
      conversationId: targetConversationId,
    }));
    if (!isEnvelopeSuccess(switchResult)) throw new Error(switchResult.message || "Table created, but opening it failed");
    setWorkspaceId(targetWorkspaceId);
    setWorkspaceDraft(targetWorkspaceId);
    setConversationId(targetConversationId);
    setTableId(nextTableId);
    await loadTableState(nextTableId, bootstrapEnvelope);
    const createdTable = {
      tableId: nextTableId,
      workspaceId: targetWorkspaceId,
      name: seedTable.meta.name,
      rowCount: 0,
      columnCount: seedTable.columns?.length || 0,
      version: 1,
    };
    setWorkspaceTables((previous) => targetWorkspaceId === workspaceId ? [createdTable, ...previous] : [createdTable]);
    setWorkspaceTablesStatus("");
    setContextEpoch((value) => value + 1);
    setPendingPlan(null);
    clearSelection();
    await Promise.all([
      refreshHistory(nextTableId),
      refreshPreviewViews(nextTableId),
    ]);
    if (!isEmbed) {
      const url = new URL(window.location.href);
      url.searchParams.set("workspaceId", targetWorkspaceId);
      url.searchParams.set("conversationId", targetConversationId);
      url.searchParams.set("tableId", nextTableId);
      window.history.replaceState({}, "", url.toString());
    }
    return createdTable;
  }

  async function confirmResourceDeletion() {
    if (!deleteDialog || deleteConfirmation.trim() !== deleteDialog.name.trim()) {
      return;
    }
    setBusy(true);
    setError("");
    setDeleteStatus(copy("正在永久删除…", "Deleting permanently…"));
    try {
      if (deleteDialog.kind === "table") {
        const envelope = readEnvelope(
          await deleteTableV2(deleteDialog.id, {
            confirmationName: deleteConfirmation.trim(),
            workspaceId,
            conversationId,
          }),
        );
        if (envelope.code !== 0) {
          throw new Error(envelope.message || envelope.data?.error?.message || copy("表格删除失败。", "Table deletion failed."));
        }
        const data = envelope.data || {};
        const remainingTables = workspaceTables.filter((item) => item.tableId !== deleteDialog.id);
        setWorkspaceTables(remainingTables);
        setPendingPlan(null);
        if (data.nextTableId) {
          const nextTable = remainingTables.find((item) => item.tableId === data.nextTableId) || {
            tableId: data.nextTableId,
            name: data.nextTableName,
            workspaceId,
          };
          await switchActiveTable(nextTable.tableId, nextTable.name, nextTable);
        } else {
          await createStarterTableInWorkspace(workspaceId, conversationId);
        }
        setStatus(copy(`已删除表格「${deleteDialog.name}」。`, `Deleted table “${deleteDialog.name}”.`));
      } else {
        const envelope = readEnvelope(
          await deleteWorkspaceV2(deleteDialog.id, deleteConfirmation.trim()),
        );
        if (envelope.code !== 0) {
          throw new Error(envelope.message || envelope.data?.error?.message || copy("工作区删除失败。", "Workspace deletion failed."));
        }
        const data = envelope.data || {};
        const nextWorkspaceId = data.workspaceId;
        const nextConversationId = data.conversationId;
        if (!nextWorkspaceId || !nextConversationId) {
          throw new Error(copy("删除成功，但无法解析下一个工作区。", "Deleted, but the next workspace could not be resolved."));
        }
        const workspacesEnvelope = readEnvelope(await listWorkspacesV2(50));
        const nextWorkspaceOptions = Array.isArray(workspacesEnvelope.data?.workspaces)
          ? workspacesEnvelope.data.workspaces
          : [];
        setWorkspaceOptions(nextWorkspaceOptions);
        setWorkspaceId(nextWorkspaceId);
        setWorkspaceDraft(nextWorkspaceId);
        setConversationId(nextConversationId);
        setCollaborationRole(null);

        const tablesEnvelope = readEnvelope(
          await listTablesV2("", 30, { workspaceId: nextWorkspaceId }),
        );
        if (tablesEnvelope.code !== 0) {
          throw new Error(tablesEnvelope.message || copy("无法加载下一个工作区。", "Could not load the next workspace."));
        }
        const nextTables = Array.isArray(tablesEnvelope.data?.tables) ? tablesEnvelope.data.tables : [];
        setWorkspaceTables(nextTables);
        const nextTable = nextTables.find((item) => item.tableId === data.activeTableId) || nextTables[0] || null;
        if (nextTable) {
          await switchActiveTable(nextTable.tableId, nextTable.name, {
            ...nextTable,
            workspaceId: nextWorkspaceId,
            conversationId: nextConversationId,
          });
        } else {
          await createStarterTableInWorkspace(nextWorkspaceId, nextConversationId);
        }
        setStatus(copy(`已删除工作区「${deleteDialog.name}」。`, `Deleted workspace “${deleteDialog.name}”.`));
      }
      setDeleteDialog(null);
      setDeleteConfirmation("");
      setDeleteStatus("");
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      setDeleteStatus(message);
      setError(message);
    } finally {
      setBusy(false);
    }
  }

  async function handleAgentEvents(events = []) {
    if (!Array.isArray(events) || !events.length) {
      return;
    }
    if (events.some((event) => event?.type === "table_created")) {
      setNavigationRefresh((value) => value + 1);
    }
    for (const event of events) {
      if (!event || typeof event !== "object") {
        continue;
      }
      if (event.type === "table_created") {
        pushExecutionLog({
          id: `table_created_${Date.now()}`,
          label: "Table Created",
          status: "success",
          latencyMs: 0,
          message: event.tableName || event.tableId,
          content: event.tableId,
          at: new Date().toISOString(),
        });
      }
      if (event.type === "switch_table") {
        await switchActiveTable(event.tableId, event.tableName || "", {
          workspaceId: event.workspaceId,
          conversationId: event.conversationId,
        });
      }
      if (event.type === "table_updated" && event.tableId) {
        if (event.tableId === tableId) {
          await loadTableState(event.tableId);
        }
      }
    }
  }

  function extractHighlightRefs(appliedTx, currentTable) {
    const writeSet = appliedTx?.original_tx?.write_set || [];
    const refs = [];
    const columnsById = new Map(
      getOrderedColumns(currentTable).map((column) => [column.id, column.key]),
    );

    for (const ref of writeSet) {
      if (typeof ref !== "string") {
        continue;
      }

      if (ref.startsWith("cell:")) {
        const [, rowId, columnKey] = ref.split(":");
        if (rowId && columnKey) {
          refs.push({ rowId, columnKey });
        }
        continue;
      }

      if (ref.startsWith("row:")) {
        const [, rowId] = ref.split(":");
        if (rowId) {
          for (const column of getOrderedColumns(currentTable)) {
            refs.push({ rowId, columnKey: column.key });
          }
        }
        continue;
      }

      if (ref.startsWith("column:")) {
        const [, columnId] = ref.split(":");
        const columnKey = columnsById.get(columnId);
        if (columnKey && Array.isArray(currentTable?.rows)) {
          for (const row of currentTable.rows) {
            refs.push({ rowId: row.id, columnKey });
          }
        }
      }
    }

    return dedupeRefs(refs);
  }

  function updateDirectCellEditor(nextEditor) {
    directCellEditorRef.current = nextEditor;
    setDirectCellEditor(nextEditor);
  }

  function clearSelection() {
    updateDirectCellEditor(null);
    setSelectionAnchor(null);
    setSelectionFocus(null);
  }

  function handleCellPointerDown(event, rowId, columnKey, { focusCell = false } = {}) {
    if (event.button !== 0 || event.target.closest?.("input, textarea, .grid-fill-handle")) return;
    const cell = { rowId, columnKey };
    if (focusCell) {
      event.currentTarget.focus({ preventScroll: true });
    }
    if (!directCellEditorRef.current) {
      setCellSaveState({ tone: "idle", message: "" });
    }
    if (!event.shiftKey || !selectionAnchor) setSelectionAnchor(cell);
    setSelectionFocus(cell);
    setIsSelecting(true);
    setOverlayTick((value) => value + 1);
  }

  function handleCellPointerEnter(rowId, columnKey) {
    if (!isSelecting) {
      return;
    }

    setSelectionFocus({ rowId, columnKey });
    setOverlayTick((value) => value + 1);
  }

  function getCellDescriptor(rowId, columnKey) {
    const rowIndex = rowIndexById.get(rowId);
    const columnIndex = columnIndexByKey.get(columnKey);
    if (rowIndex === undefined || columnIndex === undefined) {
      return null;
    }
    const row = visibleRows[rowIndex];
    const column = orderedColumns[columnIndex];
    if (!row || !column) {
      return null;
    }
    return {
      rowId,
      columnKey,
      row,
      column,
      rowIndex,
      columnIndex,
      value: row.cells?.[columnKey],
    };
  }

  function focusSelectedCell(rowId, columnKey) {
    window.requestAnimationFrame(() => {
      const row = visibleRows.find((value) => value.id === rowId), column = orderedColumns.find((value) => value.key === columnKey);
      const merge = getMergedCellFocus({ table, rows: visibleRows, columns: orderedColumns, row, column });
      const focusRow = merge?.anchorRowId || rowId, focusColumn = merge?.anchorColumnKey || columnKey;
      scrollCellIntoView(focusRow, focusColumn);
      document.getElementById(getExcelCellDomId(table, focusRow, focusColumn))?.focus({ preventScroll: true });
    });
  }

  function scrollCellIntoView(rowId, columnKey) {
    const viewport = gridViewportRef.current;
    const cell = document.getElementById(getExcelCellDomId(table, rowId, columnKey));
    if (!viewport || !cell) {
      return;
    }
    const viewportRect = viewport.getBoundingClientRect();
    const cellRect = cell.getBoundingClientRect();
    const rowHeaderWidth = viewport.querySelector(".row-header-cell")?.getBoundingClientRect().width || 0;
    const frozenColumnWidth = gridGeometry.columnSizes?.slice(0, personalFreeze.counts.frozenColumns).reduce((sum, size) => sum + size, 0) || 0;
    const visibleLeft = viewportRect.left + rowHeaderWidth + ((columnIndexByKey.get(columnKey) ?? 0) >= personalFreeze.counts.frozenColumns ? frozenColumnWidth : 0);
    const visibleRight = viewportRect.right;
    const visibleWidth = Math.max(0, visibleRight - visibleLeft);
    if (cellRect.left < visibleLeft) {
      viewport.scrollLeft = Math.max(0, viewport.scrollLeft - (visibleLeft - cellRect.left));
    } else if (cellRect.right > visibleRight && cellRect.width <= visibleWidth) {
      viewport.scrollLeft += cellRect.right - visibleRight;
    }
    const headerHeight = viewport.querySelector("thead")?.getBoundingClientRect().height || 0;
    const frozenRowHeight = gridGeometry.rowSizes?.slice(0, personalFreeze.counts.frozenRows).reduce((sum, size) => sum + size, 0) || 0;
    const visibleTop = viewportRect.top + headerHeight + ((rowIndexById.get(rowId) ?? 0) >= personalFreeze.counts.frozenRows ? frozenRowHeight : 0);
    if (cellRect.top < visibleTop) viewport.scrollTop = Math.max(0, viewport.scrollTop - (visibleTop - cellRect.top));
    else if (cellRect.bottom > viewportRect.bottom) viewport.scrollTop += cellRect.bottom - viewportRect.bottom;
  }

  function moveCellSelection(rowId, columnKey, movement) {
    if (!movement || !visibleRows.length || !orderedColumns.length) {
      return;
    }
    const rowIndex = rowIndexById.get(rowId);
    const columnIndex = columnIndexByKey.get(columnKey);
    if (rowIndex === undefined || columnIndex === undefined) {
      return;
    }

    let nextRowIndex = rowIndex;
    let nextColumnIndex = columnIndex;
    if (movement.axis === "row") {
      nextRowIndex = Math.max(0, Math.min(visibleRows.length - 1, rowIndex + movement.step));
    } else {
      const flatIndex = rowIndex * orderedColumns.length + columnIndex;
      const nextFlatIndex = Math.max(
        0,
        Math.min(visibleRows.length * orderedColumns.length - 1, flatIndex + movement.step),
      );
      nextRowIndex = Math.floor(nextFlatIndex / orderedColumns.length);
      nextColumnIndex = nextFlatIndex % orderedColumns.length;
    }

    const nextCell = {
      rowId: visibleRows[nextRowIndex].id,
      columnKey: orderedColumns[nextColumnIndex].key,
    };
    setSelectionAnchor(nextCell);
    setSelectionFocus(nextCell);
    setEditorValue(formatValue(
      visibleRows[nextRowIndex].cells?.[nextCell.columnKey],
      orderedColumns[nextColumnIndex],
    ));
    setOverlayTick((value) => value + 1);
    focusSelectedCell(nextCell.rowId, nextCell.columnKey);
  }

  function beginDirectCellEdit(rowId, columnKey, options = {}) {
    if (busy || isReadOnly) {
      return;
    }
    const cell = getCellDescriptor(rowId, columnKey);
    if (!cell) {
      return;
    }
    const value = options.value ?? formatValue(cell.value, cell.column);
    const nextEditor = {
      rowId,
      columnKey,
      value,
      originalValue: formatValue(cell.value, cell.column),
      selectOnFocus: options.selectOnFocus !== false,
    };
    setSelectionAnchor({ rowId, columnKey });
    setSelectionFocus({ rowId, columnKey });
    setEditorValue(value);
    setCellSaveState({ tone: "editing", message: copy("编辑中", "Editing") });
    updateDirectCellEditor(nextEditor);
  }

  function cancelDirectCellEdit() {
    const editor = directCellEditorRef.current;
    if (!editor) {
      return;
    }
    setEditorValue(editor.originalValue);
    setCellSaveState({ tone: "idle", message: copy("已取消修改", "Edit cancelled") });
    updateDirectCellEditor(null);
    focusSelectedCell(editor.rowId, editor.columnKey);
  }

  async function bootstrapDemo() {
    return withBusy(async () => {
      const json = await bootstrapTableV2(tableId, buildDemoTable(), { workspaceId });
      applyEnvelope(json);
      setReplayInfo("");
      clearSelection();
      setHighlightRefs([]);
      await Promise.all([refreshHistory(), refreshPreviewViews()]);
      return json;
    });
  }

  async function initializeProduct() {
    return withBusy(async () => {
      setStatus("Loading your workspace...");
      const { context, tablesEnvelope } = await loadInitialWorkspace(
        {
          workspaceId: embedConfig.workspaceId,
          conversationId: embedConfig.conversationId,
        },
        { getContext: getWorkspaceContextV2, listTables: listTablesV2 },
      );
      const resolvedWorkspaceId = context.workspaceId || workspaceId;
      const resolvedConversationId = context.conversationId || conversationId;
      hydratedWorkspaceTablesKeyRef.current = `${resolvedWorkspaceId}\n`;
      setWorkspaceId(resolvedWorkspaceId);
      setWorkspaceDraft(resolvedWorkspaceId);
      setConversationId(resolvedConversationId);

      const tables = Array.isArray(tablesEnvelope.data?.tables)
        ? tablesEnvelope.data.tables
        : [];
      setWorkspaceTables(tables);
      setWorkspaceTablesStatus(tables.length ? "" : "No tables found in this workspace.");

      const preferredTableId =
        (embedConfig.tableId !== DEMO_TABLE_ID ? embedConfig.tableId : "") ||
        context.activeTableId;
      const activeTable =
        tables.find((item) => item.tableId === preferredTableId) ||
        (preferredTableId ? { tableId: preferredTableId } : null) ||
        tables[0] ||
        null;

      if (activeTable?.tableId && !isEmbed && pageMode === "user" && needsReader(activeTable)) {
        setTableId("");
        setReader({ ...activeTable, workspaceId: resolvedWorkspaceId });
        setNavigationCollapsed(false);
        return tablesEnvelope;
      }
      if (activeTable?.tableId) {
        const nextTableId = activeTable.tableId;
        setTableId(nextTableId);
        const switchResponse = context.activeTableId === nextTableId
          ? null
          : switchTableV2(nextTableId, {
              workspaceId: resolvedWorkspaceId,
              conversationId: resolvedConversationId,
            });
        const tableEnvelope = await loadTableState(nextTableId, switchResponse);
        if (!isEnvelopeSuccess(tableEnvelope)) return tableEnvelope;
        const url = new URL(window.location.href);
        url.searchParams.set("tableId", nextTableId);
        if (resolvedWorkspaceId) {
          url.searchParams.set("workspaceId", resolvedWorkspaceId);
        }
        if (resolvedConversationId) {
          url.searchParams.set("conversationId", resolvedConversationId);
        }
        window.history.replaceState({}, "", url.toString());
        return tablesEnvelope;
      }

      const nextTableId = embedConfig.token ? nextTxId("tbl") : DEMO_TABLE_ID;
      const seedTable = buildDemoTable();
      seedTable.meta = {
        ...(seedTable.meta || {}),
        name: lang === "zh" ? "我的第一张表" : "My First Table",
      };
      const bootstrapEnvelope = readEnvelope(
        await bootstrapTableV2(nextTableId, seedTable, {
          workspaceId: resolvedWorkspaceId,
        }),
      );
      if (bootstrapEnvelope.code !== 0) {
        throw new Error(bootstrapEnvelope.message || "Failed to create your first table.");
      }

      setTableId(nextTableId);
      await loadTableState(nextTableId, bootstrapEnvelope);
      setReplayInfo("");
      clearSelection();
      setHighlightRefs([]);
      await switchTableV2(nextTableId, {
        workspaceId: resolvedWorkspaceId,
        conversationId: resolvedConversationId,
      });
      await Promise.all([
        refreshHistory(nextTableId),
        refreshPreviewViews(nextTableId),
      ]);

      const createdTable = {
        tableId: nextTableId,
        workspaceId: resolvedWorkspaceId,
        name: seedTable.meta.name,
      };
      setWorkspaceTables([createdTable]);
      setWorkspaceTablesStatus("");
      const url = new URL(window.location.href);
      url.searchParams.set("tableId", nextTableId);
      if (resolvedWorkspaceId) {
        url.searchParams.set("workspaceId", resolvedWorkspaceId);
      }
      if (resolvedConversationId) {
        url.searchParams.set("conversationId", resolvedConversationId);
      }
      window.history.replaceState({}, "", url.toString());
      return bootstrapEnvelope;
    }).finally(() => setProductInitialized(true));
  }

  async function refreshTable(targetTableId = tableId) {
    return withBusy(async () => {
      const json = await getTableV2(targetTableId);
      applyEnvelope(json, targetTableId);
      await refreshPreviewViews(targetTableId);
      return json;
    });
  }

  async function runReplay() {
    return withBusy(async () => {
      const json = await replayTableV2(tableId);
      applyEnvelope(json);
      setReplayInfo(
        json?.data?.error?.matchesCurrent === true
          ? "History replay matches the current table."
          : "History replay finished. Check the match result.",
      );
      await refreshPreviewViews();
      return json;
    });
  }

  async function finishHumanChange(json, targetTableId, scope, action = "edit") {
    if (scope !== liveHistoryScope.current) return json;
    applyEnvelope(json, targetTableId);
    const succeeded = isCommittedChange(json);
    if (succeeded) {
      editingDraftsRef.current.delete(scope); setRecoverableDraft(null);
      const applied = json.data?.appliedTx || json.data?.changeSet?.appliedTx;
      if (applied?.id) setHistory((items) => [applied, ...items.filter((item) => item.id !== applied.id)]);
      setHighlightRefs(extractHighlightRefs(applied, json.data?.table || table));
      const label = {
        undo: copy("已撤销", "Undone"),
        redo: copy("已重做", "Redone"),
        approval: copy("已确认并保存", "Approved and saved"),
      }[action];
      setCellSaveState({
        tone: "saved",
        label,
        message: label
          ? (json.data?.refreshWarning ? copy(`${label}，请刷新表格查看结果。`, `${label}. Reload the table to see the result.`) : copy(`${label}。`, `${label}.`))
          : (json.data?.refreshWarning ? copy("已保存，刷新失败，请刷新表格。", "Saved. Reload to view the updated table.") : copy("已保存，可撤销。", "Saved. You can undo this change.")),
      });
    } else {
      rememberEditingDraft();
      setRecoverableDraft(editingDraftsRef.current.get(scope) || null);
      const conflict = ["conflict", "history_conflict", "precondition_failed"].includes(json?.data?.error?.type) || json?.data?.type === "conflict";
      setCellSaveState({ tone: conflict ? "conflict" : "error", message: conflict
        ? copy("版本或目标发生变化，输入已保留；刷新后检查再重试。", "Version or target changed. Input kept; refresh and review before retrying.")
        : (json?.message || copy("保存失败，输入已保留，请重试。", "Save failed. Input kept; try again.")) });
    }
    const refreshed = await Promise.allSettled([refreshHistory(targetTableId), refreshPreviewViews(targetTableId)]);
    if (scope === liveHistoryScope.current && succeeded && refreshed.some((result) => result.status === "rejected")) {
      setStatus(copy("修改已保存；部分视图刷新失败，请刷新表格。", "Change saved; some views could not refresh. Reload the table."));
    }
    return json;
  }

  async function runHistoryAction(action) {
    const retry = historyRetryRef.current;
    const candidate = retry?.context?.scope === historyScope && retry?.context?.action === action ? { id: retry.payload.targetTransactionId } : historyActions[action];
    if (mutationRetryRef.current || approvalRetryRef.current || isReadOnly || !candidate || directCellEditor || hasPendingFormulaEdit() || pendingPlan) return makeClientEnvelope(copy("请先完成当前编辑或确认待处理变更。", "Finish editing or review the pending change first."));
    const scope = historyScope, targetTableId = tableId;
    return withBusy(async () => {
      setCellSaveState({ tone: "saving", message: copy(action === "undo" ? "正在撤销…" : "正在重做…", action === "undo" ? "Undoing…" : "Redoing…") });
      try {
        const editLease = await ensureEditLease(targetTableId);
        const effectiveTxId = nextTxId(`tx_${action}`);
        const json = await submitReviewedChange({ pending: historyRetryRef, key: `${scope}:${action}:${candidate.id}`, context: { scope, targetTableId, action },
          payload: { id: `cs_${effectiveTxId}`, txId: effectiveTxId, targetTransactionId: candidate.id, approvalMode: "manual",
            meta: { history_session_id: historySessionRef.current, ...(editLease ? { editLease } : {}) } },
          create: (payload) => (action === "undo" ? createUndoChangeSetV2 : createRedoChangeSetV2)(targetTableId, payload),
          get: getChangeSetV2, review: reviewChangeSetV2, commit: commitChangeSetV2, getTable: () => getTableV2(targetTableId) });
        return await finishHumanChange(json, targetTableId, scope, action);
      } catch (failure) {
        if (scope === liveHistoryScope.current) setCellSaveState({ tone: "error", message: copy("保存结果未确认，请重试同一操作以核实，避免重复写入。", "Save is unconfirmed. Retry the same action to reconcile its result.") });
        throw failure;
      }
    });
  }

  async function reconcilePendingSave() {
    const ref = mutationRetryRef.current ? mutationRetryRef : historyRetryRef.current ? historyRetryRef : approvalRetryRef;
    const pending = ref.current;
    if (!pending?.context) return;
    return withBusy(async () => {
      const { targetTableId, scope, action } = pending.context;
      const json = await submitReviewedChange({ pending: ref, key: pending.key, payload: pending.payload, context: pending.context,
        create: (payload) => action === "edit" ? createChangeSetV2(targetTableId, payload) : action === "approval" ? getChangeSetV2(payload.id) : (action === "undo" ? createUndoChangeSetV2 : createRedoChangeSetV2)(targetTableId, payload),
        get: getChangeSetV2, review: reviewChangeSetV2, commit: commitChangeSetV2, getTable: () => getTableV2(targetTableId) });
      await finishHumanChange(json, targetTableId, scope, action);
      if (isCommittedChange(json) && scope === liveHistoryScope.current && action === "edit") updateDirectCellEditor(null);
      if (isCommittedChange(json) && scope !== liveHistoryScope.current) setStatus(copy("上次修改已确认保存；切回原表格查看。", "Previous change is confirmed saved. Return to its table to view it."));
      return json;
    });
  }
  async function runUndo() { return runHistoryAction("undo"); }
  async function runRedo() { return runHistoryAction("redo"); }

  async function runTransaction(ops, { baseVersion = currentVersion, txId, targetTableId = tableId, previewId = null, sourceTableVersions,
    userIntent = "Apply a user-confirmed table change" } = {}) {
    if (historyRetryRef.current || approvalRetryRef.current) return makeClientEnvelope(copy("请先核实上次保存结果。", "Reconcile the previous save first."));
    if (isReadOnly) return makeClientEnvelope(copy("当前为只读，请先取得编辑权。", "Read-only. Acquire editing access first."));
    const scope = historyScope;
    return withBusy(async () => {
      setCellSaveState({ tone: "saving", message: copy("正在保存…", "Saving…") });
      try {
        const editLease = await ensureEditLease(targetTableId);
        const effectiveTxId = txId || nextTxId("tx_ui");
        const json = await submitReviewedChange({ pending: mutationRetryRef, key: `${historyActorId}:${workspaceId}:${targetTableId}:${JSON.stringify(ops)}:${JSON.stringify(sourceTableVersions || {})}`, context: { scope, targetTableId, action: "edit" },
          payload: { id: `cs_${effectiveTxId}`, txId: effectiveTxId, baseVersion, ops, approvalMode: "manual", userIntent,
            meta: { history_session_id: historySessionRef.current, ...(sourceTableVersions ? { sourceTableVersions } : {}), ...(editLease ? { editLease } : {}) }, ...(previewId ? { previewId } : {}) },
          create: (payload) => createChangeSetV2(targetTableId, payload), get: getChangeSetV2,
          review: reviewChangeSetV2, commit: commitChangeSetV2, getTable: () => getTableV2(targetTableId) });
        if (isCommittedChange(json) && targetTableId !== tableId && scope === liveHistoryScope.current) await switchActiveTable(targetTableId);
        return await finishHumanChange(json, targetTableId, targetTableId === tableId ? scope : liveHistoryScope.current);
      } catch (failure) {
        if (scope === liveHistoryScope.current) { rememberEditingDraft(); setRecoverableDraft(editingDraftsRef.current.get(scope) || null); setCellSaveState({ tone: "error", message: failure.message === "unresolved_submission"
          ? copy("上次保存结果未确认，请重试上次操作后再修改。", "Previous save is unconfirmed. Retry that action before making another change.")
          : copy("保存结果未确认，输入已保留。请重试同一操作以核实。", "Save is unconfirmed. Input kept. Retry the same action to reconcile it.") }); }
        throw failure;
      }
    });
  }

  function getMergeActionReason(action = selectionMergeAction) {
    const reasonByCode = {
      no_selection: copy("请先选择一个矩形单元格区域。", "Select a rectangular cell range first."),
      too_small: copy("至少选择两个单元格才能合并。", "Select at least two cells to merge."),
      overlap: copy("当前选区与已有合并区域重叠。", "The selection overlaps an existing merged region."),
      imported_merge: copy(
        "当前选区与 Excel 导入的合并区域重叠，暂不能在这里修改。",
        "The selection overlaps an imported Excel merged region and cannot be changed here yet.",
      ),
      not_rectangle: copy("合并选区必须是完整矩形。", "The merge selection must be one complete rectangle."),
      not_contiguous: copy(
        "隐藏的行或列使当前选区不连续。",
        "Hidden rows or columns make this selection non-contiguous.",
      ),
    };
    return reasonByCode[action?.reasonCode] || action?.reason || "";
  }

  function hasPendingFormulaEdit() {
    if (pageMode !== "user" || !selectedCells.length || cellSaveState.tone !== "editing") {
      return false;
    }
    return selectedCells.length > 1 || editorValue !== formatValue(
      selectedCells[0].value,
      selectedCells[0].column,
    );
  }

  async function savePendingFormulaEditBeforeStructureChange() {
    if (!hasPendingFormulaEdit()) {
      return { ok: true, baseVersion: currentVersion };
    }
    const envelope = await handleFormulaBarSubmit();
    if (!isEnvelopeSuccess(envelope)) {
      return { ok: false, envelope };
    }
    return {
      ok: true,
      baseVersion: Number(
        envelope.data?.table?.version ?? envelope.data?.currentVersion ?? currentVersion + 1,
      ),
    };
  }

  async function handleMergeSelection() {
    if (busy || isReadOnly || !selectionMergeAction.enabled) {
      return null;
    }
    const isUnmerge = selectionMergeAction.action === "unmerge";
    const label = isUnmerge ? "Unmerge Cells" : "Merge Cells";
    const pendingEdit = await savePendingFormulaEditBeforeStructureChange();
    if (!pendingEdit.ok) {
      return pendingEdit.envelope;
    }
    setStatus(isUnmerge
      ? copy("正在取消合并…", "Unmerging cells...")
      : copy("正在合并选区…", "Merging selection..."));
    const envelope = await recordAndRun(label, () => runTransaction(
      [buildMergeOperation(selectionMergeAction)],
      {
        baseVersion: pendingEdit.baseVersion,
        txId: nextTxId(isUnmerge ? "tx_unmerge" : "tx_merge"),
        userIntent: isUnmerge
          ? `Unmerge selected region ${selectionMergeAction.mergeId}`
          : `Merge selected region ${selectionSummary} while preserving all cell values`,
      },
    ));
    if (isEnvelopeSuccess(envelope)) {
      setStatus(isUnmerge
        ? copy("已取消合并，单元格值保持不变，可撤销。", "Cells unmerged with values preserved; this can be undone.")
        : copy("选区已合并，单元格值保持不变，可撤销。", "Selection merged with values preserved; this can be undone."));
    }
    return envelope;
  }

  async function handleInsertSelectedRow(position) {
    const targetRow = position === "before" ? selectedTopRow : selectedBottomRow;
    if (busy || isReadOnly || !targetRow) {
      return null;
    }
    const isBefore = position === "before";
    const label = isBefore ? "Insert Row Above" : "Insert Row Below";
    const pendingEdit = await savePendingFormulaEditBeforeStructureChange();
    if (!pendingEdit.ok) {
      return pendingEdit.envelope;
    }
    setStatus(isBefore
      ? copy("正在上方插入新行…", "Inserting row above...")
      : copy("正在下方插入新行…", "Inserting row below..."));
    const envelope = await recordAndRun(label, () => runTransaction(
      [buildInsertRowOperation(targetRow.id, position)],
      {
        baseVersion: pendingEdit.baseVersion,
        txId: nextTxId(isBefore ? "tx_insert_above" : "tx_insert_below"),
        userIntent: `Insert one row ${position} row ${targetRow.id}`,
      },
    ));
    if (isEnvelopeSuccess(envelope)) {
      setStatus(isBefore
        ? copy("已在选区上方插入新行，可撤销。", "Inserted a row above the selection; this can be undone.")
        : copy("已在选区下方插入新行，可撤销。", "Inserted a row below the selection; this can be undone."));
    }
    return envelope;
  }

  function renderSelectionStructureActions() {
    const isUnmerge = selectionMergeAction.action === "unmerge";
    const mergeTitle = selectionMergeAction.enabled
      ? (isUnmerge
          ? copy("取消当前合并区域，保留每个单元格的值", "Unmerge this region and preserve every cell value")
          : copy("仅改变显示结构；不会清空其他单元格的值", "Change presentation only; values in every cell are preserved"))
      : getMergeActionReason();
    return (
      <SelectionStructureActions
        busy={busy}
        copy={copy}
        isReadOnly={isReadOnly}
        mergeTitle={mergeTitle}
        onInsertRow={handleInsertSelectedRow}
        onMergeSelection={handleMergeSelection}
        selectedBottomRow={selectedBottomRow}
        selectedTopRow={selectedTopRow}
        selectionMergeAction={selectionMergeAction}
      />
    );
  }

  async function commitGridResize(kind, item, size, { baseVersion = currentVersion, previousSize } = {}) {
    const normalizedSize = clampGridResizeValue(kind, size);
    if (normalizedSize === previousSize) {
      setGridResizePreview(null);
      return null;
    }

    setGridResizePreview({ kind, targetId: item.id, size: normalizedSize });
    const dimensionLabel = kind === "column"
      ? copy("列宽", "column width")
      : copy("行高", "row height");
    setStatus(copy(
      `正在保存${dimensionLabel} ${normalizedSize}px…`,
      `Saving ${dimensionLabel} ${normalizedSize}px...`,
    ));
    const json = await runTransaction(
      [buildGridResizeOperation(kind, item.id, normalizedSize)],
      {
        baseVersion,
        txId: nextTxId(kind === "column" ? "tx_resize_col" : "tx_resize_row"),
        userIntent: kind === "column"
          ? `Resize column ${item.key || item.id} to ${normalizedSize}px`
          : `Resize row ${item.id} to ${normalizedSize}px`,
      },
    );
    const succeeded = isEnvelopeSuccess(readEnvelope(json));
    setGridResizePreview((current) => (
      current?.kind === kind && current?.targetId === item.id ? null : current
    ));
    if (succeeded) {
      setStatus(copy(
        `${dimensionLabel}已保存为 ${normalizedSize}px，可撤销。`,
        `${dimensionLabel} saved at ${normalizedSize}px and can be undone.`,
      ));
    }
    return json;
  }

  function handleGridResizePointerDown(event, kind, item) {
    if (busy || isReadOnly || event.button !== 0) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();

    const startCoordinate = kind === "column" ? event.clientX : event.clientY;
    const measuredElement = kind === "column"
      ? event.currentTarget.closest("th")
      : event.currentTarget.closest("tr");
    const measuredSize = measuredElement
      ? (kind === "column"
          ? measuredElement.getBoundingClientRect().width
          : measuredElement.getBoundingClientRect().height)
      : getGridResizeValue(kind, item);
    const initialSize = clampGridResizeValue(kind, measuredSize);
    const resizeState = {
      kind,
      item,
      pointerId: event.pointerId,
      startCoordinate,
      initialSize,
      size: initialSize,
      baseVersion: currentVersion,
    };

    const detachListeners = () => {
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", handlePointerUp);
      window.removeEventListener("pointercancel", handlePointerCancel);
      window.removeEventListener("keydown", handleResizeEscape);
      document.body.classList.remove(
        kind === "column" ? "grid-resizing-column" : "grid-resizing-row",
      );
      if (gridResizeCleanupRef.current === cancelResize) {
        gridResizeCleanupRef.current = null;
      }
    };

    const cancelResize = () => {
      detachListeners();
      setGridResizePreview(null);
    };

    const handlePointerMove = (moveEvent) => {
      if (moveEvent.pointerId !== resizeState.pointerId) {
        return;
      }
      moveEvent.preventDefault();
      const coordinate = kind === "column" ? moveEvent.clientX : moveEvent.clientY;
      resizeState.size = clampGridResizeValue(
        kind,
        resizeState.initialSize + coordinate - resizeState.startCoordinate,
      );
      setGridResizePreview({ kind, targetId: item.id, size: resizeState.size });
    };

    const handlePointerUp = (upEvent) => {
      if (upEvent.pointerId !== resizeState.pointerId) {
        return;
      }
      upEvent.preventDefault();
      detachListeners();
      void commitGridResize(kind, item, resizeState.size, {
        baseVersion: resizeState.baseVersion,
        previousSize: resizeState.initialSize,
      });
    };

    const handlePointerCancel = (cancelEvent) => {
      if (cancelEvent.pointerId === resizeState.pointerId) {
        cancelResize();
      }
    };

    const handleResizeEscape = (keyEvent) => {
      if (keyEvent.key === "Escape") {
        keyEvent.preventDefault();
        cancelResize();
      }
    };

    gridResizeCleanupRef.current?.();
    gridResizeCleanupRef.current = cancelResize;
    document.body.classList.add(
      kind === "column" ? "grid-resizing-column" : "grid-resizing-row",
    );
    setGridResizePreview({ kind, targetId: item.id, size: initialSize });
    window.addEventListener("pointermove", handlePointerMove, { passive: false });
    window.addEventListener("pointerup", handlePointerUp);
    window.addEventListener("pointercancel", handlePointerCancel);
    window.addEventListener("keydown", handleResizeEscape);
  }

  function handleGridResizeKeyDown(event, kind, item) {
    const negativeKey = kind === "column" ? "ArrowLeft" : "ArrowUp";
    const positiveKey = kind === "column" ? "ArrowRight" : "ArrowDown";
    if (![negativeKey, positiveKey].includes(event.key) || busy || isReadOnly) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    const currentSize = getGridResizeValue(kind, item);
    const step = event.shiftKey ? 16 : 8;
    const nextSize = currentSize + (event.key === positiveKey ? step : -step);
    void commitGridResize(kind, item, nextSize, { previousSize: currentSize });
  }

  async function autoFitGrid(kind, ids) {
    if (!gridEditor.canWrite || !gridViewportRef.current) return false;
    try {
      const { ops, skipped } = autoFitOperations({ kind, ids, rows: visibleRows, columns: orderedColumns, viewport: gridViewportRef.current });
      const ok = await gridEditor.commitOperations(ops, copy("自适应当前已加载可见数据", "Auto-fit loaded visible data"));
      if (ok && skipped.length) setStatus(copy(`已自适应；跳过 ${skipped.length} 个合并单元格。`, `Auto-fitted; skipped ${skipped.length} merged cells.`));
      return ok;
    } catch (failure) { return gridEditor.reportFailure(failure); }
  }
  function renderColumnResizeHandle(column) {
    const size = gridResizePreview?.kind === "column" && gridResizePreview.targetId === column.id
      ? gridResizePreview.size
      : getGridResizeValue("column", column);
    return (
      <GridResizeHandle
        copy={copy}
        disabled={busy || isReadOnly}
        item={column}
        kind="column"
        onKeyDown={handleGridResizeKeyDown}
        onPointerDown={handleGridResizePointerDown}
        onAutoFit={autoFitGrid}
        size={size}
      />
    );
  }

  function renderRowResizeHandle(row) {
    const size = gridResizePreview?.kind === "row" && gridResizePreview.targetId === row.id
      ? gridResizePreview.size
      : getGridResizeValue("row", row);
    return (
      <GridResizeHandle
        copy={copy}
        disabled={busy || isReadOnly}
        item={row}
        kind="row"
        onKeyDown={handleGridResizeKeyDown}
        onPointerDown={handleGridResizePointerDown}
        onAutoFit={autoFitGrid}
        rowNumber={(rowIndexById.get(row.id) ?? 0) + 1}
        size={size}
      />
    );
  }

  async function commitDirectCellEdit(movement = null) {
    const editor = directCellEditorRef.current;
    if (!editor || directCellCommitRef.current) {
      return null;
    }
    const cell = getCellDescriptor(editor.rowId, editor.columnKey);
    if (!cell) {
      updateDirectCellEditor(null);
      return null;
    }
    if (editor.value === editor.originalValue) {
      updateDirectCellEditor(null);
      setCellSaveState({ tone: "idle", message: "" });
      moveCellSelection(editor.rowId, editor.columnKey, movement);
      return makeClientEnvelope("No cell change to save.", { ok: true });
    }

    const validationFailure = getExcelValidationFailure([cell], table, editor.value);
    if (validationFailure) {
      const json = makeClientEnvelope(validationFailure);
      setError(json.message);
      setCellSaveState({ tone: "error", message: validationFailure });
      window.requestAnimationFrame(() => directCellInputRef.current?.focus());
      return json;
    }

    const editingScope = historyScope;
    directCellCommitRef.current = true;
    const address = `${getColumnLabel(cell.columnIndex)}${cell.rowIndex + 1}`;
    setCellSaveState({
      tone: "saving",
      message: copy(`正在保存 ${address}…`, `Saving ${address}...`),
    });
    const envelope = await recordAndRun("Direct Cell Edit", () =>
      runTransaction(
        [
          {
            op: "update_cell",
            target: { by: "id", value: cell.rowId },
            column_key: cell.columnKey,
            value: parseValueByColumn(cell.column, editor.value),
          },
        ],
        {
          txId: nextTxId("tx_direct_cell"),
          userIntent: `Directly edit cell ${address}`,
        },
      ),
    );
    directCellCommitRef.current = false;
    if (editingScope !== liveHistoryScope.current) return envelope;

    if (isCommittedChange(envelope)) {
      updateDirectCellEditor(null);
      setCellSaveState({
        tone: "saved",
        message: copy(`已保存 ${address}`, `Saved ${address}`),
      });
      setStatus(copy(`已保存 ${address}`, `Saved ${address}`));
      moveCellSelection(editor.rowId, editor.columnKey, movement);
    } else {
      window.requestAnimationFrame(() => directCellInputRef.current?.focus());
    }
    return envelope;
  }

  function handleDirectCellEditorChange(event) {
    const current = directCellEditorRef.current;
    if (!current) {
      return;
    }
    const next = { ...current, value: event.target.value, selectOnFocus: false };
    setEditorValue(next.value);
    setCellSaveState({ tone: "editing", message: copy("编辑中", "Editing") });
    updateDirectCellEditor(next);
  }

  function handleDirectCellEditorKeyDown(event) {
    if (event.nativeEvent?.isComposing || event.keyCode === 229) {
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      cancelDirectCellEdit();
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      event.stopPropagation();
      void commitDirectCellEdit({ axis: "row", step: event.shiftKey ? -1 : 1 });
      return;
    }
    if (event.key === "Tab") {
      event.preventDefault();
      event.stopPropagation();
      void commitDirectCellEdit({ axis: "column", step: event.shiftKey ? -1 : 1 });
    }
  }

  function handleUserCellKeyDown(event, rowId, columnKey) {
    if (event.nativeEvent?.isComposing || event.keyCode === 229) return;
    if (gridEditor.keyDown(event)) return;
    if (busy || directCellEditorRef.current) {
      return;
    }
    if (event.key === "Enter" || event.key === "F2") {
      event.preventDefault();
      if (!isReadOnly) beginDirectCellEdit(rowId, columnKey);
      return;
    }
    if (event.key === "Backspace" || event.key === "Delete") {
      event.preventDefault();
      beginDirectCellEdit(rowId, columnKey, { value: "", selectOnFocus: false });
      return;
    }
    if (event.key === "Tab") {
      event.preventDefault();
      moveCellSelection(rowId, columnKey, { axis: "column", step: event.shiftKey ? -1 : 1 });
      return;
    }
    if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) {
      event.preventDefault();
      const movement = event.key === "ArrowUp"
        ? { axis: "row", step: -1 }
        : event.key === "ArrowDown"
          ? { axis: "row", step: 1 }
          : event.key === "ArrowLeft"
            ? { axis: "column", step: -1 }
            : { axis: "column", step: 1 };
      moveCellSelection(rowId, columnKey, movement);
      return;
    }
    if (
      !isReadOnly &&
      event.key.length === 1 &&
      !event.ctrlKey &&
      !event.metaKey &&
      !event.altKey
    ) {
      event.preventDefault();
      beginDirectCellEdit(rowId, columnKey, { value: event.key, selectOnFocus: false });
    }
  }

  function renderUserCellValue(row, column, value) {
    const editor = directCellEditor;
    if (editor?.rowId !== row.id || editor?.columnKey !== column.key) {
      return renderCellValue(table, row, column, value);
    }
    const address = `${getColumnLabel(columnIndexByKey.get(column.key) || 0)}${(rowIndexById.get(row.id) || 0) + 1}`;
    return (
      <input
        ref={directCellInputRef}
        className="direct-cell-input"
        aria-label={copy(`编辑单元格 ${address}`, `Edit cell ${address}`)}
        list={activeValidationOptionsId}
        value={editor.value}
        disabled={busy || isReadOnly}
        onMouseDown={(event) => event.stopPropagation()}
        onChange={handleDirectCellEditorChange}
        onKeyDown={handleDirectCellEditorKeyDown}
        onBlur={(event) => { if (!preserveDraftOnBlur(event)) void commitDirectCellEdit(); }}
      />
    );
  }

  async function applyEditorToSelection() {
    if (isReadOnly) {
      const json = makeClientEnvelope("Read-only embed mode cannot edit cells.");
      setError(json.message);
      return json;
    }
    if (!selectedCells.length) {
      const json = makeClientEnvelope("Select one cell or one range first.");
      setError(json.message);
      return json;
    }
    const validationFailure = getExcelValidationFailure(selectedCells, table, editorValue);
    if (validationFailure) {
      const json = makeClientEnvelope(validationFailure);
      setError(json.message);
      return json;
    }

    if (selectedCells.length === 1) {
      const onlyCell = selectedCells[0];
      return runTransaction(
        [
          {
            op: "update_cell",
            target: { by: "id", value: onlyCell.rowId },
            column_key: onlyCell.columnKey,
            value: parseValueByColumn(onlyCell.column, editorValue),
          },
        ],
        { txId: nextTxId("tx_edit_cell") },
      );
    }

    return runTransaction(
      [
        {
          op: "batch_update",
          updates: selectedCells.map((cell) => ({
            target: { by: "id", value: cell.rowId },
            column_key: cell.columnKey,
            value: parseValueByColumn(cell.column, editorValue),
          })),
        },
      ],
      { txId: nextTxId("tx_fill_range") },
    );
  }

  async function runBatchAdjust() {
    return runTransaction(
      [
        {
          op: "batch_update",
          updates: [
            {
              target: { by: "id", value: "row_002" },
              column_key: "expense",
              value: Number(cellMap.get("row_002")?.expense || 0) + 180,
            },
            {
              target: { by: "id", value: "row_003" },
              column_key: "item",
              value: "Food (batch adjusted)",
            },
          ],
        },
      ],
      { txId: nextTxId("tx_batch") },
    );
  }

  async function runAddRow() {
    const seq = history.length + 1;
    const income = 800 + seq * 120;
    return runTransaction(
      [
        {
          op: "add_row",
          cells: {
            item: `New income #${seq}`,
            income,
            expense: 0,
            balance: income,
          },
        },
      ],
      { txId: nextTxId("tx_add_row") },
    );
  }

  async function runMoveRow() {
    if (!table?.rows?.length || table.rows.length < 2) {
      const json = makeClientEnvelope("At least two rows are required to move rows.");
      setError(json.message);
      return json;
    }

    return runTransaction(
      [
        {
          op: "move_row",
          target: { by: "id", value: table.rows[0].id },
          after: { by: "id", value: table.rows[table.rows.length - 1].id },
        },
      ],
      { txId: nextTxId("tx_move_row") },
    );
  }

  async function runMoveColumn() {
    if (!orderedColumns.length || orderedColumns.length < 2) {
      const json = makeClientEnvelope("At least two columns are required to move columns.");
      setError(json.message);
      return json;
    }

    return runTransaction(
      [
        {
          op: "move_column",
          target: { by: "id", value: orderedColumns[0].id },
          after: { by: "id", value: orderedColumns[orderedColumns.length - 1].id },
        },
      ],
      { txId: nextTxId("tx_move_col") },
    );
  }

  async function runDeleteColumn() {
    if (!orderedColumns.length || orderedColumns.length < 2) {
      const json = makeClientEnvelope("Keep at least one column. Delete is blocked.");
      setError(json.message);
      return json;
    }

    return runTransaction(
      [
        {
          op: "delete_column",
          target: { by: "id", value: orderedColumns[orderedColumns.length - 1].id },
        },
      ],
      { txId: nextTxId("tx_delete_col") },
    );
  }

  async function runConflictDemo() {
    if (currentVersion <= 1) {
      const json = makeClientEnvelope(
        "Run one successful transaction first, then create one stale-version conflict.",
      );
      setError(json.message);
      return json;
    }

    return runTransaction(
      [
        {
          op: "update_cell",
          target: { by: "id", value: "row_001" },
          column_key: "income",
          value: Number(cellMap.get("row_001")?.income || 0) + 1,
        },
      ],
      {
        baseVersion: currentVersion - 1,
        txId: nextTxId("tx_conflict"),
      },
    );
  }

  async function executeNamedAction(actionId) {
    switch (actionId) {
      case "add_row":
        return runAddRow();
      case "batch_adjust":
        return runBatchAdjust();
      case "move_row":
        return runMoveRow();
      case "move_column":
        return runMoveColumn();
      case "delete_column":
        return runDeleteColumn();
      case "undo":
        return runUndo();
      case "replay":
        return runReplay();
      case "conflict_demo":
        return runConflictDemo();
      case "reset_demo":
        return bootstrapDemo();
      case "refresh_table":
        return refreshTable();
      default:
        return makeClientEnvelope(`Unknown action "${actionId}".`);
    }
  }

  async function recordAndRun(label, runner) {
    const started = performance.now();
    const json = await runner();
    const envelope = readEnvelope(json);
    const latencyMs = Math.round(performance.now() - started);

    pushExecutionLog({
      id: `${label}_${Date.now()}`,
      label,
      status: isEnvelopeSuccess(envelope) ? "success" : "error",
      latencyMs,
      message: envelope.message,
      content: envelope.data?.content || envelope.message,
      at: new Date().toISOString(),
    });

    return envelope;
  }

  function handlePlanDraft(actionId) {
    const plan = buildPlanForAction(actionId);
    setPromptValue(plan.prompt || "");
    setPendingPlan(null);
    setHighlightRefs([]);
    setDebugTab("agent");
  }

  async function handleGeneratePlan(options = {}) {
    const planInputMode = options?.source === "webmcp" ? "natural" : inputMode;
    const promptText = typeof options?.promptText === "string"
      ? options.promptText.trim()
      : promptValue.trim();
    if (promptText) {
      appendConversationMessage({
        role: "user",
        title: planInputMode === "command" ? ui.commandJson : ui.naturalLanguage,
        body: promptText,
      });
      setPromptValue("");
    }
    setPendingPlan(null);
    setHighlightRefs([]);
    setDebugTab("agent");

    let plan;
    if (planInputMode === "command") {
      plan = parseCommandPlan(promptText, currentVersion);
    } else if (agentConfig.mode === "hosted") {
      setBusy(true);
      setError("");
      try {
        plan = await generatePlanWithHostedAgent(promptText);
      } catch (err) {
        setBusy(false);
        const message = err instanceof Error ? err.message : String(err);
        setError(message);
        appendConversationMessage({
          role: "system",
          title: "Agent Error",
          body: message,
        });
        pushExecutionLog({
          id: `agent_generate_error_${Date.now()}`,
          label: "Hosted Agent Generate",
          status: "error",
          latencyMs: 0,
          message,
          content: message,
          at: new Date().toISOString(),
        });
        return { kind: "error", title: "Agent Error", summary: message };
      }
    } else if (agentConfig.mode === "external") {
      if (!agentConfig.endpoint) {
        const message = "Set one external agent endpoint first.";
        setError(message);
        appendConversationMessage({
          role: "system",
          title: "Agent Error",
          body: message,
        });
        return { kind: "error", title: "Agent Error", summary: message };
      }
      setBusy(true);
      setError("");
      try {
        plan = await generatePlanWithExternalAgent(promptText);
      } catch (err) {
        setBusy(false);
        const message = err instanceof Error ? err.message : String(err);
        setError(message);
        appendConversationMessage({
          role: "system",
          title: "Agent Error",
          body: message,
        });
        pushExecutionLog({
          id: `agent_generate_error_${Date.now()}`,
          label: "External Agent Generate",
          status: "error",
          latencyMs: 0,
          message,
          content: message,
          at: new Date().toISOString(),
        });
        return { kind: "error", title: "Agent Error", summary: message };
      }
    } else {
      plan = inferPlanFromPrompt(promptText);
    }

    if (plan.events?.length) {
      await handleAgentEvents(plan.events);
    }
    plan = bindPlanToCurrentContext({ ...plan, prompt: promptText });

    if (plan.kind === "error" || plan.kind === "draft" || plan.kind === "event") {
      setBusy(false);
      setPendingPlan(null);
      setHighlightRefs([]);
      setDebugTab("agent");
      if (plan.kind === "error") {
        setError(plan.summary);
      }
      appendConversationMessage({
        role: plan.kind === "error" ? "system" : "assistant",
        title: plan.title || "Agent Reply",
        body: plan.summary,
      });
      return plan;
    }

    setBusy(true);
    setError("");
    try {
      let planned = plan;
      if (plan.kind === "transaction") {
        const targetTableId = plan.tableId || tableId;
        const json = await previewTransactionV2(targetTableId, {
          id: nextTxId("tx_preview_json"),
          baseVersion: plan.transaction.baseVersion,
          ops: plan.transaction.ops,
          meta: plan.transaction.meta,
        });
        const envelope = readEnvelope(json);
        const preview = envelope.data?.preview || null;
        if (envelope.data?.appliedTx) {
          setHighlightRefs(extractHighlightRefs(envelope.data.appliedTx, table));
        }
        planned = {
          ...plan,
          previewEnvelope: envelope,
          preview,
          tableId: targetTableId,
          transaction: preview?.transaction || plan.transaction,
        };
      } else if (plan.kind === "action") {
        const payload = buildActionTransactionPayload(plan.actionId, {
          currentVersion,
          history,
          cellMap,
          table,
          orderedColumns,
        });

        if (payload) {
          const json = await previewTransactionV2(tableId, {
            id: nextTxId("tx_preview_action"),
            baseVersion: payload.baseVersion,
            ops: payload.ops,
          });
          const envelope = readEnvelope(json);
          const preview = envelope.data?.preview || null;
          if (envelope.data?.appliedTx) {
            setHighlightRefs(extractHighlightRefs(envelope.data.appliedTx, table));
          }
          planned = {
            ...plan,
            previewEnvelope: envelope,
            preview,
            transaction: preview?.transaction || payload,
          };
        } else {
          planned = {
            ...plan,
            previewEnvelope: {
              code: 0,
              message: "preview skipped",
              data: {
                content: "This action executes directly and does not use preview-tx in the current MVP.",
              },
            },
          };
        }
      }

      planned = bindPlanToCurrentContext(planned);
      const confirmationId = getWebMcpConfirmationId(planned);
      if (confirmationId) {
        planned = {
          ...planned,
          summary: alignPlanSummaryConfirmationId(planned.summary, confirmationId),
        };
      }
      setPendingPlan(planned);
      setDebugTab("agent");
      const envelope = planned.previewEnvelope;
      if (envelope?.data?.content) {
        setStatus(envelope.data.content);
      } else {
        setStatus("Plan generated");
      }
      if (!isEnvelopeSuccess(envelope)) {
        setError(envelope?.data?.error
          ? JSON.stringify(envelope.data.error)
          : envelope?.message || "Preview failed");
      } else if (envelope?.data?.error) {
        setError(JSON.stringify(envelope.data.error));
      }
      const previewSucceeded = isEnvelopeSuccess(envelope);
      appendConversationMessage({
        role: previewSucceeded ? "assistant" : "system",
        title: planned.title || ui.plan,
        body: buildPlanConversationBody(planned, planned.preview),
        meta:
          previewSucceeded
            ? lang === "zh"
              ? "已生成待确认计划"
              : "Pending confirmation"
            : envelope?.message || "Preview failed",
      });
      return planned;
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setError(message);
      appendConversationMessage({
        role: "system",
        title: "Preview Error",
        body: message,
      });
      return { kind: "error", title: "Preview Error", summary: message };
    } finally {
      setBusy(false);
    }
  }

  async function handleExecutePlan() {
    let plan =
      pendingPlan ||
      (inputMode === "natural"
        ? inferPlanFromPrompt(promptValue)
        : parseCommandPlan(promptValue, currentVersion));
    plan = pendingPlan ? plan : bindPlanToCurrentContext(plan);

    setPendingPlan(plan);
    setDebugTab("transaction");

    if (!plan || plan.kind === "error" || plan.kind === "draft") {
      const message = plan?.summary || "Generate one valid plan first.";
      setError(message);
      appendConversationMessage({
        role: "system",
        title: plan?.title || "Plan Error",
        body: message,
      });
      pushExecutionLog({
        id: `plan_error_${Date.now()}`,
        label: plan?.title || "Plan Error",
        status: "error",
        latencyMs: 0,
        message,
        content: message,
        at: new Date().toISOString(),
      });
      return makeClientEnvelope(message, { reason: "invalid_plan" });
    }

    if (plan.kind === "change_set_approval") {
      const scope = historyScope, targetTableId = plan.tableId || tableId;
      const envelope = await recordAndRun(plan.title, () => withBusy(async () => {
        setCellSaveState({ tone: "saving", message: copy("正在确认并保存…", "Confirming and saving…") });
        const json = await submitReviewedChange({ pending: approvalRetryRef, key: `${scope}:approval:${plan.changeSetId}`,
          payload: { id: plan.changeSetId }, context: { scope, targetTableId, action: "approval" }, create: (payload) => getChangeSetV2(payload.id),
          get: getChangeSetV2, review: reviewChangeSetV2, commit: commitChangeSetV2, getTable: () => getTableV2(targetTableId) });
        return finishHumanChange(json, targetTableId, scope, "approval");
      }));
      if (scope !== liveHistoryScope.current) return envelope;
      const committed = isCommittedChange(envelope);
      appendConversationMessage({ role: committed ? "assistant" : "system", title: plan.title,
        body: committed ? copy("变更已写入表格。", "Changes applied to the table.") : envelope.data?.content || envelope.message,
        meta: committed ? copy("已确认并保存", "Approved and saved") : copy("尚未保存", "Not saved") });
      if (committed) {
        setPendingPlan(null);
        setUserMobileSection("table");
      }
      return envelope;
    }

    const contextMismatch = getPlanContextMismatch(plan);
    if (contextMismatch) {
      setPendingPlan(null);
      setHighlightRefs([]);
      setError(contextMismatch);
      appendConversationMessage({
        role: "system",
        title: lang === "zh" ? "计划已失效" : "Plan expired",
        body: contextMismatch,
      });
      pushExecutionLog({
        id: `plan_context_error_${Date.now()}`,
        label: lang === "zh" ? "计划上下文失效" : "Plan Context Expired",
        status: "error",
        latencyMs: 0,
        message: contextMismatch,
        content: contextMismatch,
        at: new Date().toISOString(),
      });
      return makeClientEnvelope(contextMismatch, { reason: "plan_context_mismatch" });
    }

    if (plan.kind === "action") {
      if (plan.transaction?.ops) {
        const envelope = await recordAndRun(plan.title, () =>
          runTransaction(plan.transaction.ops, {
            baseVersion: plan.transaction.baseVersion,
            txId: getOrCreatePlanApplyTxId(
              plan,
              () => nextTxId("tx_playground_action"),
            ),
            previewId:
              pendingPreviewRef?.previewId ||
              pendingPreviewEnvelope?.data?.previewId ||
              null,
          }),
        );
        appendConversationMessage({
          role: isCommittedChange(envelope) ? "assistant" : "system",
          title: plan.title,
          body: envelope.data?.content || envelope.message,
          meta: isCommittedChange(envelope) ? (lang === "zh" ? "已执行" : "Executed") : "error",
        });
        if (isCommittedChange(envelope)) {
          setPendingPlan(null);
        } else if (shouldRetainPendingPlanAfterApply(envelope)) {
          setStatus(
            lang === "zh"
              ? "鉴权或权限已变化；预览已保留，请重新鉴权后再确认。"
              : "Authentication or permissions changed. The preview is retained; re-authenticate before confirming.",
          );
        }
        return envelope;
      }
      const envelope = await recordAndRun(plan.title, () => executeNamedAction(plan.actionId));
      appendConversationMessage({
        role: isCommittedChange(envelope) ? "assistant" : "system",
        title: plan.title,
        body: envelope.data?.content || envelope.message,
        meta: isCommittedChange(envelope) ? (lang === "zh" ? "已执行" : "Executed") : "error",
      });
      return envelope;
    }

    if (plan.kind === "transaction") {
      const targetTableId = plan.tableId || tableId;
      const envelope = await recordAndRun(plan.title, () =>
        runTransaction(plan.transaction.ops, {
          baseVersion: plan.transaction.baseVersion,
          sourceTableVersions: plan.transaction.meta?.sourceTableVersions,
          txId: getOrCreatePlanApplyTxId(
            plan,
            () => nextTxId("tx_playground_json"),
          ),
          targetTableId,
          previewId:
            pendingPreviewRef?.previewId ||
            pendingPreviewEnvelope?.data?.previewId ||
            null,
        }),
      );
      appendConversationMessage({
        role: isCommittedChange(envelope) ? "assistant" : "system",
        title: plan.title,
        body: envelope.data?.content || envelope.message,
        meta: isCommittedChange(envelope) ? (lang === "zh" ? "已执行" : "Executed") : "error",
      });
      if (isCommittedChange(envelope)) {
        setPendingPlan(null);
      } else if (shouldRetainPendingPlanAfterApply(envelope)) {
        setStatus(
          lang === "zh"
            ? "鉴权或权限已变化；预览已保留，请重新鉴权后再确认。"
            : "Authentication or permissions changed. The preview is retained; re-authenticate before confirming.",
        );
      }
      return envelope;
    }

    return makeClientEnvelope("The pending plan cannot be committed.", {
      reason: "unsupported_plan_kind",
    });
  }

  async function handleCancelPendingPlan() {
    if (pendingPlan?.kind === "change_set_approval" && pendingPlan.changeSetId) {
      const json = await reviewChangeSetV2(pendingPlan.changeSetId, {
        action: "reject",
        reviewerType: "user",
        reason: "Rejected in native AITable confirmation UI",
        commitAfterApproval: false,
      });
      const envelope = readEnvelope(json);
      if (!isEnvelopeSuccess(envelope)) {
        setError(envelope.message || "Reject ChangeSet failed.");
        return envelope;
      }
      setPendingPlan(null);
      setHighlightRefs([]);
      setStatus(copy("已取消变更，表格未修改。", "Change cancelled. The table was not updated."));
      return envelope;
    }
    const previewId =
      pendingPreviewRef?.previewId ||
      pendingPreviewEnvelope?.data?.previewId ||
      null;
    if (previewId) {
      try {
        const envelope = readEnvelope(await discardPreviewV2(previewId));
        if (!isEnvelopeSuccess(envelope)) {
          setError(envelope.message || "Discard preview failed.");
          return envelope;
        }
        setPendingPlan(null);
        setHighlightRefs([]);
        setStatus(ui.previewDiscarded);
        return envelope;
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        setError(message);
        return makeClientEnvelope(message, { reason: "discard_preview_failed" });
      }
    }
    setPendingPlan(null);
    setHighlightRefs([]);
    setStatus(ui.previewDiscarded);
    return {
      code: 0,
      message: ui.previewDiscarded,
      data: { type: "preview_discarded" },
    };
  }

  function showPendingReview() {
    setUserMobileSection("changes");
    setReviewFocusTarget("preview");
  }

  function focusUserComposer() {
    setChatCollapsed(false);
    setUserMobileSection("chat");
    setReviewFocusTarget("composer");
  }

  function adjustPendingInstruction() {
    if (!promptValue.trim()) {
      setPromptValue(pendingPlan?.prompt || (pendingPlan?.kind === "change_set_approval"
        ? pendingPreviewEnvelope?.data?.changeSet?.userIntent || ""
        : ""));
    }
    focusUserComposer();
  }

  async function cancelFromUserReview() {
    const scope = historyScope;
    const envelope = await withBusy(handleCancelPendingPlan);
    if (scope !== liveHistoryScope.current || !isEnvelopeSuccess(envelope)) return;
    setCellSaveState({
      tone: "cancelled",
      label: copy("已取消", "Cancelled"),
      message: copy("已取消变更，表格未修改。", "Change cancelled. The table was not updated."),
    });
    focusUserComposer();
  }

  function formatUserPreviewChange(change) {
    if (!["cell", "cell_format"].includes(change?.type) || (pendingPlan?.tableId && pendingPlan.tableId !== tableId)) {
      return formatPreviewChange(change, lang);
    }
    const row = table?.rows?.find((item) => item.id === change.rowId);
    const column = orderedColumns.find((item) => item.key === change.columnKey);
    const rowIndex = rowIndexById.get(change.rowId);
    const columnIndex = columnIndexByKey.get(change.columnKey);
    const rowName = orderedColumns
      .map((item) => row?.cells?.[item.key])
      .find((value) => typeof value === "string" && value.trim())?.trim();
    const address = rowIndex != null && columnIndex != null ? `${getColumnLabel(columnIndex)}${rowIndex + 1}` : "";
    return formatPreviewChange(change, lang, {
      rowLabel: rowName || (rowIndex != null ? copy(`第 ${rowIndex + 1} 行`, `Row ${rowIndex + 1}`) : (row ? copy("隐藏行", "Hidden row") : change.rowId)),
      columnLabel: column?.title || change.columnKey,
      address,
    });
  }

  async function handleSelectionSubmit() {
    return recordAndRun(
      selectedCells.length > 1 ? "Selection Batch Update" : "Selection Update Cell",
      applyEditorToSelection,
    );
  }

  async function handleLoadMorePreviewChanges() {
    const previewId = pendingPreviewRef?.previewId || pendingPreviewEnvelope?.data?.previewId;
    const targetTableId = pendingPlan?.tableId || pendingPreview?.tableId || tableId;
    const currentWindow = pendingPreviewWindowLarge || {};
    if (!previewId || !targetTableId) {
      return;
    }
    const nextOffset = Number(currentWindow.offset || 0) + Number(currentWindow.changes?.length || 0);
    try {
      const json = await getPreviewDiffPageV2(previewId, targetTableId, {
        offset: nextOffset,
        limit: 50,
      });
      if (json?.code !== 0) {
        throw new Error(json?.message || "Failed to load preview changes.");
      }
      const page = json.data?.preview || {};
      const previousChanges = Array.isArray(currentWindow.changes) ? currentWindow.changes : [];
      const nextChanges = Array.isArray(page.changes) ? page.changes : [];
      const mergedWindow = {
        ...currentWindow,
        ...page,
        offset: currentWindow.offset || 0,
        changes: [...previousChanges, ...nextChanges],
        hasMore: page.hasMore,
      };
      setPendingPlan((prev) => {
        if (!prev) {
          return prev;
        }
        return {
          ...prev,
          previewEnvelope: {
            ...prev.previewEnvelope,
            data: {
              ...(prev.previewEnvelope?.data || {}),
              previewWindow: mergedWindow,
              previewRef: {
                ...((prev.previewEnvelope?.data || {}).previewRef || {}),
                window: mergedWindow,
              },
            },
          },
        };
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function handleFormulaBarSubmit() {
    if (busy || isReadOnly || !selectedCells.length) {
      return null;
    }
    if (
      pageMode === "user" &&
      selectedCells.length === 1 &&
      editorValue === formatValue(selectedCells[0].value, selectedCells[0].column)
    ) {
      return null;
    }
    setCellSaveState({
      tone: "saving",
      message: copy("正在保存…", "Saving..."),
    });
    const scope = historyScope;
    const envelope = await handleSelectionSubmit();
    if (scope !== liveHistoryScope.current) return envelope;
    if (isCommittedChange(envelope)) {
      const label = selectedCells.length === 1 ? activeCellAddress : selectionSummary;
      setCellSaveState({
        tone: "saved",
        message: copy(`已保存 ${label}`, `Saved ${label}`),
      });
      setStatus(copy(`已保存 ${label}`, `Saved ${label}`));
    }
    return envelope;
  }

  async function handleFormulaBarKeyDown(event) {
    if (event.nativeEvent?.isComposing || event.keyCode === 229) return;
    if (event.key === "Escape") {
      event.preventDefault();
      setEditorValue(
        singleSelectedCell
          ? formatValue(singleSelectedCell.value, singleSelectedCell.column)
          : "",
      );
      setCellSaveState({ tone: "idle", message: copy("已取消修改", "Edit cancelled") });
      return;
    }
    if (event.key !== "Enter" || event.shiftKey) {
      return;
    }

    event.preventDefault();
    if (busy || isReadOnly || !selectedCells.length) {
      return;
    }

    await handleFormulaBarSubmit();
  }

  function preserveDraftOnBlur(event) {
    return ["error", "conflict"].includes(cellSaveState.tone) || Boolean(event?.relatedTarget?.closest?.(".table-navigation, .table-open-tabs, .user-context-switcher, .navigation-toggle, .grid-draft-recovery"));
  }
  function handleUserFormulaBarBlur(event) {
    if (preserveDraftOnBlur(event)) return;
    if (event?.relatedTarget?.closest?.(".selection-structure-buttons")) {
      return;
    }
    if (
      busy ||
      isReadOnly ||
      selectedCells.length !== 1 ||
      editorValue === formatValue(selectedCells[0].value, selectedCells[0].column)
    ) {
      return;
    }
    void handleFormulaBarSubmit();
  }

  async function handleBootstrapFromToolbar() {
    await recordAndRun("Reset Demo Table", bootstrapDemo);
  }

  function openExcelImportPicker() {
    if (busy || !canImportExcel) {
      return;
    }
    excelInputRef.current?.click();
  }

  async function handleExcelExport() {
    if (busy || !canExportExcel || !tableId) {
      return;
    }
    setBusy(true);
    setExcelExporting(true);
    setError("");
    setStatus(copy("正在生成 Excel…", "Generating Excel…"));
    try {
      const result = await exportTableExcelV2(tableId);
      const fallbackName = `${sheetName || tableId}-v${result.sourceVersion || currentVersion}.xlsx`;
      const filename = parseExcelExportFilename(result.contentDisposition, fallbackName);
      triggerExcelBlobDownload(result.blob, filename);
      setStatus(
        copy(
          `Excel 已生成：${filename}`,
          `Excel generated: ${filename}`,
        ),
      );
    } catch (exportError) {
      const message = formatExcelExportError(exportError, lang);
      setError(message);
      setStatus(message);
    } finally {
      setExcelExporting(false);
      setBusy(false);
    }
  }

  async function refreshExcelImportAuditEvents(nextAction = excelAuditAction) {
    setExcelAuditStatus(lang === "zh" ? "正在加载..." : "Loading...");
    try {
      const json = await listExcelImportAuditEventsV2({
        workspaceId,
        action: nextAction || undefined,
        limit: 20,
      });
      const envelope = readEnvelope(json);
      if (envelope.code !== 0) {
        setExcelAuditSummary(null);
        setExcelAuditStatus(envelope.message || (lang === "zh" ? "加载失败" : "Load failed"));
        return;
      }
      const events = Array.isArray(envelope.data?.events) ? envelope.data.events : [];
      setExcelAuditEvents(events);
      setExcelAuditSummary(envelope.data?.summary && typeof envelope.data.summary === "object" ? envelope.data.summary : null);
      setExcelAuditStatus(
        lang === "zh"
          ? `已加载 ${events.length} 条记录`
          : `Loaded ${events.length} event${events.length === 1 ? "" : "s"}`,
      );
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setExcelAuditSummary(null);
      setExcelAuditStatus(message);
    }
  }

  async function openExcelImportAuditDialog() {
    if (busy || isEmbed) {
      return;
    }
    setExcelAuditDialogOpen(true);
    await refreshExcelImportAuditEvents();
  }

  async function changeExcelAuditAction(nextAction) {
    setExcelAuditAction(nextAction);
    await refreshExcelImportAuditEvents(nextAction);
  }

  async function handleExcelImportChange(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || busy || !canImportExcel) {
      return;
    }

    if (file.size > MAX_EXCEL_IMPORT_BYTES) {
      const message = `Excel file is too large: ${formatBytes(file.size)}. Maximum supported size is ${formatBytes(
        MAX_EXCEL_IMPORT_BYTES,
      )}.`;
      setError(message);
      setStatus(message);
      setExcelImportStatus("");
      return;
    }

    const tableName = file.name.replace(/\.xlsx$/i, "");
    setBusy(true);
    setError("");
    setExcelImportStatus(copy("正在读取工作簿...", "Reading workbook..."));
    try {
      const json = await previewExcelImportV2(file, {
        workspaceId,
        tableName,
        sampleLimit: 10,
      });
      const envelope = readEnvelope(json);
      if (envelope.code !== 0) {
        setError(envelope.message || "Excel preview failed");
        setStatus(envelope.message || "Excel preview failed");
        setExcelImportStatus("");
        return;
      }
      const preview = envelope.data?.importPreview || envelope.data?.preview;
      const sheetSummaries = Array.isArray(preview?.sheetSummaries) ? preview.sheetSummaries : [];
      const initialSheetOptions = sheetSummaries.reduce((options, summary) => {
        if (!summary?.sheetName) {
          return options;
        }
        options[summary.sheetName] = {
          headerRow: summary.headerRow || 1,
          startRow: summary.importRange?.startRow || summary.dataRange?.startRow || 1,
          endRow: summary.importRange?.endRow || summary.dataRange?.endRow || 1,
          startCol: summary.importRange?.startCol || summary.dataRange?.startCol || 1,
          endCol: summary.importRange?.endCol || summary.dataRange?.endCol || 1,
          skipRows: summary.skipRows || 0,
          mergeCellStrategy: "preserveEmpty",
          tableName: summary.suggestedTableName || "",
        };
        return options;
      }, {});
      const initialDraft = {
        file,
        tableName: preview?.suggestedTableName || preview?.tableName || tableName,
        sheetName: preview?.sheetName || "",
        selectedSheetNames: preview?.sheetName ? [preview.sheetName] : [],
        headerRow: preview?.headerRow || 1,
        startRow: preview?.importRange?.startRow || preview?.dataRange?.startRow || 1,
        endRow: preview?.importRange?.endRow || preview?.dataRange?.endRow || 1,
        startCol: preview?.importRange?.startCol || preview?.dataRange?.startCol || 1,
        endCol: preview?.importRange?.endCol || preview?.dataRange?.endCol || 1,
        skipRows: preview?.skipRows || 0,
        columnTypes: (preview?.columnDefs || []).map((column) => column.type || "text"),
        mergeCellStrategy: preview?.view?.excel?.mergeCellStrategy || "preserveEmpty",
        sheetTableName: preview?.suggestedTableName || "",
        sheetOptions: initialSheetOptions,
        sheetSelectionConfirmed: (preview?.sheets || []).length <= 1,
        warningsAcknowledged: false,
        importPlan: null,
        importPlanDecisionKey: "",
        preview,
      };
      setExcelImportDraft(saveCurrentExcelImportSheetOption(initialDraft));
      setExcelImportDialogOpen(true);
      setExcelImportStatus(copy("预览已就绪", "Preview ready"));
      setStatus(copy("Excel 预览已就绪", "Excel preview ready"));
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setError(message);
      setExcelImportStatus("");
    } finally {
      setBusy(false);
    }
  }

  async function refreshExcelImportPreview(nextDraft = excelImportDraft) {
    if (!nextDraft?.file) {
      return;
    }
    setBusy(true);
    setError("");
    setExcelImportStatus(copy("正在刷新预览...", "Refreshing preview..."));
    try {
      const json = await previewExcelImportV2(nextDraft.file, {
        workspaceId,
        tableName: nextDraft.tableName,
        sheetName: nextDraft.sheetName,
        headerRow: nextDraft.headerRow,
        startRow: nextDraft.startRow,
        endRow: nextDraft.endRow,
        startCol: nextDraft.startCol,
        endCol: nextDraft.endCol,
        skipRows: nextDraft.skipRows,
        mergeCellStrategy: nextDraft.mergeCellStrategy,
        sampleLimit: 10,
      });
      const envelope = readEnvelope(json);
      if (envelope.code !== 0) {
        setError(envelope.message || "Excel preview failed");
        setExcelImportStatus("");
        return;
      }
      const preview = envelope.data?.importPreview || envelope.data?.preview;
      setExcelImportDraft((current) => {
        const baseDraft = current || nextDraft;
        const columnTypes =
          baseDraft?.columnTypes?.length === (preview?.columnDefs || []).length
            ? baseDraft.columnTypes
            : (preview?.columnDefs || []).map((column) => column.type || "text");
        const updatedDraft = {
          ...baseDraft,
          tableName: preview?.tableName || nextDraft.tableName,
          sheetName: preview?.sheetName || nextDraft.sheetName,
          selectedSheetNames: baseDraft?.selectedSheetNames?.length
            ? baseDraft.selectedSheetNames
            : preview?.sheetName
              ? [preview.sheetName]
              : [],
          headerRow: preview?.headerRow || nextDraft.headerRow,
          startRow: preview?.importRange?.startRow || preview?.dataRange?.startRow || nextDraft.startRow,
          endRow: preview?.importRange?.endRow || preview?.dataRange?.endRow || nextDraft.endRow,
          startCol: preview?.importRange?.startCol || preview?.dataRange?.startCol || nextDraft.startCol,
          endCol: preview?.importRange?.endCol || preview?.dataRange?.endCol || nextDraft.endCol,
          skipRows: preview?.skipRows || nextDraft.skipRows || 0,
          columnTypes,
          mergeCellStrategy: preview?.view?.excel?.mergeCellStrategy || nextDraft.mergeCellStrategy || "preserveEmpty",
          sheetTableName: baseDraft.sheetTableName || "",
          importPlan: null,
          importPlanDecisionKey: "",
          warningsAcknowledged: false,
          preview,
        };
        return saveCurrentExcelImportSheetOption(updatedDraft);
      });
      setExcelImportStatus(copy("预览已就绪", "Preview ready"));
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setError(message);
      setExcelImportStatus("");
    } finally {
      setBusy(false);
    }
  }

  async function prepareExcelImportPlan() {
    if (!excelImportDraft?.file) {
      return;
    }
    const draft = saveCurrentExcelImportSheetOption(excelImportDraft);
    const selectedSheetNames = (draft.selectedSheetNames || []).filter(Boolean);
    if (!selectedSheetNames.length || !draft.sheetSelectionConfirmed) {
      const message = copy(
        "请明确选择要导入的 Sheet，并勾选确认后再检查方案。",
        "Select the sheets to import and confirm the selection before checking the plan.",
      );
      setError(message);
      setExcelImportStatus(message);
      return;
    }
    const sheetOptions = selectedSheetNames.reduce((options, sheetName) => {
      if (draft.sheetOptions?.[sheetName]) {
        options[sheetName] = draft.sheetOptions[sheetName];
      }
      return options;
    }, {});
    setBusy(true);
    setError("");
    setExcelImportStatus(copy("正在检查导入方案...", "Checking import plan..."));
    try {
      const json = await preflightExcelImportV2(draft.file, {
        workbookMode: draft.workbookMode,
        workspaceId,
        tableName: draft.tableName,
        sheetNames: selectedSheetNames,
        sheetOptions,
        sheetSelectionConfirmed: draft.sheetSelectionConfirmed,
      });
      const envelope = readEnvelope(json);
      setLastEnvelope(envelope);
      if (envelope.code !== 0) {
        const message = formatExcelImportErrorStatus(envelope);
        setError(message);
        setExcelImportStatus(message);
        return;
      }
      const importPlan = envelope.data?.importPlan;
      setExcelImportDraft({
        ...draft,
        importPlan,
        importPlanDecisionKey: getExcelImportDecisionKey(draft),
        warningsAcknowledged: false,
      });
      setExcelImportStatus(
        importPlan?.status === "pending_approval"
          ? copy("方案已提交，等待工作区所有者审批。", "Plan is waiting for workspace owner approval.")
          : copy("方案检查完成，请核对警告后发布。", "Plan checked. Review warnings before publishing."),
      );
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setError(message);
      setExcelImportStatus(message);
    } finally {
      setBusy(false);
    }
  }

  async function confirmExcelImport() {
    if (!excelImportDraft?.file) {
      return;
    }
    const draft = saveCurrentExcelImportSheetOption(excelImportDraft);
    await recordAndRun(`Import Excel ${draft.file.name}`, async () => {
      const importPlan = draft.importPlan;
      if (!importPlan || draft.importPlanDecisionKey !== getExcelImportDecisionKey(draft)) {
        const message = copy(
          "导入设置已变化，请重新检查方案。",
          "Import settings changed. Check the plan again.",
        );
        setError(message);
        setStatus(message);
        return makeClientEnvelope(message, { reason: "stale_import_plan" });
      }
      const json = await publishExcelImportPlanV2(importPlan.importId, {
        planVersion: importPlan.planVersion,
        warningsAcknowledged: Boolean(draft.warningsAcknowledged),
        sheetSelectionConfirmed: Boolean(draft.sheetSelectionConfirmed),
      });
      const envelope = readEnvelope(json);
      setLastEnvelope(envelope);
      if (envelope.code !== 0) {
        const importErrorStatus = formatExcelImportErrorStatus(envelope);
        setError(importErrorStatus);
        setStatus(importErrorStatus);
        return envelope;
      }

      const data = envelope.data || {};
      if (data.workbookId) books.remember(data.workbookId, draft.file);
      const importedTables = Array.isArray(data.importedTables) ? data.importedTables : [];
      const activeImportedTable = importedTables[0] || null;
      const nextTableId = data.tableId || activeImportedTable?.tableId;
      const nextWorkspaceId = data.workspaceId || activeImportedTable?.workspaceId || workspaceId;
      const nextTable = data.table || activeImportedTable?.table;
      if (data.workspaceId) {
        setWorkspaceId(data.workspaceId);
        setWorkspaceDraft(data.workspaceId);
      }
      if (nextWorkspaceId) {
        setWorkspaceId(nextWorkspaceId);
        setWorkspaceDraft(nextWorkspaceId);
      }
      if (nextTable) {
        setTable(nextTable);
      }
      if (nextTableId) {
        const switchJson = await switchTableV2(nextTableId, {
          workspaceId: nextWorkspaceId,
          conversationId,
        });
        const switchEnvelope = readEnvelope(switchJson);
        if (switchEnvelope.code === 0) {
          if (switchEnvelope.data?.workspaceId) {
            setWorkspaceId(switchEnvelope.data.workspaceId);
            setWorkspaceDraft(switchEnvelope.data.workspaceId);
          }
          if (switchEnvelope.data?.conversationId) {
            setConversationId(switchEnvelope.data.conversationId);
          }
        }
        setTableId(nextTableId);
      }
      setPendingPlan(null);
      setHighlightRefs([]);
      clearSelection();
      setEditorValue("");
      setReplayInfo("");
      setWorkspaceTables((items) => {
        const importedItems = importedTables.length
          ? importedTables.map((item) => ({
              tableId: item.tableId,
              workspaceId: item.workspaceId || nextWorkspaceId,
              name: item.tableName || item.table?.meta?.name || item.tableId,
              rowCount: item.rows ?? item.table?.rows?.length ?? 0,
              columnCount: item.columns ?? item.table?.columns?.length ?? 0,
              version: item.currentVersion ?? item.table?.version ?? 1,
            }))
          : [
              {
                tableId: nextTableId,
                workspaceId: nextWorkspaceId,
                name: nextTable?.meta?.name || nextTableId,
                rowCount: data.importInfo?.rows ?? nextTable?.rows?.length ?? 0,
                columnCount: data.importInfo?.columns ?? nextTable?.columns?.length ?? 0,
                version: data.currentVersion ?? nextTable?.version ?? 1,
              },
            ];
        const importedIds = new Set(importedItems.map((item) => item.tableId));
        const filtered = items.filter((item) => !importedIds.has(item.tableId));
        return [
          ...importedItems,
          ...filtered,
        ].filter((item) => item.tableId);
      });
      setWorkspaceTablesStatus("");
      setStatus(formatExcelImportResultStatus(data, importedTables));
      setError("");

      if (!isEmbed && nextTableId) {
        const url = new URL(window.location.href);
        url.searchParams.set("tableId", nextTableId);
        if (nextWorkspaceId) {
          url.searchParams.set("workspaceId", nextWorkspaceId);
        }
        window.history.replaceState({}, "", url.toString());
      }

      await Promise.all([refreshHistory(nextTableId), refreshPreviewViews(nextTableId)]);
      setExcelImportDialogOpen(false);
      setExcelImportDraft(null);
      setExcelImportStatus("");
      return json;
    });
  }

  async function copyTextToClipboard(text) {
    try {
      await window.navigator.clipboard.writeText(text);
      setStatus("Copied to clipboard");
    } catch {
      setError("Clipboard write failed");
    }
  }

  async function runDebugApiAction(label, task) {
    if (busy) {
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await task();
      setDebugApiResult({
        label,
        at: new Date().toISOString(),
        result,
      });
      setStatus(`${label} loaded`);
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setError(message);
      setDebugApiResult({
        label,
        at: new Date().toISOString(),
        error: message,
      });
    } finally {
      setBusy(false);
    }
  }

  async function handleLoadDebugWorkspaceState() {
    await runDebugApiAction("Debug Workspace State", () =>
      getDebugWorkspaceStateV2(workspaceId || "default", { conversationId }),
    );
  }

  async function handleLoadDebugConversationTrace() {
    if (!conversationId) {
      setError("conversationId is required for debug trace");
      return;
    }
    await runDebugApiAction("Debug Conversation Trace", () =>
      getDebugConversationTraceV2(conversationId),
    );
  }

  async function handleLoadDebugPreviewDiff() {
    const previewId = pendingPreviewRef?.previewId || pendingPreviewEnvelope?.data?.previewId;
    if (!previewId) {
      setError("No previewId is available for debug diff");
      return;
    }
    await runDebugApiAction("Debug Preview Diff", () =>
      getDebugPreviewDiffV2(previewId, {
        tableId: pendingPlan?.tableId || tableId,
        offset: 0,
        limit: 50,
      }),
    );
  }

  async function handleRunDebugCreateTableCase() {
    await runDebugApiAction("Debug Testcase Run", () =>
      runDebugTestcaseV2({
        reset: true,
        case: {
          id: "frontend_debug_create_table",
          name: "Frontend debug creates a table",
          actorUserId: embedConfig.debugUserId || "playground_owner",
          workspaceId: workspaceId || "ws_frontend_debug",
          conversationId: conversationId || "conv_frontend_debug",
          userInput: "Create a debug table.",
          deterministicTableIds: ["tbl_frontend_debug_created"],
          llm: {
            toolCalls: [
              {
                name: "create_table",
                args: {
                  name: "Frontend Debug Table",
                  description: "Created by frontend debug testcase.",
                  columns: [
                    { key: "name", title: "Name", type: "text" },
                    { key: "value", title: "Value", type: "number" },
                  ],
                  rows: [],
                },
              },
            ],
            finalReply: "Created Frontend Debug Table.",
          },
          expected: {
            firstTool: "create_table",
            eventType: "table_created",
            tableName: "Frontend Debug Table",
            workspaceId: workspaceId || "ws_frontend_debug",
            conversationId: conversationId || "conv_frontend_debug",
            activeConversationTable: true,
            rowCount: 0,
            columnCount: 2,
          },
        },
      }),
    );
  }

  async function handleRefreshFromToolbar() {
    await recordAndRun("Refresh Table", refreshTable);
  }

  async function handleUndoFromToolbar() { return recordAndRun("Undo", runUndo); }

  async function handleRedoFromToolbar() { return recordAndRun("Redo", runRedo); }

  async function handleReplayFromToolbar() {
    await recordAndRun("Replay", runReplay);
  }

  async function handleAccountLogout() {
    try {
      if (accountUser) {
        await logoutAccount();
      }
    } catch {
      // Local sign-out must remain available if the server is temporarily unreachable.
    } finally {
      markLocalSessionSignedOut();
      setIsSignedOut(true);
      setApiClientAuth({ token: "", debugUserId: "" });
      setAuthSession(null);
      if (!redirectToLogin()) {
        window.location.assign(homeUrl);
      }
    }
  }

  async function handleProfileSave(displayName) {
    const envelope = readEnvelope(await updateAccountProfile({ displayName }));
    if (!isEnvelopeSuccess(envelope) || !envelope.data?.user) {
      throw new Error(envelope.message || "Unable to save profile.");
    }
    setAuthSession((current) => ({ ...current, user: envelope.data.user }));
  }

  function openAgentDialog() {
    setAgentConfigDraft(agentConfig);
    setAgentDialogOpen(true);
  }

  function switchPageMode(nextMode) {
    setPageMode(nextMode);
    if (!isEmbed) {
      const url = new URL(window.location.href);
      url.searchParams.set("page", nextMode);
      window.history.replaceState({}, "", url.toString());
    }
  }

  function saveAgentConfig() {
    setAgentConfig(agentConfigDraft);
    setAgentDialogOpen(false);
    setAgentConnectionMessage("Agent configuration saved.");
    setAgentConnectionStatus(
      agentConfigDraft.mode === "external" ? "idle" : "ready",
    );
  }

  const books = useWorkbooks({
    workspaceId, tableId, currentVersion, refreshKey: navigationRefresh,
    enabled: pageMode === "user" && !isEmbed && !isGuest && !isSignedOut,
    identity: historyActorId,
  });
  if (isSignedOut) {
    return <SignedOutScreen homeUrl={homeUrl} lang={lang} />;
  }

  async function testAgentConnection() {
    if (agentConfigDraft.mode === "builtin") {
      setAgentConnectionStatus("ready");
      setAgentConnectionMessage("Built-in parser is active. No external connection required.");
      return;
    }

    if (plan.previewEnvelope?.code !== 0 || plan.previewEnvelope?.data?.error) {
      const message =
        plan.previewEnvelope?.message ||
        plan.previewEnvelope?.data?.error?.message ||
        "This plan contains one preview error and cannot be applied.";
      setError(message);
      appendConversationMessage({
        role: "system",
        title: "Plan Error",
        body: message,
      });
      return;
    }

    if (agentConfigDraft.mode === "hosted") {
      setAgentConnectionStatus("testing");
      setAgentConnectionMessage("");
      try {
        const json = await getHostedAgentRuntimeV2();
        const envelope = readEnvelope(json);
        if (envelope.code !== 0) {
          throw new Error(envelope.message || "Qwen agent runtime check failed.");
        }
        setAgentConnectionStatus("ready");
        setAgentConnectionMessage(
          `Qwen runtime ready: ${envelope.data?.config?.model || "unknown model"}`,
        );
      } catch (error) {
        setAgentConnectionStatus("error");
        setAgentConnectionMessage(error instanceof Error ? error.message : String(error));
      }
      return;
    }

    if (!agentConfigDraft.endpoint) {
      setAgentConnectionStatus("error");
      setAgentConnectionMessage("Set one endpoint URL first.");
      return;
    }

    setAgentConnectionStatus("testing");
    setAgentConnectionMessage("");
    try {
      const response = await fetch(agentConfigDraft.endpoint, {
        method: "POST",
        headers: buildExternalAgentHeaders(agentConfigDraft),
        body: JSON.stringify(
          buildExternalAgentRequestBody({
            agentConfig: agentConfigDraft,
            prompt: "ping",
            tableId,
            currentVersion,
            previewSummary,
            previewWindow,
          }),
        ),
      });
      const text = await response.text();
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${text.slice(0, 200)}`);
      }
      setAgentConnectionStatus("ready");
      setAgentConnectionMessage("External agent endpoint responded successfully.");
    } catch (error) {
      setAgentConnectionStatus("error");
      setAgentConnectionMessage(error instanceof Error ? error.message : String(error));
    }
  }

  async function generatePlanWithExternalAgent(prompt) {
    const agentContext = buildAgentContextSnapshot();
    const response = await fetch(agentConfig.endpoint, {
      method: "POST",
      headers: buildExternalAgentHeaders(agentConfig),
      body: JSON.stringify(
        buildExternalAgentRequestBody({
          agentConfig,
          prompt,
          tableId,
          currentVersion,
          previewSummary,
          previewWindow,
          agentContext,
        }),
      ),
    });

    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload?.message || `External agent returned HTTP ${response.status}`);
    }

    const candidate = extractPlanCandidateFromExternalResponse(payload);
    const normalized = normalizeExternalPlan(candidate, currentVersion);
    if (!normalized) {
      throw new Error("External agent response did not contain one supported plan.");
    }

    return normalized;
  }

  async function generatePlanWithHostedAgent(prompt) {
    setAgentProgress({ startedAt: Date.now(), phase: "started", text: "" });
    const agentContext = buildAgentContextSnapshot();
    const retryKey = buildAgentRetryKey({
      workspaceId,
      conversationId,
      tableId,
      prompt,
    });
    const requestId = getOrCreateAgentRetryRequestId({
      retryKey,
      memory: agentRetryRequestIdsRef.current,
      storage: window.sessionStorage,
      createId: () => nextTxId("agent_chat"),
    });

    const json = await runHostedAgentChatV2({
      tableId,
      workspaceId,
      conversationId,
      requestId,
      input: prompt,
      chatHistory: buildHostedAgentChatHistory(conversation, agentContext),
    }, {
      onEvent: (event) => setAgentProgress((previous) => {
        if (!previous) return previous;
        if (event.type === "delta") {
          return { ...previous, phase: "writing", text: previous.text + event.text };
        }
        if (event.type === "status") {
          return { ...previous, phase: event.phase, tool: event.tool };
        }
        return previous;
      }),
    });
    setAgentProgress((previous) => previous ? { ...previous, phase: "finishing" } : null);
    const envelope = readEnvelope(json);
    if (envelope.code !== 0) {
      throw new Error(envelope.message || "Qwen agent returned one error.");
    }
    clearAgentRetryRequestId({
      retryKey,
      memory: agentRetryRequestIdsRef.current,
      storage: window.sessionStorage,
    });

    const data = envelope.data || {};
    const events = Array.isArray(data.events) ? data.events : [];
    const transaction = data.transaction || null;
    if (transaction?.ops?.length) {
      const targetTableId = data.transactionTableId || data.tableId || tableId;
      return {
        kind: "transaction",
        source: "hosted-agent",
        title: "Qwen Agent Plan",
        summary: data.reply || `Execute ${transaction.ops.length} operation(s) from Qwen agent.`,
        tableId: targetTableId,
        events,
        rawResponse: data,
        transaction: {
          baseVersion: transaction.baseVersion ?? transaction.base_version ?? currentVersion,
          readSet: transaction.readSet || transaction.read_set || [],
          ops: transaction.ops,
          meta: transaction.meta?.sourceTableVersions ? { sourceTableVersions: transaction.meta.sourceTableVersions } : undefined,
        },
        previewEnvelope: {
          code: 0,
          message: "ok",
          data: {
            content: data.reply || "Qwen agent generated one table plan.",
          },
        },
        preview: data.preview || null,
      };
    }

    return {
      kind: events.length ? "event" : "draft",
      source: "hosted-agent",
      title: "Qwen Agent Reply",
      summary: data.reply || "Qwen agent returned one reply without executable plan.",
      events,
      rawResponse: data,
    };
  }

  useEffect(() => {
    if (productInitializationStartedRef.current) {
      return;
    }
    productInitializationStartedRef.current = true;
    if (isEmbed && tableId !== DEMO_TABLE_ID) {
      refreshTable();
      refreshHistory();
      refreshPreviewViews();
      return;
    }
    if (isEmbed && !embedConfig.autoBootstrap) {
      refreshTable();
      refreshHistory();
      refreshPreviewViews();
      return;
    }
    if (isEmbed) {
      bootstrapDemo();
      return;
    }
    initializeProduct();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const agentOutputJson = pendingPlan || {
    hint: "Generate one plan from natural language or JSON.",
  };
  const transactionJson =
    pendingPlan?.preview?.transaction ||
    lastEnvelope?.data?.appliedTx?.original_tx ||
    pendingPlan?.transaction || {
      hint: "The last applied transaction or the generated custom transaction will appear here.",
    };
  const logsJson = {
    agentConfig,
    latestPreviewEnvelope: pendingPreviewEnvelope,
    latestEnvelope: lastEnvelope,
    executionLog,
  };
  const testModeState = {
    mode: "agent-table-engine-console",
    testMode: isTestMode,
    workspace: {
      workspaceId: workspaceId || null,
      connectedWorkspaceIds: workspaceId ? [workspaceId] : [],
      activeWorkspaceId: workspaceId || null,
    },
    conversation: {
      conversationId: conversationId || null,
      messageCount: conversation.length,
      contextEpoch,
    },
    activeTable: {
      tableId,
      tableName: previewSummary?.name || table?.meta?.name || tableId,
      version: currentVersion,
      rowCount: tableRowCount,
      columnCount: tableColumnCount,
    },
    selection: {
      selectedRange: selectionSummary,
      selectedCellCount: selectedCells.length,
      anchor: selectionAnchor,
      focus: selectionFocus,
    },
    pendingAction: pendingPlan
      ? {
          kind: pendingPlan.kind,
          source: pendingPlan.source,
          tableId: pendingPlan.tableId || tableId,
          workspaceId: pendingPlan.workspaceId || workspaceId,
          contextEpoch: pendingPlan.contextEpoch ?? null,
          summary: pendingPlan.summary,
          previewId: pendingPreviewRef?.previewId || pendingPreviewEnvelope?.data?.previewId || null,
          canApply: pendingPreviewCanApply,
          changeSummary: pendingPreview?.changeSummary || null,
        }
      : null,
    toolTrace: pendingPlan?.rawResponse?.intermediateSteps || pendingPlan?.intermediateSteps || [],
    diff: {
      previewId: pendingPreviewRef?.previewId || pendingPreviewEnvelope?.data?.previewId || null,
      summary: pendingPreviewSummaryLarge || pendingPreview?.changeSummary || null,
      sample: visiblePendingPreviewChanges.slice(0, 20),
    },
    latestTransaction: transactionJson,
    executionLog,
    debugApiResult,
  };
  const bookProps = { books, tableId, lang, busy: busy || tableSwitchPending, onSelect: selectNavigationTable };
  const savedExcelImportDraft = excelImportDraft
    ? saveCurrentExcelImportSheetOption(excelImportDraft)
    : null;
  const excelImportPlan = savedExcelImportDraft?.importPlan || null;
  const excelImportPlanIsCurrent = Boolean(
    excelImportPlan &&
      savedExcelImportDraft.importPlanDecisionKey === getExcelImportDecisionKey(savedExcelImportDraft),
  );
  const excelImportWarningSummary = excelImportPlan?.warningSummary || {};
  const excelImportBlockingCount = Number(excelImportWarningSummary.blocking || 0);
  const excelImportNeedsAcknowledgement = Boolean(excelImportPlan?.requiresAcknowledgement);
  const excelImportPublishEnabled = Boolean(
    excelImportPlanIsCurrent &&
      excelImportPlan?.canCurrentActorPublish &&
      ["ready_for_review", "approved"].includes(excelImportPlan?.status) &&
      excelImportBlockingCount === 0 &&
      savedExcelImportDraft?.sheetSelectionConfirmed &&
      (!excelImportNeedsAcknowledgement || savedExcelImportDraft?.warningsAcknowledged),
  );
  const chatMessages = useMemo(
    () => [
      {
        id: "welcome",
        role: "assistant",
        title: ui.playgroundTitle,
        body:
          lang === "zh"
            ? "你可以让我直接新建表格，也可以先看建表方案。修改现有表格前，我会先给你看变更预览。"
            : "Ask me to create a table now or show you a draft first. I’ll preview changes to existing tables before applying them.",
      },
      ...conversation,
    ],
    [conversation, lang, ui.playgroundTitle],
  );

  if (!isEmbed && pageMode === "user") {
    const userErrorTitle = lang === "zh" ? "操作没有完成" : "Action did not complete";
    const userWorkspaceRoleLabel = (role) => ({
      owner: copy("所有者", "Owner"),
      editor: copy("可编辑", "Editor"),
      viewer: copy("只读", "Viewer"),
    })[role] || role || "";
    const userWorkspaceName = (item) =>
      item?.name && item.name !== item.workspaceId
        ? item.name
        : item?.workspaceId?.startsWith("ws_default_")
          ? copy("我的工作区", "My workspace")
          : item?.name || item?.workspaceId || copy("工作区", "Workspace");
    const userExcelTargetWorkspace =
      selectableWorkspaces.find((item) => item.workspaceId === workspaceId)?.name ||
      workspaceId ||
      copy("默认工作区", "Default workspace");
    const userExcelSelectedSheetNames = (
      excelImportDraft?.selectedSheetNames?.length
        ? excelImportDraft.selectedSheetNames
        : [excelImportDraft?.sheetName]
    ).filter(Boolean);
    const userDiagnostics = {
      requestId: lastEnvelope?.data?.requestId || pendingPreviewEnvelope?.data?.requestId || null,
      runId: pendingPlan?.runId || pendingPlan?.rawResponse?.runId || null,
      workspaceId: workspaceId || null,
      conversationId: conversationId || null,
      tableId,
      tableVersion: currentVersion,
      error: error || pendingPreviewEnvelope?.message || null,
      previewId: pendingPreviewRef?.previewId || pendingPreviewEnvelope?.data?.previewId || null,
      pendingAction: pendingPlan
        ? {
            kind: pendingPlan.kind,
            title: pendingPlan.title,
            summary: pendingPlan.summary,
            canApply: pendingPreviewCanApply,
            changeSummary: pendingPreview?.changeSummary || null,
          }
        : null,
    };
    const copyDiagnostics = () => copyTextToClipboard(JSON.stringify(userDiagnostics, null, 2));

    return (
      <div className="shell playground-shell user-shell" data-navigation={navigationVersion} data-testid="agent-user-page">
        <header className="user-topbar">
          <div className="user-title-block">
            <h1>{copy("AI 表格助手", "AI Table Assistant")}</h1>
          </div>
          <div className="user-topbar-actions">
            {navigationVersion === "new" && <button ref={navigationToggleRef} type="button" className="navigation-toggle" aria-expanded={!navigationCollapsed} onClick={toggleNavigationPanel}><WorkbenchIcon name="menu" />{copy("表格", "Tables")}</button>}
            <label className="user-context-switcher" title={copy("切换工作区", "Switch workspace")}>
              <span>{copy("工作区", "Workspace")}</span>
              <select
                aria-label={copy("切换工作区", "Switch workspace")}
                data-testid="user-workspace-switcher"
                value={workspaceId || ""}
                disabled={busy || tableSwitchPending}
                onChange={(event) => {
                  const nextWorkspaceId = event.target.value;
                  setWorkspaceDraft(nextWorkspaceId);
                  applyWorkspaceSelection(nextWorkspaceId);
                }}
              >
                {selectableWorkspaces.map((item) => (
                  <option key={item.workspaceId} value={item.workspaceId}>
                    {userWorkspaceName(item)}{item.role ? ` · ${userWorkspaceRoleLabel(item.role)}` : ""}
                  </option>
                ))}
              </select>
            </label>
            {workspaceNextOffset !== null && <button type="button" className="ghost-button" disabled={workspaceMoreLoading} onClick={loadMoreWorkspaces}>{copy("更多工作区", "More workspaces")}</button>}
            {workspaceMoreError && <span role="alert">{workspaceMoreError}</span>}
            {navigationVersion === "legacy" && <label className="user-context-switcher table-context-switcher" title={copy("切换表格", "Switch table")}>
              <span>{copy("表格", "Table")}</span>
              <select
                aria-label={copy("切换表格", "Switch table")}
                data-testid="user-table-switcher"
                value={tableId || ""}
                disabled={busy || tableSwitchPending || !selectableTables.length}
                onChange={(event) => {
                  const nextTableId = event.target.value;
                  const nextTable = selectableTables.find((item) => item.tableId === nextTableId);
                  void switchActiveTable(nextTableId, nextTable?.name, nextTable);
                }}
              >
                {selectableTables.map((item) => (
                  <option key={item.tableId} value={item.tableId}>
                    {item.name || item.tableId}
                  </option>
                ))}
              </select>
            </label>}
            <a className="mode-link ghost-link home-link" href={homeUrl}>
              {copy("返回首页", "Home")}
            </a>
            <button
              className="ghost-button user-share-action"
              disabled={busy || !workspaceId || isGuest}
              title={isGuest ? copy("访客不能邀请协作成员", "Guests cannot invite collaborators") : copy("邀请成员共同查看或编辑", "Invite members to view or edit")}
              onClick={openCollaborationPanel}
            >
              {copy("分享协作", "Share")}
            </button>
            <details className="user-more-actions" onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.preventDefault();
                event.currentTarget.open = false;
                setResourceMenuOpen(false);
                event.currentTarget.querySelector("summary")?.focus();
              }
            }}>
              <summary>{copy("文件", "File")}</summary>
              <div className="user-more-menu">
                {editLeaseState?.required ? <p className="user-menu-heading">{copy("编辑与协作", "Editing & collaboration")}</p> : null}
            {editLeaseState?.required ? (
              <span className={`edit-lease-pill ${editLeaseState.heldByMe ? "mine" : "readonly"}`}>
                {editLeaseState.actorRole === "viewer"
                  ? copy("只读成员", "Read-only member")
                  : editLeaseState.heldByMe
                    ? copy("你正在编辑", "You are editing")
                    : editLeaseState.lease?.status === "active"
                      ? `${editLeaseState.lease.holderUserId} ${copy("正在编辑", "is editing")}`
                      : copy("等待获取编辑权", "Waiting for edit access")}
              </span>
            ) : null}
            {editLeaseState?.required && editLeaseState?.canEdit && !editLeaseState?.heldByMe ? (
              <button
                className="ghost-button"
                disabled={busy || (editLeaseState.lease?.status === "active" && editLeaseState.actorRole !== "owner")}
                onClick={() => handleAcquireEditLease(
                  editLeaseState.lease?.status === "active" && editLeaseState.actorRole === "owner",
                )}
              >
                {editLeaseState.lease?.status === "active" && editLeaseState.actorRole === "owner"
                  ? copy("接管编辑", "Take over editing")
                  : copy("获取编辑权", "Get edit access")}
              </button>
            ) : null}
            {editLeaseState?.required && editLeaseState?.heldByMe ? (
              <button className="ghost-button" disabled={busy} onClick={handleReleaseEditLease}>
                {copy("释放编辑权", "Release edit access")}
              </button>
            ) : null}
            <p className="user-menu-heading">{copy("文件", "File")}</p>
            <button
              className="ghost-button"
              type="button"
              data-testid="collection-form-button"
              disabled={busy || !tableId || !canManageCollectionForms}
              title={
                isGuest
                  ? copy("访客不能发布填报", "Guests cannot publish forms")
                  : currentWorkspaceRole === "viewer"
                    ? copy("只读成员不能管理表单", "Viewers cannot manage forms")
                    : !currentWorkspaceRole
                      ? copy("正在确认表单权限", "Checking form permission")
                      : copy("创建可分享到微信的填写链接", "Create a form link for WeChat")
              }
              onClick={() => setCollectionFormsOpen(true)}
            >
              {copy("发布填报", "Publish form")}
            </button>
            {!isGuest && canImportExcel && <LargeImport key={historyActorId + ":" + workspaceId} workspaceId={workspaceId}
              lang={lang} disabled={busy || tableSwitchPending} onOpen={(item) => {
                setWorkspaceTables((items) => [item, ...items.filter((entry) => entry.tableId !== item.tableId)]);
                setNavigationRefresh((n) => n + 1);
                setReader(item);
              }} />}
            <button className="ghost-button" disabled={busy || !canImportExcel} onClick={openExcelImportPicker}>
              {copy("导入 Excel", "Import Excel")}
            </button>
            <button
              className="ghost-button"
              type="button"
              data-testid="excel-export-button"
              disabled={busy || !canExportExcel || !tableId}
              title={
                isGuest
                  ? copy("访客体验暂不开放 Excel 导出", "Excel export is unavailable in guest mode")
                  : currentWorkspaceRole === "viewer"
                    ? copy("只有所有者和可编辑成员可以导出", "Only owners and editors can export")
                    : !currentWorkspaceRole
                      ? copy("正在确认导出权限", "Checking export permission")
                      : copy("仅导出当前表，公式保存为计算结果", "Current sheet only, formulas exported as values")
              }
              onClick={handleExcelExport}
            >
              {excelExporting ? copy("正在导出…", "Exporting…") : books.active ? copy("导出数据副本", "Export values") : copy("导出 Excel", "Export Excel")}
            </button>
            {isGuest ? (
              <>
                <span className="guest-session-pill">
                  {copy("访客体验", "Guest trial")} · {authSession.guestSession?.maxOperations ?? 20} {copy("次可用操作", "operations available")}
                </span>
                <button
                  className="guest-save-button"
                  disabled={busy}
                  onClick={() => redirectToRegistration()}
                >
                  {copy("注册并保存", "Sign up to save")}
                </button>
              </>
            ) : null}
            <p className="user-menu-heading">{copy("设置", "Settings")}</p>
                <div className="resource-manager" ref={resourceMenuRef}>
              <button
                className="resource-manager-trigger"
                type="button"
                data-testid="user-resource-manager"
                aria-expanded={resourceMenuOpen}
                aria-haspopup="menu"
                disabled={busy || isGuest}
                onClick={() => setResourceMenuOpen((value) => !value)}
              >
                {copy("管理", "Manage")}
              </button>
              {resourceMenuOpen ? (
                <div className="resource-menu" role="menu" aria-label={copy("资源管理", "Resource management")}>
                  <div className="resource-menu-heading">
                    <strong>{copy("资源管理", "Resource management")}</strong>
                    <span>{currentWorkspaceRole === "owner" ? copy("所有者权限", "Owner access") : copy("仅所有者可删除", "Owner only")}</span>
                  </div>
                  <button
                    className="resource-menu-action danger"
                    type="button"
                    role="menuitem"
                    data-testid="delete-current-table"
                    disabled={currentWorkspaceRole !== "owner" || !tableId}
                    onClick={() => openResourceDeleteDialog("table")}
                  >
                    <strong>{copy("删除当前表格", "Delete current table")}</strong>
                    <span>{copy(`${tableRowCount} 行 · ${tableColumnCount} 列`, `${tableRowCount} rows · ${tableColumnCount} columns`)}</span>
                  </button>
                  <button
                    className="resource-menu-action danger"
                    type="button"
                    role="menuitem"
                    data-testid="delete-current-workspace"
                    disabled={currentWorkspaceRole !== "owner" || !workspaceId}
                    onClick={() => openResourceDeleteDialog("workspace")}
                  >
                    <strong>{copy("删除当前工作区", "Delete current workspace")}</strong>
                    <span>{copy(`包含 ${workspaceTables.length} 张表格`, `Contains ${workspaceTables.length} tables`)}</span>
                  </button>
                </div>
              ) : null}
                </div>
            <button
              className="ghost-button"
              type="button"
              aria-label={copy("切换到英文", "Switch to Chinese")}
              onClick={switchLanguage}
            >
              {lang === "zh" ? "语言 · English" : "Language · 中文"}
            </button>
            <details className="user-developer-options">
              <summary>{copy("开发选项", "Developer options")}</summary>
<button type="button" className="ghost-button" onClick={() => { const next = navigationVersion === "new" ? "legacy" : "new"; setNavigationVersion(next); const url = new URL(window.location.href); url.searchParams.set("navigation", next); window.history.replaceState({}, "", url.toString()); }}>{navigationVersion === "new" ? copy("旧版导航", "Legacy navigation") : copy("新版导航", "New navigation")}</button>
              <a className="mode-link ghost-link" href={agentPageUrl}>{copy("调试页", "Debug view")}</a>
            </details>
            <button className="ghost-button" disabled={busy} onClick={handleRefreshFromToolbar}>
              {copy("刷新", "Refresh")}
            </button>

              </div>
            </details>
            {canAccountActions ? (
              <details className="account-menu">
                <summary aria-label={copy("打开账户菜单", "Open account menu")}>
                  <span className="account-menu-avatar" aria-hidden="true">
                    {String(viewerIdentity.displayName || viewerIdentity.email || "A").trim().slice(0, 1).toUpperCase()}
                  </span>
                  <span className="account-menu-name">{viewerIdentity.displayName || viewerIdentity.email}</span>
                </summary>
                <div className="account-menu-popover">
                  <div className="account-menu-identity">
                    <strong>{viewerIdentity.displayName || copy("我的账户", "My account")}</strong>
                    <span>{viewerIdentity.email}</span>
                  </div>
                  {accountUser ? (
                    <>
                      <button type="button" onClick={() => setAccountDialogOpen(true)}>
                        {copy("编辑个人资料", "Edit profile")}
                      </button>
                    </>
                  ) : null}
                  <button className="account-menu-logout" type="button" onClick={handleAccountLogout}>
                    {copy("退出登录", "Log out")}
                  </button>
                </div>
              </details>
            ) : null}
          </div>
        </header>

        {reader && reader.workspaceId === workspaceId && <LargeTableReader
          key={reader.tableId} item={reader} lang={lang}
          onClose={() => setReader(null)}
          onFull={() => { setReader(null); selectNavigationTable(reader, true); }} />}
        <input
          ref={excelInputRef}
          type="file"
          accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          hidden
          onChange={handleExcelImportChange}
        />

        <main
          className="user-layout"
          data-navigation-collapsed={navigationCollapsed ? "true" : "false"}
          data-chat-collapsed={chatCollapsed ? "true" : "false"}
          data-mobile-section={userMobileSection}
          data-has-pending={pendingPlan ? "true" : "false"}
        >
          {navigationVersion === "new" && !navigationCollapsed && <>
            <button className="table-nav-backdrop" type="button" aria-label={copy("关闭导航", "Dismiss navigation")} onClick={closeNavigation} />
            <TableNavigation key={`${accountUser?.id || accountUser?.userId || embedConfig.debugUserId || "local"}:${workspaceId}`} workspaceId={workspaceId} workspaceName={userWorkspaceName(currentWorkspace)} tableId={tableId} history={navigationHistory} busy={busy || tableSwitchPending} onSelect={selectNavigationTable} onCreate={isReadOnly ? undefined : createNavigationTable} onClose={closeNavigation} lang={lang} refreshKey={navigationRefresh}><WorkbookNavigation {...bookProps} /></TableNavigation>
          </>}
          <nav className="user-mobile-tabs" aria-label={copy("移动端工作区视图", "Mobile workspace view")}>
            {[
              ["chat", copy("对话", "Chat")],
              ["table", copy("表格", "Table")],
              ["changes", copy("变更", "Changes")],
            ].map(([value, label]) => (
              <button
                className={userMobileSection === value ? "active" : ""}
                type="button"
                aria-pressed={userMobileSection === value}
                key={value}
                onClick={() => setUserMobileSection(value)}
              >
                {label}
              </button>
            ))}
          </nav>

          <section className="user-chat-panel card" data-mobile-panel="chat">
            <div className="user-panel-heading">
              <div>
                <h2>{copy("对话", "Chat")}</h2>
                <span role="status">{userWorkflowState.description}</span>
              </div>
              <div className="user-review-shortcut">
                <span className={`ai-status-pill ${userWorkflowState.tone}`}>
                  {userWorkflowState.label}
                </span>
                {pendingPlan && <button className="ghost-button" type="button" aria-controls="user-pending-review" onClick={showPendingReview}>
                  {copy("查看变更", "Review changes")}
                </button>}
              </div>
            </div>

            <div className="user-chat-list" aria-live="polite" ref={chatListRef}
              onScroll={(event) => {
                const list = event.currentTarget;
                followChatRef.current = list.scrollHeight - list.scrollTop - list.clientHeight < 80;
              }}>
              {chatMessages.map((message, index) => (
                <article
                  key={message.id || `${message.role}_${index}`}
                  className={`user-message ${message.role === "user" ? "from-user" : "from-agent"}`}
                >
                  <strong>{message.role === "user" ? copy("你", "You") : "AI"}</strong>
                  <SafeMarkdown text={message.body} />
                  {message.meta ? <span>{message.meta}</span> : null}
                </article>
              ))}
              {busy && agentProgress ? <AgentProgress progress={agentProgress} lang={lang} /> : null}
            </div>

            <div className="user-composer">
              <div className="user-operation-target" data-testid="ai-operation-target"><strong>{copy("当前操作", "Current target")}: {userWorkspaceName(currentWorkspace)} / {tableId ? activeTableName : copy("尚未选择表格", "No table selected")}</strong><details className="user-target-details"><summary>{copy("表格详情", "Table details")}</summary><small>{tableId || "—"}</small></details></div>
              {!conversation.length ? (
                <div className="user-prompt-suggestions">
                  {contextualPrompts({ table, selectedCells, lang, readOnly: isReadOnly, unavailable: agentConnectionStatus === "error" }).map((prompt) => (
                    <button
                      key={prompt}
                      className="ghost-button quick-pill"
                      type="button" disabled={agentConnectionStatus === "error"}
                      disabled={busy}
                      onClick={() => {
                        setInputMode("natural");
                        setPromptValue(prompt);
                      }}
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              ) : null}
              <textarea
                ref={userComposerRef}
                aria-label={copy("告诉 AI 你想怎样修改表格", "Tell AI how to change your table")}
                value={promptValue}
                onFocus={() => setInputMode("natural")}
                onChange={(event) => {
                  setInputMode("natural");
                  setPromptValue(event.target.value);
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    if (!busy && !tableSwitchPending && tableId && promptValue.trim()) {
                      handleGeneratePlan();
                    }
                  }
                }}
                placeholder={copy(isReadOnly ? "提问或分析当前表格（只读）" : "说说要建什么表，或怎样修改现有表格", isReadOnly ? "Ask about this table (read-only)" : "Describe a new table or a change to an existing one")}
              />
              <div className="user-composer-actions">
                <span>{copy("Enter 发送 · Shift + Enter 换行", "Enter to send · Shift + Enter for a new line")}</span>
                <button disabled={busy || tableSwitchPending || !tableId || !promptValue.trim()} onClick={handleGeneratePlan}>
                  {busy ? `${userWorkflowState.label}...` : copy("发送", "Send")}
                </button>
              </div>
            </div>
          </section>

          <section className="user-table-panel card" data-mobile-panel="table">
            {navigationVersion === "new" && <nav className="table-open-tabs" aria-label={copy("已打开的表格", "Open tables")}>
              {navigationHistory.tabs.map((item) => <div key={item.tableId} className={item.tableId === tableId ? "active" : ""}>
                <button type="button" disabled={busy || tableSwitchPending} aria-current={item.tableId === tableId ? "page" : undefined} title={`${item.name} · ${item.tableId}`} onClick={() => selectNavigationTable(item)}>{item.name || copy("未命名表格", "Untitled table")}</button>
                {item.tableId !== tableId && <button type="button" aria-label={`${copy("关闭标签", "Close tab")} ${item.tableId}`} onClick={() => navigationHistory.closeTab(item.tableId)}><WorkbenchIcon name="close" /></button>}
              </div>)}
            </nav>}
            <div className="user-panel-heading">
              <div>
                <h2 className={navigationVersion === "new" ? "workbench-screen-reader" : undefined}>{activeTableName}</h2>
              </div>
              <div className="workspace-meta-badges">
                <button className="ghost-button user-chat-toggle" type="button" aria-expanded={!chatCollapsed} onClick={toggleChatPanel}>
                  {chatCollapsed ? copy("展开 AI 助手", "Show AI assistant") : copy("收起 AI 助手", "Hide AI assistant")}
                </button>
                <span>v{currentVersion}</span>
                <span>{tableRowCount} {copy("行", "rows")} · {tableColumnCount} {copy("列", "columns")}</span>
                {pendingPlan && chatCollapsed && <button className="ghost-button" type="button" aria-controls="user-pending-review" onClick={showPendingReview}>
                  {copy("查看变更", "Review changes")}
                </button>}
                <button className="ghost-button" disabled={!gridEditor.canWrite || !historyActions.undo || Boolean(pendingPlan)} title={copy("撤销本页当前表格中你最近的修改 (Ctrl+Z)", "Undo your latest change in this page and table (Ctrl+Z)")} onClick={handleUndoFromToolbar}>
                  {copy("撤销", "Undo")}
                </button>
                <button className="ghost-button" disabled={!gridEditor.canWrite || !historyActions.redo || Boolean(pendingPlan)} title={copy("重做最近撤销的修改 (Ctrl+Shift+Z / Ctrl+Y)", "Redo the latest undone change (Ctrl+Shift+Z / Ctrl+Y)")} onClick={handleRedoFromToolbar}>{copy("重做", "Redo")}</button>
              </div>
            </div>

            <div className="user-formula-bar">
              <GridNameBox tableId={tableId} address={selectionRange && selectedCells.length > 1 ? `${getColumnLabel(selectionRange.colStart)}${selectionRange.rowStart + 1}:${getColumnLabel(selectionRange.colEnd)}${selectionRange.rowEnd + 1}` : activeCellAddress}
                rows={visibleRows.length} columns={orderedColumns.length} disabled={busy || Boolean(directCellEditor) || hasPendingFormulaEdit()}
                onSelect={gridEditor.selectRange} onReload={handleRefreshFromToolbar} onCancel={() => focusSelectedCell(selectionAnchor?.rowId, selectionAnchor?.columnKey)} lang={lang} />
              <input
                className="formula-input"
                aria-label={copy("编辑选中单元格", "Edit selected cells")}
                disabled={isReadOnly || !selectedCells.length}
                list={activeValidationOptionsId}
                value={editorValue}
                onChange={(event) => {
                  setEditorValue(event.target.value);
                  setCellSaveState({ tone: "editing", message: copy("编辑中", "Editing") });
                }}
                onKeyDown={handleFormulaBarKeyDown}
                onBlur={handleUserFormulaBarBlur}
                placeholder={
                  selectedCells.length > 1
                    ? ui.selectionBatchPlaceholder
                    : selectedCells.length === 1
                      ? copy("输入后按 Enter 保存", "Type a value and press Enter to save")
                      : copy("选择或双击一个单元格", "Select or double-click a cell")
                }
              />
              <span className={`cell-save-state ${cellSaveState.tone}`} aria-live="polite">
                {cellSaveState.message || copy("双击编辑 · Enter 保存", "Double-click to edit · Enter to save")}
              </span>
            </div>

            {recoverableDraft && <div className="grid-draft-recovery" role="status"><span>{copy("这张表格有未保存的编辑草稿。", "This table has an unsaved editing draft.")}</span><button type="button" disabled={busy || isReadOnly} onClick={restoreEditingDraft}>{copy("恢复草稿", "Restore draft")}</button></div>}
            {!busy && (mutationRetryRef.current || historyRetryRef.current || approvalRetryRef.current) && <div className="grid-draft-recovery" role="status"><span>{copy("上次操作的保存结果尚未确认。", "The previous save is not confirmed.")}</span><button type="button" disabled={busy} onClick={reconcilePendingSave}>{copy("核实上次保存", "Reconcile previous save")}</button></div>}
            <GridEditToolbar editor={gridEditor} structureActions={renderSelectionStructureActions()} />

            <div className="sheet-frame user-sheet-frame">
              <ExcelAutoFilterControls
                table={table}
                columns={orderedColumns}
                filters={excelColumnFilters}
                onChange={handleExcelFilterChange}
                onClear={clearExcelFilters}
              />

              <div className="grid-viewport-shell">
                <span className="grid-scroll-hint">{copy("左右滑动查看更多列", "Swipe sideways for more columns")}</span>
                <div className="grid-viewport" ref={gridViewportRef}
                  onCopy={(event) => void gridEditor.copySelection(false, event)}
                  onCut={(event) => void gridEditor.copySelection(true, event)}
                  onPaste={(event) => void gridEditor.paste(event)}>
                  <table className="grid spreadsheet-grid" aria-label={activeTableName}>
                  <thead>
                    <tr>
                      <th
                        className="sticky-col row-header-corner"
                        aria-label={copy("自动行号", "Automatic row numbers")}
                        title={copy("行号会随当前表格顺序自动生成", "Row numbers follow the current table order")}
                        onClick={() => gridEditor.selectRange({ rowStart: 0, rowEnd: visibleRows.length - 1, colStart: 0, colEnd: orderedColumns.length - 1 })}
                      >
                        #
                      </th>
                      {orderedColumns.map((column, columnIndex) => (
                        <th
                          key={column.id}
                          data-grid-column-header={column.id}
                          onClick={(event) => { if (!event.target.closest(".grid-resize-handle, .grid-header-menu-button")) gridEditor.selectHeader("column", columnIndex, event.shiftKey); }}
                          onContextMenu={(event) => gridEditor.openMenu(event, "column", columnIndex)}
                          style={mergeCellStyles(
                            getPreviewedColumnWidthStyle(column),
                            getFrozenCellStyle({
                              table: personalFreezeTable, ...gridGeometry,
                              columns: orderedColumns,
                              columnIndex,
                              isHeader: true,
                            }),
                          )}
                        >
                          <div className="column-header">
                            <span className="column-letter">{getColumnLabel(columnIndex)}</span>
                            <span className="column-title">{column.title || column.key}</span>
                            <button type="button" className="grid-header-menu-button" aria-label={copy(`${column.title || column.key} 列菜单`, `${column.title || column.key} column menu`)} onClick={(event) => gridEditor.openMenu(event, "column", columnIndex)}><WorkbenchIcon name="more" /></button>
                          </div>
                          {renderColumnResizeHandle(column)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {visibleRows.map((row, rowIndex) => (
                      <tr key={row.id} style={getPreviewedRowHeightStyle(row)}>
                        <td
                          className="sticky-col row-id-cell row-header-cell"
                          data-grid-row-header={row.id}
                          onClick={(event) => { if (!event.target.closest(".grid-resize-handle, .grid-header-menu-button")) gridEditor.selectHeader("row", rowIndex, event.shiftKey); }}
                          onContextMenu={(event) => gridEditor.openMenu(event, "row", rowIndex)}
                          style={getFrozenCellStyle({
                            table: personalFreezeTable, ...gridGeometry,
                            columns: orderedColumns,
                            rows: visibleRows,
                            rowIndex,
                            isRowHeader: true,
                          })}
                        >
                          <strong>{rowIndex + 1}</strong>
                          <button type="button" className="grid-header-menu-button" aria-label={copy(`第 ${rowIndex + 1} 行菜单`, `Row ${rowIndex + 1} menu`)} onClick={(event) => gridEditor.openMenu(event, "row", rowIndex)}><WorkbenchIcon name="more" /></button>
                          {renderRowResizeHandle(row)}
                        </td>
                        {orderedColumns.map((column, columnIndex) => {
                          const displayColumn = getGridCellColumn(row, column);
                          const value = row.cells?.[column.key];
                          const cellKey = `${row.id}:${column.key}`;
                          const mergeInfo = getMergedCellRenderInfo({
                            table,
                            rows: visibleRows,
                            columns: orderedColumns,
                            row,
                            column,
                            rowIndex,
                            columnIndex,
                          });
                          if (mergeInfo?.covered) {
                            return null;
                          }
                          const isSelected = selectedCells.some(
                            (cell) => cell.rowId === row.id && cell.columnKey === column.key,
                          );
                          const isActiveCell =
                            selectionAnchor?.rowId === row.id &&
                            selectionAnchor?.columnKey === column.key;
                          const isEditingCell =
                            directCellEditor?.rowId === row.id &&
                            directCellEditor?.columnKey === column.key;
                          const dataValidation = getCellDataValidation(table, row, column, rowIndex, columnIndex);
                          const originalFormula = books.formula(row.id, column.id);
                          const excelComment = getCellComment(table, row, column);
                          const excelImages = getCellImages(table, row, column);
                          const excelCharts = getCellCharts(table, row, column);
                          const excelPivotTables = getCellPivotTables(table, row, column);

                          return (
                            <td
                              key={cellKey}
                              id={getExcelCellDomId(table, row.id, column.key)}
                              rowSpan={mergeInfo?.rowSpan || undefined}
                              colSpan={mergeInfo?.colSpan || undefined}
                              data-row-id={row.id}
                              data-column-key={column.key}
                              style={mergeCellStyles(
                                getPreviewedColumnWidthStyle(displayColumn),
                                getFrozenCellStyle({
                                  table: personalFreezeTable, ...gridGeometry,
                                  columns: orderedColumns,
                                  rows: visibleRows,
                                  columnIndex,
                                  rowIndex,
                                }),
                              )}
                              className={[
                                isSelected ? "selected-cell-anchor" : "",
                                gridFill.contains(rowIndex, columnIndex) ? "grid-fill-preview" : "",
                                mergeInfo ? "merged-cell" : "",
                                dataValidation ? "excel-validation-cell" : "",
                                excelComment ? "excel-comment-cell" : "",
                                excelImages.length ? "excel-image-cell" : "",
                                excelCharts.length ? "excel-chart-cell" : "",
                                excelPivotTables.length ? "excel-pivot-cell" : "",
                                isEditingCell ? "editing-cell" : "",
                                isExcelWrapText(displayColumn) ? "excel-wrap-text-cell" : "excel-single-line-cell",
                                column.type === "number" ? "cell-number" : "",
                              ].join(" ").trim()}
                              tabIndex={isActiveCell ? 0 : -1}
                              aria-selected={isSelected}
                              title={joinCellTitles(
                                originalFormula,
                                formatExcelCommentTitle(excelComment),
                                formatExcelImagesTitle(excelImages),
                                formatExcelChartsTitle(excelCharts),
                                formatExcelPivotTablesTitle(excelPivotTables),
                                formatDataValidationTitle(dataValidation),
                                copy("双击编辑单元格", "Double-click to edit cell"),
                              )}
                              onMouseDown={(event) => handleCellPointerDown(
                                event,
                                row.id,
                                column.key,
                                { focusCell: true },
                              )}
                              onMouseEnter={() => handleCellPointerEnter(row.id, column.key)}
                              onDoubleClick={() => beginDirectCellEdit(row.id, column.key)}
                              onKeyDown={(event) => handleUserCellKeyDown(event, row.id, column.key)}
                            >
                              {originalFormula && <span className="wb-formula" title={originalFormula}>ƒ</span>}
                              {renderUserCellValue(row, displayColumn, value)}
                              {gridEditor.canWrite && selectionRange?.rowEnd === rowIndex && selectionRange?.colEnd === columnIndex && !mergeInfo && <button type="button" className="grid-fill-handle" aria-label={copy("拖动填充选区", "Drag to fill selection")} title={copy("沿行或列拖动；松开后确认填充方式；Esc 取消", "Drag along rows or columns, then choose fill mode; Escape cancels")} onMouseDown={(event) => event.stopPropagation()} onPointerDown={gridFill.start} /> }
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                  </table>
                </div>
                <canvas className="overlay-canvas" ref={canvasRef} />
              </div>
            </div>
            {gridFill.proposal && <section className="grid-fill-confirm" role="dialog" aria-label={copy("确认填充", "Confirm fill")} onKeyDown={(event) => { if (event.key === "Escape") { gridFill.cancel(); focusSelectedCell(selectionAnchor?.rowId, selectionAnchor?.columnKey); } }}>
              <strong>{copy("确认填充", "Confirm fill")}</strong>
              <span>{copy("仅填充当前可见记录；种子区域保留。", "Fill visible records only; keep source cells.")}</span>
              <select autoFocus aria-label={copy("填充方式", "Fill mode")} value={gridFill.proposal.mode} onChange={(event) => gridFill.setMode(event.target.value)}>
                <option value="copy">{copy("复制单元格", "Copy cells")}</option><option value="series">{copy("数值/日期等差序列（其他内容复制）", "Number/date series (copy other content)")}</option>
              </select>
              <button type="button" disabled={!gridEditor.canWrite} onClick={() => void gridFill.confirm()}>{copy("确认填充", "Apply fill")}</button>
              <button type="button" onClick={gridFill.cancel}>{copy("取消", "Cancel")}</button>
            </section>}
            {books.active && <WorkbookTabs key={books.active.workbookId} {...bookProps} canExport={canExportExcel} canRename={currentWorkspaceRole === "owner" && !isReadOnly} />}
            <SelectionStatusBar cells={selectedCells} range={selectionRange} lang={lang} />
          </section>

          <aside
            className={`user-action-panel card ${pendingPlan ? "has-pending" : "is-idle"}`}
            data-mobile-panel="changes"
            id="user-pending-review"
            aria-labelledby="user-pending-review-title"
          >
            <div className="user-panel-heading">
              <div>
                <h2 id="user-pending-review-title" ref={reviewHeadingRef} tabIndex={-1}>{copy("待确认变更", "Pending changes")}</h2>
                <span>{pendingPlan
                  ? copy("检查影响范围后再执行", "Review the impact before applying")
                  : copy("Agent 生成预览后会出现在这里", "Agent previews will appear here")}</span>
              </div>
              <span className={`ai-status-pill ${userWorkflowState.tone}`}>
                {userWorkflowState.label}
              </span>
            </div>

            {pendingPlan && <div className="user-operation-target" data-testid="preview-operation-target"><strong>{copy("本次修改目标", "This change targets")}: {pendingPlan.workspaceId === workspaceId || !pendingPlan.workspaceId ? userWorkspaceName(currentWorkspace) : pendingPlan.workspaceId} / {(pendingPlan.tableId || tableId) === tableId ? activeTableName : (workspaceTables.find((item) => item.tableId === pendingPlan.tableId)?.name || pendingPlan.tableId)}</strong><details className="user-target-details"><summary>{copy("目标详情", "Target details")}</summary><small>{pendingPlan.tableId || pendingPreview?.tableId || tableId}</small></details></div>}
            <div className="user-decision-summary">
              <span className="subheading">{copy("变更摘要", "Change summary")}</span>
              <p className="user-change-summary">{pendingChangeSummary}</p>
              {pendingPreview?.changeSummary ? (
                <div className="user-impact-grid">
                  <span>
                    <strong>{pendingImpact.cellCount}</strong>
                    {copy("单元格", "Cells")}
                  </span>
                  <span>
                    <strong>{pendingImpact.affectedRowCount}</strong>
                    {copy("涉及行", "Rows affected")}
                  </span>
                  <span>
                    <strong>{pendingImpact.rowStructureCount}</strong>
                    {copy("行结构", "Row structure")}
                  </span>
                  <span>
                    <strong>{pendingImpact.columnStructureCount}</strong>
                    {copy("列结构", "Column structure")}
                  </span>
                  <span>
                    <strong>{pendingImpact.mergeCount}</strong>
                    {copy("合并区域", "Merged regions")}
                  </span>
                </div>
              ) : null}
            </div>

            {visiblePendingPreviewChanges.length ? (
              <div className="pending-change-list">
                {visiblePendingPreviewChanges.slice(0, 6).map((change, index) => (
                  <article key={`${change.type}_${index}`} className="pending-change-item">
                    <strong>{getPreviewChangeLabel(change, lang)}</strong>
                    <p>{formatUserPreviewChange(change)}</p>
                  </article>
                ))}
              </div>
            ) : (
              <div className="user-empty-preview">
                <strong>{copy("暂无可确认变更", "No changes to confirm")}</strong>
                <p>{copy("发送需求后，AI 会先把计划和影响范围放在这里。", "After you send a request, AI will place the plan and its impact here first.")}</p>
              </div>
            )}

            <div className="user-action-buttons">
              {pendingPlan && !pendingPlanHasError && pendingPreviewCanApply ? (
                <button type="button" disabled={busy || isReadOnly} onClick={handleExecutePlan}>
                  {copy("确认执行", "Confirm and run")}
                </button>
              ) : pendingPlan && !busy ? <p className="muted-line" role="status">
                {copy("当前预览无法确认。请调整指令或取消。", "This preview can’t be confirmed. Adjust the prompt or cancel.")}
              </p> : null}
              {pendingPlan ? (
                <button className="ghost-button" type="button" disabled={busy} onClick={adjustPendingInstruction}>
                  {copy("调整指令", "Adjust prompt")}
                </button>
              ) : null}
              {pendingPlan ? (
                <button
                  className="ghost-button"
                  type="button"
                  disabled={busy}
                  onClick={cancelFromUserReview}
                >
                  {copy("取消", "Cancel")}
                </button>
              ) : null}
              {pendingPreviewWindowLarge?.hasMore ? (
                <button className="ghost-button" disabled={busy} onClick={handleLoadMorePreviewChanges}>
                  {copy("查看更多", "View more")}
                </button>
              ) : null}
            </div>

            <details className="user-history-panel">
              <summary>{copy("最近修改", "Recent changes")} ({history.length})</summary>
              <div className="user-history-list">
                {history.length ? history.slice(0, 10).map((item) => (
                  <article key={item.id}>
                    <strong>{(item.original_tx?.ops || []).map((op) => op.op).join("、") || "table change"}</strong>
                    <span>{item.actorUserId || item.meta?.user_id || item.original_tx?.meta?.user_id || "system"}</span>
                    <small>v{item.appliedVersion || "?"} · {item.changeSetId || item.id}</small>
                  </article>
                )) : <p className="muted-line">{copy("还没有修改记录。", "No changes yet.")}</p>}
              </div>
            </details>

            <details className="user-diagnostics" open={Boolean(error)}>
              <summary>{error ? userErrorTitle : copy("诊断信息", "Diagnostics")}</summary>
              {error ? (
                <div className="user-error-box">
                  <strong>{error}</strong>
                  <p>{copy("这不会修改表格。你可以调整指令后重试，或复制诊断信息排查接口。", "The table was not changed. Adjust the prompt and retry, or copy the diagnostics to investigate the API.")}</p>
                  <button className="ghost-button" onClick={copyDiagnostics}>
                    {copy("复制诊断信息", "Copy diagnostics")}
                  </button>
                </div>
              ) : null}
              <pre>{prettyJson(userDiagnostics)}</pre>
            </details>
          </aside>
        </main>

        {excelImportDialogOpen && excelImportDraft ? (
          <div className="dialog-backdrop" onClick={() => setExcelImportDialogOpen(false)}>
            <section
              className="card agent-dialog excel-import-dialog user-excel-import-dialog"
              role="dialog"
              aria-modal="true"
              aria-labelledby="user-excel-import-title"
              tabIndex={-1}
              onClick={(event) => event.stopPropagation()}
            >
              <div className="panel-heading">
                <div>
                  <h2 id="user-excel-import-title">{copy("导入 Excel", "Import Excel")}</h2>
                  <span>{excelImportDraft.file?.name || "workbook.xlsx"}</span>
                </div>
                <div className="dialog-heading-actions">
                  <span>{excelImportStatus || copy("预览", "Preview")}</span>
                  <button
                    className="ghost-button dialog-close-button"
                    type="button"
                    aria-label={copy("关闭导入窗口", "Close import dialog")}
                    onClick={() => setExcelImportDialogOpen(false)}
                  >
                    {copy("关闭", "Close")}
                  </button>
                </div>
              </div>

              <div className="excel-import-target-note">
                <strong>{copy("导入到", "Import into")}: {userExcelTargetWorkspace}</strong>
                <span>
                  {userExcelSelectedSheetNames.length > 1
                    ? copy(
                        `将为选中的 ${userExcelSelectedSheetNames.length} 个 Sheet 创建 ${userExcelSelectedSheetNames.length} 张新表，不会修改当前表。`,
                        `${userExcelSelectedSheetNames.length} selected sheets will create ${userExcelSelectedSheetNames.length} new tables. The current table will not be changed.`,
                      )
                    : copy(
                        "将创建 1 张新表，不会修改当前表。",
                        "One new table will be created. The current table will not be changed.",
                      )}
                </span>
              </div>

              <div className="excel-import-boundary-note">
                {copy(
                  "静态导入：公式会尽量按当前值导入；图表、图片、批注和数据透视表仅保留元数据或摘要。",
                  "Static import: formulas use current values where possible; charts, images, comments, and pivot tables are retained as metadata or summaries.",
                )}
              </div>

              {books.enabled && <TemplateOption lang={lang} draft={excelImportDraft} update={setExcelImportDraft} />}
              <div className="dialog-grid user-excel-import-grid">
                <label className="dialog-field">
                  <span className="subheading">{copy("表名", "Table name")}</span>
                  <input
                    value={excelImportDraft.tableName || ""}
                    onChange={(event) =>
                      setExcelImportDraft((current) => ({
                        ...current,
                        tableName: event.target.value,
                      }))
                    }
                  />
                  {excelImportDraft.preview?.suggestedTableName ? (
                    <small className="muted-line">
                      {copy("已根据标题候选预填；最终名称以此输入框为准。", "Prefilled from a title candidate; this field is the final name.")}
                    </small>
                  ) : null}
                </label>

                <label className="dialog-field">
                  <span className="subheading">Sheet</span>
                  <select
                    value={excelImportDraft.sheetName || ""}
                    onChange={(event) =>
                      setExcelImportDraft((current) => {
                        const nextSheetName = event.target.value;
                        const savedDraft = saveCurrentExcelImportSheetOption(current);
                        const currentSelected = savedDraft?.selectedSheetNames || [];
                        const nextSelected = currentSelected.includes(nextSheetName)
                          ? currentSelected
                          : [nextSheetName];
                        const nextDraft = applyExcelImportSheetOption(savedDraft, nextSheetName, nextSelected);
                        return {
                          ...nextDraft,
                          sheetSelectionConfirmed: currentSelected.includes(nextSheetName)
                            ? savedDraft.sheetSelectionConfirmed
                            : false,
                          warningsAcknowledged: false,
                        };
                      })
                    }
                  >
                    {(excelImportDraft.preview?.sheets || []).map((name) => (
                      <option key={name} value={name}>{name}</option>
                    ))}
                  </select>
                </label>

                {(excelImportDraft.preview?.sheets || []).length > 1 ? (
                  <label className="dialog-field">
                    <span className="subheading">{copy("当前 Sheet 表名", "Current sheet table name")}</span>
                    <input
                      value={excelImportDraft.sheetTableName || ""}
                      placeholder={
                        excelImportDraft.tableName && excelImportDraft.sheetName
                          ? `${excelImportDraft.tableName} - ${excelImportDraft.sheetName}`
                          : ""
                      }
                      onChange={(event) =>
                        setExcelImportDraft((current) => ({
                          ...current,
                          sheetTableName: event.target.value,
                        }))
                      }
                    />
                    <small className="muted-line">
                      {copy("每个选中 Sheet 都会以这里确认的名称创建独立数据表。", "Each selected sheet will create a separate table with its confirmed name.")}
                    </small>
                  </label>
                ) : null}

                {(excelImportDraft.preview?.sheets || []).length > 1 ? (
                  <div className="dialog-field user-excel-sheet-picker">
                    <span className="subheading">{copy("选择要导入的 Sheet", "Choose sheets to import")}</span>
                    <div className="excel-sheet-list">
                      {(excelImportDraft.preview?.sheets || []).map((name) => {
                        const checked = userExcelSelectedSheetNames.includes(name);
                        return (
                          <label className="excel-sheet-option" key={name}>
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(event) =>
                                setExcelImportDraft((current) => {
                                  const currentSelected = current?.selectedSheetNames || [];
                                  const nextSelected = event.target.checked
                                    ? [...new Set([...currentSelected, name])]
                                    : currentSelected.filter((sheetName) => sheetName !== name);
                                  if (!nextSelected.length) {
                                    return current;
                                  }
                                  const savedDraft = saveCurrentExcelImportSheetOption(current);
                                  const nextSheetName = nextSelected.includes(savedDraft.sheetName)
                                    ? savedDraft.sheetName
                                    : nextSelected[0];
                                  const nextDraft = applyExcelImportSheetOption(
                                    savedDraft,
                                    nextSheetName,
                                    nextSelected,
                                  );
                                  return {
                                    ...nextDraft,
                                    selectedSheetNames: nextSelected,
                                    sheetName: nextSheetName,
                                    sheetSelectionConfirmed: false,
                                    warningsAcknowledged: false,
                                  };
                                })
                              }
                            />
                            <span>{name}</span>
                          </label>
                        );
                      })}
                    </div>
                  </div>
                ) : null}

                <label className="dialog-field excel-import-confirmation-field">
                  <span className="subheading">{copy("导入范围确认", "Import scope confirmation")}</span>
                  <span className="excel-import-confirmation-option">
                    <input
                      type="checkbox"
                      checked={Boolean(excelImportDraft.sheetSelectionConfirmed)}
                      onChange={(event) =>
                        setExcelImportDraft((current) => ({
                          ...current,
                          sheetSelectionConfirmed: event.target.checked,
                          importPlan: null,
                          importPlanDecisionKey: "",
                          warningsAcknowledged: false,
                        }))
                      }
                    />
                    {copy(
                      `我确认只导入已选中的 ${userExcelSelectedSheetNames.length} 个 Sheet；未选中的 Sheet 不会写入工作区。`,
                      `I confirm that only the ${userExcelSelectedSheetNames.length} selected sheet(s) will be imported.`,
                    )}
                  </span>
                </label>

                <div className="dialog-field user-excel-preview-summary">
                  <span className="subheading">{copy("预览摘要", "Preview summary")}</span>
                  <div className="workspace-meta-badges">
                    <span>{excelImportDraft.preview?.rows ?? 0}R</span>
                    <span>{excelImportDraft.preview?.columns ?? 0}C</span>
                    <span>
                      {(excelImportDraft.preview?.warnings || []).length} {copy("条提示", "warnings")}
                    </span>
                  </div>
                </div>
              </div>

              {excelImportPlan ? (
                <div className={`excel-import-governance-panel risk-${excelImportPlan.riskLevel || "low"}`}>
                  <div className="excel-import-plan-heading">
                    <strong>{copy("受控导入方案", "Governed import plan")}</strong>
                    <span>{copy("风险", "Risk")}: {excelImportPlan.riskLevel || "low"}</span>
                    <span>{copy("状态", "Status")}: {excelImportPlan.status}</span>
                  </div>
                  {!excelImportPlanIsCurrent ? (
                    <p className="excel-import-warning blocking">
                      {copy("设置已经变化，此方案已失效，请重新检查。", "Settings changed. Check the plan again.")}
                    </p>
                  ) : null}
                  {(excelImportPlan.warnings || []).map((warning, index) => (
                    <p
                      className={`excel-import-warning ${warning.severity || "info"}`}
                      key={`${warning.type || "warning"}-${warning.sheetName || "workbook"}-${index}`}
                    >
                      <strong>{warning.sheetName ? `${warning.sheetName}: ` : ""}</strong>
                      {warning.message || warning.type}
                    </p>
                  ))}
                  {excelImportPlan.status === "pending_approval" ? (
                    <p className="excel-import-warning confirmation_required">
                      {copy("该方案必须由工作区所有者审批，审批完成后才能发布。", "Workspace owner approval is required before publishing.")}
                    </p>
                  ) : null}
                  {excelImportNeedsAcknowledgement ? (
                    <label className="excel-import-acknowledgement">
                      <input
                        type="checkbox"
                        checked={Boolean(excelImportDraft.warningsAcknowledged)}
                        onChange={(event) =>
                          setExcelImportDraft((current) => ({
                            ...current,
                            warningsAcknowledged: event.target.checked,
                          }))
                        }
                      />
                      {copy("我已核对以上风险，确认按当前方案发布。", "I reviewed the risks and approve this publish plan.")}
                    </label>
                  ) : null}
                </div>
              ) : null}

              <div className="panel-actions dialog-actions">
                <button className="ghost-button" disabled={busy} onClick={() => refreshExcelImportPreview()}>
                  {copy("刷新预览", "Refresh preview")}
                </button>
                <button
                  className="ghost-button"
                  disabled={busy || !workspaceId || !excelImportDraft.sheetSelectionConfirmed}
                  onClick={prepareExcelImportPlan}
                >
                  {copy("检查导入方案", "Check import plan")}
                </button>
                <button disabled={busy || !workspaceId || !excelImportPublishEnabled} onClick={confirmExcelImport}>
                  {userExcelSelectedSheetNames.length > 1
                    ? copy(`发布 ${userExcelSelectedSheetNames.length} 张表`, `Publish ${userExcelSelectedSheetNames.length} tables`)
                    : copy("发布新表", "Publish new table")}
                </button>
                <button className="ghost-button" disabled={busy} onClick={() => setExcelImportDialogOpen(false)}>
                  {copy("取消", "Cancel")}
                </button>
              </div>
            </section>
          </div>
        ) : null}

        <CollectionFormDialog
          open={collectionFormsOpen}
          tableId={tableId}
          table={table}
          role={currentWorkspaceRole}
          lang={lang}
          onClose={() => setCollectionFormsOpen(false)}
        />

        {deleteDialog ? (
          <div className="resource-delete-backdrop" role="presentation" onMouseDown={closeResourceDeleteDialog}>
            <section
              className="resource-delete-dialog card"
              role="dialog"
              aria-modal="true"
              aria-labelledby="resource-delete-title"
              tabIndex={-1}
              onMouseDown={(event) => event.stopPropagation()}
            >
              <div className="resource-delete-heading">
                <div>
                  <span className="danger-kicker">{copy("不可撤销", "Permanent action")}</span>
                  <h2 id="resource-delete-title">
                    {deleteDialog.kind === "workspace"
                      ? copy("删除这个工作区？", "Delete this workspace?")
                      : copy("删除这张表格？", "Delete this table?")}
                  </h2>
                  <p>
                    {deleteDialog.kind === "workspace"
                      ? copy("工作区内的表格、历史记录和成员访问将一起删除。", "Tables, history, and member access in this workspace will be deleted together.")
                      : copy("表格内容和全部历史记录都会被永久删除。", "The table contents and full history will be permanently deleted.")}
                  </p>
                </div>
                <span className="resource-delete-type">
                  {deleteDialog.kind === "workspace" ? copy("工作区", "Workspace") : copy("表格", "Table")}
                </span>
              </div>

              <div className="resource-delete-target">
                <span>{copy("即将删除", "About to delete")}</span>
                <strong>{deleteDialog.name}</strong>
                <small>{deleteDialog.id}</small>
              </div>

              <div className="resource-delete-impact">
                {deleteDialog.kind === "workspace" ? (
                  <>
                    <div><strong>{deleteDialog.tableCount}</strong><span>{copy("张表格", "tables")}</span></div>
                    <div><strong>{copy("全部", "All")}</strong><span>{copy("对话上下文", "conversations")}</span></div>
                    <div><strong>{copy("全部", "All")}</strong><span>{copy("成员访问", "member access")}</span></div>
                  </>
                ) : (
                  <>
                    <div><strong>{deleteDialog.rowCount}</strong><span>{copy("行", "rows")}</span></div>
                    <div><strong>{deleteDialog.columnCount}</strong><span>{copy("列", "columns")}</span></div>
                    <div><strong>{copy("全部", "All")}</strong><span>{copy("版本历史", "version history")}</span></div>
                  </>
                )}
              </div>

              <label className="resource-delete-confirmation">
                <span>
                  {copy("输入资源名称以确认：", "Type the resource name to confirm:")} <strong>{deleteDialog.name}</strong>
                </span>
                <input
                  data-dialog-initial-focus
                  data-testid="resource-delete-confirmation"
                  value={deleteConfirmation}
                  disabled={busy}
                  autoComplete="off"
                  spellCheck="false"
                  onChange={(event) => setDeleteConfirmation(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && deleteConfirmation.trim() === deleteDialog.name.trim() && !busy) {
                      void confirmResourceDeletion();
                    }
                  }}
                />
              </label>

              {deleteStatus ? <p className="resource-delete-status">{deleteStatus}</p> : null}

              <div className="resource-delete-actions">
                <button className="ghost-button" type="button" disabled={busy} onClick={closeResourceDeleteDialog}>
                  {copy("取消", "Cancel")}
                </button>
                <button
                  className="resource-delete-button"
                  type="button"
                  data-testid="confirm-resource-delete"
                  disabled={busy || deleteConfirmation.trim() !== deleteDialog.name.trim()}
                  onClick={confirmResourceDeletion}
                >
                  {busy
                    ? copy("正在删除…", "Deleting…")
                    : deleteDialog.kind === "workspace"
                      ? copy("永久删除工作区", "Permanently delete workspace")
                      : copy("永久删除表格", "Permanently delete table")}
                </button>
              </div>
            </section>
          </div>
        ) : null}

        {collaborationOpen ? (
          <div className="collaboration-backdrop" role="presentation" onMouseDown={() => setCollaborationOpen(false)}>
            <section
              className="collaboration-dialog card"
              role="dialog"
              aria-modal="true"
              aria-labelledby="collaboration-title"
              tabIndex={-1}
              onMouseDown={(event) => event.stopPropagation()}
            >
              <div className="collaboration-dialog-heading">
                <div>
                  <span className="eyebrow">{copy("工作区成员", "Workspace members")}</span>
                  <h2 id="collaboration-title">{copy("分享协作", "Share & collaborate")}</h2>
                  <p>{userWorkspaceName(currentWorkspace)} · {userWorkspaceRoleLabel(collaborationRole)}</p>
                </div>
                <button className="ghost-button" data-dialog-initial-focus onClick={() => setCollaborationOpen(false)}>{copy("关闭", "Close")}</button>
              </div>

              {collaborationRole === "owner" ? (
                <div className="collaboration-invite-form">
                  <label>
                    <span>{copy("受邀人邮箱", "Invitee email")}</span>
                    <input
                      type="email"
                      value={inviteEmail}
                      placeholder="name@company.com"
                      onChange={(event) => setInviteEmail(event.target.value)}
                    />
                  </label>
                  <label>
                    <span>{copy("角色", "Role")}</span>
                    <select value={inviteRole} onChange={(event) => setInviteRole(event.target.value)}>
                      <option value="editor">{copy("可编辑", "Editor")}</option>
                      <option value="viewer">{copy("只读", "Viewer")}</option>
                    </select>
                  </label>
                  <button disabled={busy || !inviteEmail.trim()} onClick={handleCreateInvite}>{copy("创建邀请", "Create invite")}</button>
                </div>
              ) : null}

              {createdInvite ? (
                <div className="created-invite-box">
                  <strong>{copy("邀请链接已生成", "Invite link created")}</strong>
                  <input readOnly value={createdInvite.acceptUrl} />
                  <button className="ghost-button" onClick={() => copyTextToClipboard(createdInvite.acceptUrl)}>
                    {copy("复制邀请链接", "Copy invite link")}
                  </button>
                  <span>{copy("仅发送给", "Send only to")} {createdInvite.emailNormalized} · {copy("到期时间", "Expires")} {createdInvite.expiresAt}</span>
                </div>
              ) : null}

              {collaborationStatus ? <p className="collaboration-status">{collaborationStatus}</p> : null}
              <div className="collaboration-member-list">
                {collaborationMembers.map((member) => (
                  <article key={member.userId} className="collaboration-member-row">
                    <span className="member-avatar">{(member.displayName || member.email || member.userId || "U").trim().slice(0, 1).toUpperCase()}</span>
                    <div>
                      <strong>{member.displayName || member.email || member.userId}</strong>
                      {member.displayName && member.email && member.displayName !== member.email ? <span>{member.email}</span> : null}
                    </div>
                    {collaborationRole === "owner" && member.role !== "owner" ? (
                      <div className="member-actions">
                        <select
                          aria-label={`${copy("修改", "Change")} ${member.displayName || member.email} ${copy("的角色", "role")}`}
                          value={member.role}
                          onChange={(event) => handleMemberRoleChange(member.userId, event.target.value)}
                        >
                          <option value="editor">{copy("可编辑", "Editor")}</option>
                          <option value="viewer">{copy("只读", "Viewer")}</option>
                        </select>
                        <button className="ghost-button" onClick={() => handleRemoveMember(member.userId)}>{copy("移除", "Remove")}</button>
                      </div>
                    ) : (
                      <span className={`member-role role-${member.role}`}>{userWorkspaceRoleLabel(member.role)}</span>
                    )}
                  </article>
                ))}
              </div>
              <p className="collaboration-footnote">
                {copy(
                  "多人可同时查看，每张表每次由一人编辑。",
                  "Everyone can view together. One person edits each table at a time.",
                )}
              </p>
            </section>
          </div>
        ) : null}
      </div>
    );
  }

  return (
    <div
      className={`shell${isEmbed ? " embed-shell" : " playground-shell"}${isTestMode ? " test-mode-shell" : ""}${showDevTools ? " show-devtools" : ""}`}
      data-testid="agent-table-engine-console"
      data-test-mode={isTestMode ? "true" : "false"}
    >
        {isEmbed ? (
          <header className="embed-bar">
            <strong>{embedConfig.title || table?.meta?.name || "Embedded Table"}</strong>
            <span>mode: {embedConfig.mode}</span>
            <span>workspaceId: {workspaceId || "-"}</span>
            <span>conversationId: {conversationId || "-"}</span>
            <span>tableId: {tableId}</span>
            <span>version: {currentVersion}</span>
          </header>
        ) : (
          <header className="playground-topbar card" data-testid="console-topbar">
            <div className="topbar-main">
              <div className="workspace-page-title">
                <p className="eyebrow">{copy("AI 表格编辑器", "AI Table Editor")}</p>
                <h1>{sheetName}</h1>
                <p className="hero-copy">{aiEditStatusLabel} · {copy("AI 已连接", "AI connected")}</p>
              </div>
              <div className="topbar-actions">
                {isGuest ? (
                  <>
                    <span className="guest-session-pill">
                      {copy("访客体验 · 注册后保存", "Guest trial · Sign up to save")}
                    </span>
                    <button
                      className="guest-save-button"
                      disabled={busy}
                      onClick={() => redirectToRegistration()}
                    >
                      {copy("注册并保存", "Sign up to save")}
                    </button>
                  </>
                ) : null}
                <a className="mode-link ghost-link home-link" href={homeUrl}>
                  {copy("返回首页", "Home")}
                </a>
                <a className="mode-link ghost-link" href={userPageUrl}>
                  {copy("用户页", "User view")}
                </a>
                <button className="ghost-button topbar-icon-button" type="button" onClick={switchLanguage}>
                  {lang === "zh" ? "EN" : "中文"}
                </button>
                <button className="ghost-button topbar-icon-button" disabled={busy || isReadOnly} onClick={handleUndoFromToolbar}>
                  {copy("撤销", "Undo")}
                </button>
                <button className="ghost-button topbar-icon-button" disabled={busy || isReadOnly || !historyActions.redo} onClick={handleRedoFromToolbar}>
                  {copy("重做", "Redo")}
                </button>
                <button className="ghost-button topbar-icon-button" disabled={busy} onClick={handleRefreshFromToolbar}>
                  {copy("刷新", "Refresh")}
                </button>
                <button
                  className={showDevTools ? "mode-button active" : "mode-button"}
                  type="button"
                  onClick={() => setShowDevTools((value) => !value)}
                >
                  {copy("开发者模式", "Developer mode")}
                </button>
                {canAccountActions ? (
                  <details className="account-menu">
                    <summary aria-label={copy("打开账户菜单", "Open account menu")}>
                      <span className="account-menu-avatar" aria-hidden="true">
                        {String(viewerIdentity.displayName || viewerIdentity.email || "A").trim().slice(0, 1).toUpperCase()}
                      </span>
                      <span className="account-menu-name">{viewerIdentity.displayName || viewerIdentity.email}</span>
                    </summary>
                    <div className="account-menu-popover">
                      <div className="account-menu-identity">
                        <strong>{viewerIdentity.displayName || copy("我的账户", "My account")}</strong>
                        <span>{viewerIdentity.email}</span>
                      </div>
                      {accountUser ? (
                        <>
                          <button type="button" onClick={() => setAccountDialogOpen(true)}>
                            {copy("编辑个人资料", "Edit profile")}
                          </button>
                        </>
                      ) : null}
                      <button className="account-menu-logout" type="button" onClick={handleAccountLogout}>
                        {copy("退出登录", "Log out")}
                      </button>
                    </div>
                  </details>
                ) : null}
              </div>
            </div>
            {showDevTools ? (
            <div className="topbar-meta">
              <span>Conversation: {conversationId || "default conversation"}</span>
              <span>Connected Workspaces: {workspaceId || "default workspace"}</span>
              <span>Active Workspace: {workspaceId || "default workspace"}</span>
              <span>Active Table: {previewSummary?.name || table?.meta?.name || tableId}</span>
              {isTestMode ? <span>Test Mode: ON</span> : null}
              <span>{ui.api}: {API_BASE}</span>
              <span>{ui.table}: {previewSummary?.name || table?.meta?.name || tableId}</span>
              <span>
                {ui.window}: {previewWindow?.range || "A1:H20"}
              </span>
              <span>{ui.status}: {busy ? ui.busy : ui.ready}</span>
              <span>{ui.version}: {currentVersion}</span>
              <span>
                {ui.rowsCols}: {previewSummary?.rowCount ?? table?.rows?.length ?? 0} /{" "}
                {previewSummary?.columnCount ?? orderedColumns.length}
              </span>
              <span>
                {ui.agent}:{" "}
                {agentConfig.mode === "external"
                  ? `${ui.external} (${agentConfig.requestStyle})`
                  : agentConfig.mode === "hosted"
                    ? HOSTED_AGENT_LABEL
                    : ui.builtInParser}
              </span>
              <span>
                {ui.connection}:{" "}
                {agentConnectionStatus === "ready"
                  ? ui.connected
                  : agentConnectionStatus === "testing"
                    ? ui.testing
                    : agentConfig.mode === "external"
                      ? ui.notTested
                      : agentConfig.mode === "hosted"
                        ? "server"
                        : ui.builtin}
              </span>
            </div>
            ) : null}
          </header>
        )}

      {activeValidationOptions.length ? (
        <datalist id="excel-validation-options">
          {activeValidationOptions.map((option) => (
            <option key={option} value={option} />
          ))}
        </datalist>
      ) : null}

      <main
        className={[
          "layout",
          isEmbed ? "embed-layout" : pageMode === "engine" ? "engine-layout" : "playground-layout",
          workspaceSidebarCollapsed ? "workspace-sidebar-collapsed" : "",
          agentSidebarCollapsed ? "agent-sidebar-collapsed" : "",
        ]
          .filter(Boolean)
          .join(" ")}
      >
        {isEmbed ? (
          <>
            <section className="board">
              <div className="card spreadsheet-card">
                <div className="panel-heading workspace-heading">
                  <div>
                    <h2>{sheetName}</h2>
                    <span>{tableDescription}</span>
                  </div>
                  <div className="workspace-meta-badges">
                    <span>{workspaceId || "workspace pending"}</span>
                    <span>{conversationId || "conversation pending"}</span>
                    <span>v{currentVersion}</span>
                    <span>{tableRowCount}R</span>
                    <span>{tableColumnCount}C</span>
                  </div>
                </div>

                <SpreadsheetFormulaBar
                  activeCellAddress={activeCellAddress}
                  busy={busy}
                  clearLabel={ui.clearSelection}
                  inputListId={activeValidationOptionsId}
                  isReadOnly={isReadOnly}
                  onChange={(event) => setEditorValue(event.target.value)}
                  onClear={clearSelection}
                  onKeyDown={handleFormulaBarKeyDown}
                  onSubmit={handleFormulaBarSubmit}
                  placeholder={selectedCells.length > 1
                    ? ui.selectionBatchPlaceholder
                    : ui.selectionSinglePlaceholder}
                  selectedCount={selectedCells.length}
                  submitLabel={selectedCells.length > 1 ? ui.submitBatchUpdate : ui.submitUpdateCell}
                  value={editorValue}
                />

                <div className="formula-statusbar">
                  <span>{ui.selectionEditor}: {selectionSummary}</span>
                  <span>{ui.currentWriteSet}: {humanWriteSet(currentWriteSet)}</span>
                </div>

                {renderSelectionStructureActions()}

                <div className="sheet-frame">
                  <div className="sheet-ribbon">
                    <span className="sheet-ribbon-title">{sheetName}</span>
                    <span className="sheet-ribbon-meta">
                      {previewWindow?.range || "A1:H20"} · {humanWriteSet(currentWriteSet)}
                      {hiddenColumnCount ? ` · ${hiddenColumnCount} hidden col${hiddenColumnCount > 1 ? "s" : ""}` : ""}
                      {hiddenRowCount ? ` · ${hiddenRowCount} hidden row${hiddenRowCount > 1 ? "s" : ""}` : ""}
                      {freezePaneLabel ? ` · ${freezePaneLabel}` : ""}
                      {autoFilterLabel ? ` · ${autoFilterLabel}` : ""}
                    </span>
                  </div>

                  <ExcelAutoFilterControls
                    table={table}
                    columns={orderedColumns}
                    filters={excelColumnFilters}
                    onChange={handleExcelFilterChange}
                    onClear={clearExcelFilters}
                  />

                  <div className="grid-viewport-shell">
                    <div className="grid-viewport" ref={gridViewportRef}>
                      <table className="grid spreadsheet-grid">
                      <thead>
                        <tr>
                          <th
                            className="sticky-col row-header-corner"
                            aria-label={copy("自动行号", "Automatic row numbers")}
                            title={copy("行号会随当前表格顺序自动生成", "Row numbers follow the current table order")}
                          >
                            #
                          </th>
                          {orderedColumns.map((column, columnIndex) => (
                            <th
                              key={column.id}
                              style={mergeCellStyles(
                                getPreviewedColumnWidthStyle(column),
                                getFrozenCellStyle({
                                  table,
                                  columns: orderedColumns,
                                  columnIndex,
                                  isHeader: true,
                                }),
                              )}
                            >
                              <div className="column-header">
                                <span className="column-letter">{getColumnLabel(columnIndex)}</span>
                                <span className="column-title">{column.title || column.key}</span>
                              </div>
                              {renderColumnResizeHandle(column)}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {visibleRows.map((row, rowIndex) => (
                          <tr key={row.id} style={getPreviewedRowHeightStyle(row)}>
                            <td
                              className="sticky-col row-id-cell row-header-cell"
                              style={getFrozenCellStyle({
                                table,
                                columns: orderedColumns,
                                rows: visibleRows,
                                rowIndex,
                                isRowHeader: true,
                              })}
                            >
                              <strong>{rowIndex + 1}</strong>
                              <span>{row.id}</span>
                              {renderRowResizeHandle(row)}
                            </td>
                            {orderedColumns.map((column, columnIndex) => {
                              const value = row.cells?.[column.key];
                              const cellKey = `${row.id}:${column.key}`;
                              const mergeInfo = getMergedCellRenderInfo({
                                table,
                                rows: visibleRows,
                                columns: orderedColumns,
                                row,
                                column,
                                rowIndex,
                                columnIndex,
                              });
                              if (mergeInfo?.covered) {
                                return null;
                              }
                              const isSelected = selectedCells.some(
                                (cell) => cell.rowId === row.id && cell.columnKey === column.key,
                              );

                              return (
                                <td
                                  key={cellKey}
                                  id={getExcelCellDomId(table, row.id, column.key)}
                                  rowSpan={mergeInfo?.rowSpan || undefined}
                                  colSpan={mergeInfo?.colSpan || undefined}
                                  data-row-id={row.id}
                                  data-column-key={column.key}
                                  style={mergeCellStyles(
                                    getPreviewedColumnWidthStyle(column),
                                    getFrozenCellStyle({
                                      table,
                                      columns: orderedColumns,
                                      rows: visibleRows,
                                      columnIndex,
                                      rowIndex,
                                    }),
                                  )}
                                  className={[
                                    isSelected ? "selected-cell-anchor" : "",
                                    mergeInfo ? "merged-cell" : "",
                                    isExcelWrapText(column) ? "excel-wrap-text-cell" : "excel-single-line-cell",
                                    column.type === "number" ? "cell-number" : "",
                                  ].join(" ").trim()}
                                  onMouseDown={(event) => handleCellPointerDown(event, row.id, column.key)}
                                  onMouseEnter={() => handleCellPointerEnter(row.id, column.key)}
                                >
                                  {renderCellValue(table, row, column, value)}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                      </table>
                    </div>
                    <canvas className="overlay-canvas" ref={canvasRef} />
                  </div>

                  <div className="sheet-tabs">
                    <button className="sheet-tab active" type="button">
                      {sheetName}
                    </button>
                    <span className="sheet-tab-meta">
                      {tableRowCount} rows · {tableColumnCount} cols
                    </span>
                  </div>
                </div>
              </div>
            </section>

            <aside className="sidebar embed-sidebar">
              <div className="card status-card">
                <div className="panel-heading">
                  <h2>{ui.liveEmbed}</h2>
                  <span>{busy ? ui.busy : "idle"}</span>
                </div>
                <p className="status-line">{status}</p>
                {replayInfo ? <p className="info-line">{replayInfo}</p> : null}
                {error ? <p className="error-line">{error}</p> : null}
              </div>
            </aside>
          </>
        ) : (
          <>
            <aside className="workspace-console card" data-testid="workspace-panel">
              <div className="side-panel-titlebar">
                <span>{workspaceSidebarCollapsed ? "表" : "表格"}</span>
                <button
                  className="side-panel-toggle"
                  type="button"
                  aria-label={workspaceSidebarCollapsed ? "展开历史表格侧栏" : "收起历史表格侧栏"}
                  title={workspaceSidebarCollapsed ? "展开历史表格" : "收起历史表格"}
                  onClick={() => setWorkspaceSidebarCollapsed((value) => !value)}
                >
                  {workspaceSidebarCollapsed ? ">" : "<"}
                </button>
              </div>
              <div className="workspace-panel-block workspace-live-block">
                <span className="subheading">当前表格</span>
                <button className="workspace-table-item active" type="button" title={activeTableName}>
                  <strong>{activeTableName}</strong>
                  <span>{aiEditStatusLabel}</span>
                </button>
              </div>

              <div className="workspace-panel-block workspace-live-block">
                <span className="subheading">最近打开</span>
                <input
                  value={tableSearchQuery}
                  onChange={(event) => setTableSearchQuery(event.target.value)}
                  placeholder="搜索表格..."
                />
                <div className="workspace-table-list">
                  {workspaceTables.length ? (
                    workspaceTables.map((item) => (
                      <button
                        key={item.tableId}
                        className={item.tableId === tableId ? "workspace-table-item active" : "workspace-table-item"}
                        type="button"
                        disabled={busy}
                        onClick={() => switchActiveTable(item.tableId, item.name, item)}
                        title={showDevTools ? `${item.name || item.tableId} · ${item.tableId}` : item.name || item.tableId}
                      >
                        <strong>{item.name || item.tableId}</strong>
                        {showDevTools ? (
                          <>
                            <span>tableId: {item.tableId}</span>
                            <span>
                              v{item.version ?? "-"} · {item.rowCount ?? 0} 行 · {item.columnCount ?? 0} 列
                            </span>
                          </>
                        ) : (
                          <span>{item.rowCount ?? 0} 行 · {item.columnCount ?? 0} 列</span>
                        )}
                      </button>
                    ))
                  ) : (
                    <p className="muted-line">{workspaceTablesStatus}</p>
                  )}
                </div>
              </div>
              {showDevTools ? (
                <div className="workspace-panel-block workspace-live-block">
                  <span className="subheading">开发者</span>
                  <div className="context-card-mini">
                    <span>workspace: {workspaceId || "-"}</span>
                    <span>conversation: {conversationId || "-"}</span>
                    <span>tableId: {tableId}</span>
                  </div>
                </div>
              ) : null}

              <div className="panel-heading">
                <h2>Workspace / Tables</h2>
                <span>{tableRowCount}R · {tableColumnCount}C</span>
              </div>

              <div className="workspace-panel-block">
                <span className="subheading">当前对话已连接</span>
                <label className="workspace-check">
                  <input type="checkbox" checked readOnly />
                  <span>{workspaceId || "默认工作区"}</span>
                </label>
                <label className="workspace-check">
                  <input type="checkbox" checked readOnly />
                  <span>Agent 生成表</span>
                </label>
                <label className="workspace-check">
                  <input type="checkbox" readOnly />
                  <span>归档 / 回收站</span>
                </label>
                <button className="ghost-button" type="button">管理连接</button>
              </div>

              <div className="workspace-panel-block">
                <span className="subheading">表格搜索</span>
                <input readOnly value="" placeholder="表名 / 字段 / 标签 / 内容" />
                <div className="chip-list">
                  <span className="chip">最近</span>
                  <span className="chip">我创建</span>
                  <span className="chip">Agent生成</span>
                  <span className="chip">共享给我</span>
                </div>
              </div>

              <div className="workspace-panel-block">
                <span className="subheading">最近使用</span>
                <article className="workspace-table-item active">
                  <strong>{previewSummary?.name || table?.meta?.name || tableId}</strong>
                  <span>tableId: {tableId}</span>
                  <span>version: v{currentVersion}</span>
                </article>
                <article className="workspace-table-item">
                  <strong>待 Agent 创建的新表</strong>
                  <span>来源：对话生成 / create_table</span>
                </article>
              </div>

              <div className="workspace-panel-block">
                <span className="subheading">全部表格资产</span>
                <article className="workspace-table-item">
                  <strong>{sheetName}</strong>
                  <span>字段：{orderedColumns.slice(0, 4).map((column) => column.title || column.key).join("、")}</span>
                  <span>来源：Engine 当前快照</span>
                </article>
              </div>
            </aside>

            <section
              className={pageMode === "agent" ? "chat-shell agent-console" : "engine-shell agent-console"}
              data-testid="agent-panel"
            >
              <div className="side-panel-titlebar agent-side-titlebar">
                <button
                  className="side-panel-toggle"
                  type="button"
                  aria-label={agentSidebarCollapsed ? "展开 Agent 侧栏" : "收起 Agent 侧栏"}
                  title={agentSidebarCollapsed ? "展开 Agent" : "收起 Agent"}
                  onClick={() => setAgentSidebarCollapsed((value) => !value)}
                >
                  {agentSidebarCollapsed ? "<" : ">"}
                </button>
                <span>{agentSidebarCollapsed ? "AI" : "AI 助手"}</span>
              </div>
              {pageMode === "agent" ? (
                <>
                  <div className="card chat-card ai-assistant-card">
                    <div className="ai-assistant-header">
                      <div>
                        <p className="eyebrow">AI 助手</p>
                        <h2>用自然语言编辑表格</h2>
                      </div>
                      <span className={pendingPlan ? "ai-status-pill pending" : "ai-status-pill"}>
                        {aiEditStatusLabel}
                      </span>
                    </div>

                    <div className="ai-context-panel">
                      <label>
                        <span>当前表格</span>
                        <strong>{activeTableName}</strong>
                      </label>
                      <label>
                        <span>当前选区</span>
                        <strong>{userSelectionLabel}</strong>
                      </label>
                      {!selectedCells.length ? (
                        <p className="muted-line">
                          请先选中要修改的单元格，或在指令中说明要修改整张表。
                        </p>
                      ) : null}
                    </div>

                    <div className="ai-prompt-panel chat-composer">
                      <label className="subheading" htmlFor="ai-natural-prompt">
                        你想怎么修改？
                      </label>
                      <textarea
                        id="ai-natural-prompt"
                        value={promptValue}
                        onFocus={() => setInputMode("natural")}
                        onChange={(event) => {
                          setInputMode("natural");
                          setPromptValue(event.target.value);
                        }}
                        onKeyDown={(event) => {
                          if (event.key === "Enter" && !event.shiftKey) {
                            event.preventDefault();
                            if (!busy) {
                              handleGeneratePlan();
                            }
                          }
                        }}
                        placeholder="例如：新增一行合计，重新计算 Balance，或标记支出大于 1000 的行"
                      />
                      <div className="chat-composer-footer ai-composer-footer">
                        <span className="chat-status-text">{readableAgentPendingHint}</span>
                        <div className="chat-action-buttons">
                          <button className="ai-primary-button" disabled={busy || !promptValue.trim()} onClick={handleGeneratePlan}>
                            {busy ? "正在生成预览..." : "生成预览"}
                          </button>
                        </div>
                      </div>
                      <div className="example-prompt-chips">
                        {[
                          "新增一行合计",
                          "重新计算 Balance",
                          "标记高支出",
                        ].map((prompt) => (
                          <button
                            key={prompt}
                            className="ghost-button quick-pill"
                            type="button"
                            disabled={busy}
                            onClick={() => {
                              setInputMode("natural");
                              setPromptValue(prompt);
                            }}
                          >
                            {prompt}
                          </button>
                        ))}
                      </div>
                    </div>

                    {busy && agentProgress ? <AgentProgress progress={agentProgress} lang={lang} /> : null}
                    <div className="ai-change-preview">
                      <div className="panel-heading compact-heading">
                        <h2>待确认变更</h2>
                        <span>{pendingPlan ? "确认后才会写入表格" : "暂无待确认变更"}</span>
                      </div>
                      <p className="status-line">{pendingChangeSummary}</p>
                      {visiblePendingPreviewChanges.length ? (
                        <div className="pending-change-list">
                          {visiblePendingPreviewChanges.slice(0, 5).map((change, index) => (
                            <article key={`${change.type}_${index}`} className="pending-change-item">
                              <strong>{getPreviewChangeLabel(change, lang)}</strong>
                              <p>{formatPreviewChange(change, lang)}</p>
                            </article>
                          ))}
                        </div>
                      ) : null}
                      <div className="ai-preview-actions">
                        {pendingPlan && !pendingPlanHasError && pendingPreviewCanApply ? (
                          <button className="ai-primary-button" disabled={busy} onClick={handleExecutePlan}>
                            确认应用
                          </button>
                        ) : null}
                        {pendingPlan ? (
                          <>
                            <button className="ghost-button" disabled={busy} onClick={() => setPromptValue(pendingPlan.prompt || promptValue)}>
                              调整指令
                            </button>
                            <button
                              className="ghost-button"
                              disabled={busy}
                              onClick={handleCancelPendingPlan}
                            >
                              取消
                            </button>
                          </>
                        ) : null}
                      </div>
                    </div>
                  </div>

                  {showDevTools ? (
                    <details className="card debug-details" open>
                      <summary>
                        <span>{ui.debugPanel}</span>
                        <span>{localizedDebugTabs.find((tab) => tab.id == debugTab)?.label}</span>
                      </summary>
                      <div className="debug-details-body">
                        <div className="tab-strip">
                          {localizedDebugTabs.map((tab) => (
                            <button
                              key={tab.id}
                              className={debugTab === tab.id ? "mode-button active" : "mode-button"}
                              onClick={() => setDebugTab(tab.id)}
                            >
                              {tab.label}
                            </button>
                          ))}
                        </div>
                        <pre className="json-box">
                          {debugTab === "agent"
                            ? prettyJson(agentOutputJson)
                            : debugTab === "transaction"
                              ? prettyJson(transactionJson)
                              : prettyJson(logsJson)}
                        </pre>
                      </div>
                    </details>
                  ) : null}
                </>
              ) : (
                <>
                  <div className="card engine-panel">
                    <div className="panel-heading">
                      <h2>{pageText.enginePage}</h2>
                      <span>{pageText.directRun}</span>
                    </div>

                    <div className="panel-block">
                      <p className="muted-line">{pageText.engineHint}</p>
                    </div>

                    <div className="panel-block">
                      <label className="subheading">{pageText.basicOps}</label>
                      <div className="quick-grid">
                        <button className="danger-button" disabled={busy} onClick={handleBootstrapFromToolbar}>{ui.resetDemo}</button>
                        <button disabled={busy} onClick={handleRefreshFromToolbar}>{ui.refresh}</button>
                        <button disabled={busy || isReadOnly} onClick={handleUndoFromToolbar}>{ui.undo}</button>
                        <button disabled={busy} onClick={handleReplayFromToolbar}>{ui.replay}</button>
                        <button className="warning-button" disabled={busy || isReadOnly} onClick={() => recordAndRun("Conflict Demo", runConflictDemo)}>{ui.conflictDemo}</button>
                        <button disabled={busy || isReadOnly} onClick={() => recordAndRun("Batch Update", runBatchAdjust)}>{ui.batchUpdate}</button>
                        <button disabled={busy || isReadOnly} onClick={() => recordAndRun("Add Row", runAddRow)}>{ui.addRow}</button>
                        <button disabled={busy || isReadOnly} onClick={() => recordAndRun("Move Row", runMoveRow)}>{ui.moveRow}</button>
                        <button disabled={busy || isReadOnly} onClick={() => recordAndRun("Move Column", runMoveColumn)}>{ui.moveColumn}</button>
                        <button className="danger-button" disabled={busy || isReadOnly} onClick={() => recordAndRun("Delete Column", runDeleteColumn)}>{ui.deleteLastColumn}</button>
                      </div>
                    </div>

                    <div className="panel-block">
                      <label className="subheading">{pageText.commandWorkbench}</label>
                      <div className="mode-switcher chat-mode-switcher">
                        <button
                          className={inputMode === "command" ? "mode-button active" : "mode-button"}
                          aria-pressed={inputMode === "command"}
                          onClick={() => setInputMode("command")}
                        >
                          {ui.commandJson}
                        </button>
                        <button
                          className={inputMode === "natural" ? "mode-button active" : "mode-button"}
                          aria-pressed={inputMode === "natural"}
                          onClick={() => setInputMode("natural")}
                        >
                          {ui.naturalLanguage}
                        </button>
                      </div>
                      <textarea
                        value={promptValue}
                        onChange={(event) => setPromptValue(event.target.value)}
                        placeholder={
                          inputMode === "command"
                            ? ui.jsonPlaceholder
                            : ui.instructionPlaceholder
                        }
                      />
                    </div>

                    <div className="panel-actions">
                      <button disabled={busy} onClick={handleGeneratePlan}>{ui.generatePlan}</button>
                      <button disabled={busy || !pendingPlan} onClick={handleExecutePlan}>{ui.execute}</button>
                      <button
                        disabled={busy}
                        className="ghost-button"
                        onClick={() => {
                          setPromptValue("");
                          setPendingPlan(null);
                          setHighlightRefs([]);
                        }}
                      >
                        {pageText.clearDraft}
                      </button>
                    </div>
                  </div>

                  <div className="card debug-details" open>
                    <div className="panel-heading">
                      <h2>{ui.debugPanel}</h2>
                      <span>{localizedDebugTabs.find((tab) => tab.id === debugTab)?.label}</span>
                    </div>
                    <div className="debug-details-body">
                      <div className="tab-strip">
                        {localizedDebugTabs.map((tab) => (
                          <button
                            key={tab.id}
                            className={debugTab === tab.id ? "mode-button active" : "mode-button"}
                            onClick={() => setDebugTab(tab.id)}
                          >
                            {tab.label}
                          </button>
                        ))}
                      </div>
                      <pre className="json-box">
                        {debugTab === "agent"
                          ? prettyJson(agentOutputJson)
                          : debugTab === "transaction"
                            ? prettyJson(transactionJson)
                            : prettyJson(logsJson)}
                      </pre>
                    </div>
                  </div>

                  <div className="card">
                    <div className="panel-heading">
                      <h2>{pageText.recentRuns}</h2>
                      <span>{executionLog.length} {ui.entries}</span>
                    </div>
                    <div className="history-list compact-list">
                      {executionLog.length ? (
                        executionLog.map((item) => (
                          <article key={item.id} className="history-item">
                            <strong>{item.label}</strong>
                            <p>{item.status} ? {item.latencyMs}ms</p>
                            <p>{item.content}</p>
                          </article>
                        ))
                      ) : (
                        <p className="muted-line">{ui.noRuns}</p>
                      )}
                    </div>
                  </div>
                </>
              )}
            </section>
            <section className="table-shell console-table-shell">
              <div className="card stage-header-card">
                <div className="stage-header">
                  <div>
                    <p className="eyebrow">{ui.stage}</p>
                    <h2>{previewSummary?.name || table?.meta?.name || "Demo Table"}</h2>
                    <p className="muted-line">
                      {ui.preview}: {previewWindow?.range || "A1:H20"} ? {ui.currentWriteSet}:{" "}
                      {humanWriteSet(currentWriteSet)}
                    </p>
                  </div>

                  <div className="stage-actions">
                    <div className="mode-switcher">
                      <button
                        className={stageMode === "preview" ? "mode-button active" : "mode-button"}
                        onClick={() => setStageMode("preview")}
                      >
                        {ui.preview}
                      </button>
                      <button
                        className={stageMode === "live" ? "mode-button active" : "mode-button"}
                        onClick={() => setStageMode("live")}
                      >
                        {ui.liveEmbed}
                      </button>
                    </div>
                    <div className="toolbar-grid compact-toolbar">
                      <button disabled={busy} onClick={handleRefreshFromToolbar}>{ui.refresh}</button>
                      <button disabled={busy || isReadOnly} onClick={handleUndoFromToolbar}>{ui.undo}</button>
                      <button disabled={busy} onClick={handleReplayFromToolbar}>{ui.replay}</button>
                    </div>
                  </div>
                </div>
              </div>

              <div className="card status-card" data-testid="engine-status">
                <div className="panel-heading">
                  <h2>{ui.runtimeStatus}</h2>
                  <span>{busy ? ui.busy : "idle"}</span>
                </div>
                <p className="status-line">{status}</p>
                {replayInfo ? <p className="info-line">{replayInfo}</p> : null}
                {error ? <p className="error-line">{error}</p> : null}
                <p className="muted-line">
                  {ui.currentWriteSet}: {humanWriteSet(currentWriteSet)}
                </p>
              </div>

              {stageMode === "live" ? (
                <div className="card live-card">
                  <div className="panel-heading">
                    <h2>{ui.liveEmbed}</h2>
                    <span>{liveEmbedUrl}</span>
                  </div>
                  <iframe className="live-embed-frame" src={liveEmbedUrl} title="Playground Live Embed" />
                </div>
              ) : (
                <>
                  {pendingPlan ? (
                    <div className="card preview-card">
                      <div className="panel-heading">
                        <h2>{lang === "zh" ? "待确认操作" : "Pending Action"}</h2>
                        <span>{pendingPreviewEnvelope?.data?.type || pendingPlan.kind || ui.plan}</span>
                      </div>
                      <div className="preview-body">
                        <p className="status-line">
                          {pendingPlan.summary || pendingPreviewEnvelope?.message || ui.planGenerated}
                        </p>
                        {pendingPreview ? (
                          <>
                            <div className="preview-summary-grid">
                              <div className="preview-metric">
                                <strong>{pendingImpact.cellCount}</strong>
                                <span>{ui.cellChanges}</span>
                              </div>
                              <div className="preview-metric">
                                <strong>{pendingImpact.affectedRowCount}</strong>
                                <span>{copy("涉及行", "Rows affected")}</span>
                              </div>
                              <div className="preview-metric">
                                <strong>{pendingImpact.rowStructureCount + pendingImpact.columnStructureCount + pendingImpact.mergeCount}</strong>
                                <span>{copy("结构变更", "Structure changes")}</span>
                              </div>
                              <div className="preview-metric">
                                <strong>{pendingPreview.nextVersion ?? currentVersion}</strong>
                                <span>{ui.nextVersion}</span>
                              </div>
                            </div>

                            <div className="chip-list">
                              {(pendingPreview.writeSet || []).map((ref) => (
                                <span key={ref} className="chip">
                                  {ref}
                                </span>
                              ))}
                            </div>

                            {pendingPreviewSummaryLarge ? (
                              <div className="preview-change-list">
                                <article className="preview-change-item">
                                  <strong>Preview summary</strong>
                                  <p>
                                    previewId: {pendingPreviewRef?.previewId || pendingPreviewEnvelope?.data?.previewId}
                                  </p>
                                  <p>
                                    affected tables: {pendingPreviewSummaryLarge.affectedTables ?? 1} · total changes:{" "}
                                    {pendingPreviewSummaryLarge.totalChanges ?? pendingPreviewChanges.length} · risk:{" "}
                                    {pendingPreviewSummaryLarge.riskLevel || "low"}
                                  </p>
                                </article>
                                {(pendingPreviewSummaryLarge.tables || []).map((item) => (
                                  <article key={item.tableId} className="preview-change-item">
                                    <strong>{item.tableName || item.tableId}</strong>
                                    <p>
                                      rows {item.rowChanges ?? 0} · cells {item.cellChanges ?? 0} · columns{" "}
                                      {item.columnChanges ?? 0}
                                    </p>
                                  </article>
                                ))}
                              </div>
                            ) : null}

                            <div className="preview-change-list">
                              {visiblePendingPreviewChanges.length ? (
                                visiblePendingPreviewChanges.map((change, index) => (
                                  <article key={`${change.type}_${index}`} className="preview-change-item">
                                    <strong>{getPreviewChangeLabel(change, lang)}</strong>
                                    <p>{formatPreviewChange(change, lang)}</p>
                                  </article>
                                ))
                              ) : (
                                <p className="muted-line">{ui.noStructuredChanges}</p>
                              )}
                            </div>
                            {pendingPreviewWindowLarge?.hasMore ? (
                              <button
                                className="ghost-button"
                                disabled={busy}
                                onClick={handleLoadMorePreviewChanges}
                              >
                                Load more preview changes
                              </button>
                            ) : null}
                          </>
                        ) : (
                          <p className="muted-line">
                            {pendingPreviewEnvelope?.data?.error
                              ? JSON.stringify(pendingPreviewEnvelope.data.error)
                              : "This plan does not have a structured preview yet."}
                          </p>
                        )}

                        <div className="panel-actions preview-actions">
                          {!pendingPlanHasError && pendingPreviewCanApply ? (
                            <button disabled={busy} onClick={handleExecutePlan}>
                              {readableAgentExecuteLabel}
                            </button>
                          ) : null}
                          <button
                            disabled={busy}
                            className="ghost-button"
                            onClick={handleCancelPendingPlan}
                          >
                            {ui.discardPreview}
                          </button>
                          <button
                            disabled={busy}
                            className="ghost-button"
                            onClick={() => setStageMode("live")}
                          >
                            {ui.openEmbed}
                          </button>
                        </div>
                      </div>
                    </div>
                  ) : null}

                  <div className="card spreadsheet-card" data-testid="table-engine-panel">
                    {pageMode === "engine" ? (
                    <div className="toolbar-card">
                      <div className="ribbon-toolbar">
                        <section className="ribbon-group">
                          <div className="ribbon-buttons">
                            <button className="danger-button" disabled={busy} onClick={handleBootstrapFromToolbar}>{ui.resetDemo}</button>
                            <button disabled={busy || !canImportExcel} onClick={openExcelImportPicker}>
                              {lang === "zh" ? "导入 Excel" : "Import Excel"}
                            </button>
                            <button className="ghost-button" disabled={busy} onClick={openExcelImportAuditDialog}>
                              {lang === "zh" ? "最近导入" : "Recent Imports"}
                            </button>
                            <button disabled={busy} onClick={handleRefreshFromToolbar}>{ui.refresh}</button>
                            <button disabled={busy} onClick={refreshHistory}>{ui.refreshHistory}</button>
                          </div>
                          <span className="ribbon-group-title">Workbook</span>
                        </section>

                        <section className="ribbon-group">
                          <div className="ribbon-buttons">
                            <button disabled={busy || isReadOnly} onClick={handleUndoFromToolbar}>{ui.undo}</button>
                            <button disabled={busy} onClick={handleReplayFromToolbar}>{ui.replay}</button>
                            <button className="warning-button" disabled={busy || isReadOnly} onClick={() => recordAndRun("Conflict Demo", runConflictDemo)}>
                              {ui.conflictDemo}
                            </button>
                          </div>
                          <span className="ribbon-group-title">History</span>
                        </section>

                        <section className="ribbon-group">
                          <div className="ribbon-buttons">
                            <button disabled={busy || isReadOnly} onClick={() => recordAndRun("Add Row", runAddRow)}>
                              {ui.addRow}
                            </button>
                            <button disabled={busy || isReadOnly} onClick={() => recordAndRun("Move Row", runMoveRow)}>
                              {ui.moveRow}
                            </button>
                            <button disabled={busy || isReadOnly} onClick={() => recordAndRun("Move Column", runMoveColumn)}>
                              {ui.moveColumn}
                            </button>
                            <button className="danger-button" disabled={busy || isReadOnly} onClick={() => recordAndRun("Delete Column", runDeleteColumn)}>
                              {ui.deleteLastColumn}
                            </button>
                          </div>
                          <span className="ribbon-group-title">Structure</span>
                        </section>

                        <section className="ribbon-group ribbon-group-narrow">
                          <div className="ribbon-buttons">
                            <button disabled={busy || isReadOnly} onClick={() => recordAndRun("Batch Update", runBatchAdjust)}>
                              {ui.batchUpdate}
                            </button>
                          </div>
                          <span className="ribbon-group-title">Edit</span>
                        </section>
                      </div>
                    </div>
                    ) : null}
                    <input
                      ref={excelInputRef}
                      type="file"
                      accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                      hidden
                      onChange={handleExcelImportChange}
                    />

                    <div className="panel-heading workspace-heading">
                      <div>
                        <h2>{sheetName}</h2>
                        <span>当前选区：{userSelectionLabel}</span>
                      </div>
                      {showDevTools ? (
                        <div className="workspace-meta-badges">
                          <span>{workspaceId || "workspace pending"}</span>
                          <span>{conversationId || "conversation pending"}</span>
                          <span>v{currentVersion}</span>
                          <span>{tableRowCount}R</span>
                          <span>{tableColumnCount}C</span>
                        </div>
                      ) : null}
                    </div>

                    <SpreadsheetFormulaBar
                      activeCellAddress={activeCellAddress}
                      busy={busy}
                      clearLabel={ui.clearSelection}
                      inputListId={activeValidationOptionsId}
                      isReadOnly={isReadOnly}
                      onChange={(event) => setEditorValue(event.target.value)}
                      onClear={clearSelection}
                      onKeyDown={handleFormulaBarKeyDown}
                      onSubmit={handleFormulaBarSubmit}
                      placeholder={selectedCells.length > 1
                        ? ui.selectionBatchPlaceholder
                        : ui.selectionSinglePlaceholder}
                      selectedCount={selectedCells.length}
                      submitLabel={selectedCells.length > 1 ? ui.submitBatchUpdate : ui.submitUpdateCell}
                      value={editorValue}
                    />

                    <div className="formula-statusbar">
                      <span>当前选区：{userSelectionLabel}</span>
                      {showDevTools ? <span>{ui.currentWriteSet}: {humanWriteSet(currentWriteSet)}</span> : null}
                    </div>

                    {renderSelectionStructureActions()}

                    <div className="sheet-frame">
                      <div className="sheet-ribbon">
                        <span className="sheet-ribbon-title">{sheetName}</span>
                        <span className="sheet-ribbon-meta">
                          {pendingPlan ? "预览待确认" : "可编辑"}
                          {hiddenColumnCount ? ` · ${hiddenColumnCount} hidden col${hiddenColumnCount > 1 ? "s" : ""}` : ""}
                          {hiddenRowCount ? ` · ${hiddenRowCount} hidden row${hiddenRowCount > 1 ? "s" : ""}` : ""}
                          {freezePaneLabel ? ` · ${freezePaneLabel}` : ""}
                          {autoFilterLabel ? ` · ${autoFilterLabel}` : ""}
                        </span>
                      </div>

                      <ExcelAutoFilterControls
                        table={table}
                        columns={orderedColumns}
                        filters={excelColumnFilters}
                        onChange={handleExcelFilterChange}
                        onClear={clearExcelFilters}
                      />

                      <div className="grid-viewport-shell">
                        <div className="grid-viewport" ref={gridViewportRef}>
                          <table className="grid spreadsheet-grid">
                          <thead>
                            <tr>
                              <th
                                className="sticky-col row-header-corner"
                                aria-label={copy("自动行号", "Automatic row numbers")}
                                title={copy("行号会随当前表格顺序自动生成", "Row numbers follow the current table order")}
                              >
                                #
                              </th>
                              {orderedColumns.map((column, columnIndex) => (
                                <th
                                  key={column.id}
                                  style={mergeCellStyles(
                                    getPreviewedColumnWidthStyle(column),
                                    getFrozenCellStyle({
                                      table,
                                      columns: orderedColumns,
                                      columnIndex,
                                      isHeader: true,
                                    }),
                                  )}
                                >
                                  <div className="column-header">
                                    <span className="column-letter">{getColumnLabel(columnIndex)}</span>
                                    <span className="column-title">{column.title || column.key}</span>
                                  </div>
                                  {renderColumnResizeHandle(column)}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {visibleRows.map((row, rowIndex) => (
                              <tr key={row.id} style={getPreviewedRowHeightStyle(row)}>
                                <td
                                  className="sticky-col row-id-cell row-header-cell"
                                  style={getFrozenCellStyle({
                                    table,
                                    columns: orderedColumns,
                                    rows: visibleRows,
                                    rowIndex,
                                    isRowHeader: true,
                                  })}
                                >
                                  <strong>{rowIndex + 1}</strong>
                                  <span>{row.id}</span>
                                  {renderRowResizeHandle(row)}
                                </td>
                                {orderedColumns.map((column, columnIndex) => {
                                  const value = row.cells?.[column.key];
                                  const cellKey = `${row.id}:${column.key}`;
                                  const mergeInfo = getMergedCellRenderInfo({
                                    table,
                                    rows: visibleRows,
                                    columns: orderedColumns,
                                    row,
                                    column,
                                    rowIndex,
                                    columnIndex,
                                  });
                                  if (mergeInfo?.covered) {
                                    return null;
                                  }
                                  const isSelected = selectedCells.some(
                                    (cell) => cell.rowId === row.id && cell.columnKey === column.key,
                                  );
                                  const dataValidation = getCellDataValidation(table, row, column, rowIndex, columnIndex);

                                  return (
                                    <td
                                      key={cellKey}
                                      id={getExcelCellDomId(table, row.id, column.key)}
                                      rowSpan={mergeInfo?.rowSpan || undefined}
                                      colSpan={mergeInfo?.colSpan || undefined}
                                      data-row-id={row.id}
                                      data-column-key={column.key}
                                      style={mergeCellStyles(
                                        getPreviewedColumnWidthStyle(column),
                                        getFrozenCellStyle({
                                          table,
                                          columns: orderedColumns,
                                          rows: visibleRows,
                                          columnIndex,
                                          rowIndex,
                                        }),
                                      )}
                                      className={[
                                        isSelected ? "selected-cell-anchor" : "",
                                        mergeInfo ? "merged-cell" : "",
                                        dataValidation ? "excel-validation-cell" : "",
                                        isExcelWrapText(column) ? "excel-wrap-text-cell" : "excel-single-line-cell",
                                        column.type === "number" ? "cell-number" : "",
                                      ].join(" ").trim()}
                                      title={formatDataValidationTitle(dataValidation)}
                                      onMouseDown={(event) => handleCellPointerDown(event, row.id, column.key)}
                                      onMouseEnter={() => handleCellPointerEnter(row.id, column.key)}
                                    >
                                      {renderCellValue(table, row, column, value)}
                                    </td>
                                  );
                                })}
                              </tr>
                            ))}
                          </tbody>
                          </table>
                        </div>
                        <canvas className="overlay-canvas" ref={canvasRef} />
                      </div>

                      <div className="sheet-tabs">
                        <button className="sheet-tab active" type="button">
                          {sheetName}
                        </button>
                        <span className="sheet-tab-meta">
                          {tableRowCount} rows · {tableColumnCount} cols
                        </span>
                      </div>
                    </div>
                  </div>

                  {pageMode === "engine" ? (
                  <div className="table-meta-grid">
                    <div className="card inspector-card">
                      <div className="panel-heading">
                        <h2>{ui.selectionInspector}</h2>
                        <span>{selectedCells.length} {ui.selected}</span>
                      </div>
                      <div className="inspector-body">
                        <p className="muted-line">
                          {ui.anchor}:{" "}
                          {selectionAnchor
                            ? `${selectionAnchor.rowId} ? ${selectionAnchor.columnKey}`
                            : ui.noSelection}
                        </p>
                        <p className="muted-line">
                          {ui.focus}:{" "}
                          {selectionFocus
                            ? `${selectionFocus.rowId} ? ${selectionFocus.columnKey}`
                            : ui.noSelection}
                        </p>
                        <p className="muted-line">{ui.range}: {selectionSummary}</p>
                        <div className="chip-list">
                          {selectedCells.slice(0, 10).map((cell) => (
                            <span key={`${cell.rowId}:${cell.columnKey}`} className="chip">
                              {cell.rowId}:{cell.columnKey}
                            </span>
                          ))}
                          {selectedCells.length > 10 ? (
                            <span className="chip muted-chip">+{selectedCells.length - 10}</span>
                          ) : null}
                        </div>
                      </div>
                    </div>

                    <div className="card">
                      <div className="panel-heading">
                        <h2>{ui.history}</h2>
                        <span>{ui.appendOnly}</span>
                      </div>
                      <div className="history-list">
                        {history.length ? (
                          history.map((item) => (
                            <article key={item.id} className="history-item">
                              <strong>{item.id}</strong>
                              <p>{(item.original_tx?.ops || []).map((op) => op.op).join(", ")}</p>
                              <p>baseVersion: {item.original_tx?.base_version}</p>
                              <p>writeSet: {humanWriteSet(item.original_tx?.write_set)}</p>
                            </article>
                          ))
                        ) : (
                          <p className="muted-line">{ui.noHistory}</p>
                        )}
                      </div>
                    </div>
                  </div>
                  ) : null}
                </>
              )}
            </section>
          </>
        )}
      </main>

      {!isEmbed && showDevTools ? (
        <section className="card pending-diff-dock" data-testid="pending-diff-dock">
          <div className="panel-heading">
            <div>
              <h2>变更预览 / Pending Action</h2>
              <span>
                {pendingPlan
                  ? pendingPreviewEnvelope?.data?.type || pendingPlan.kind || ui.plan
                  : "等待 Agent 生成可确认操作"}
              </span>
            </div>
            <div className="workspace-meta-badges">
              <span>target: {pendingPlan?.tableId || tableId}</span>
              <span>base v{pendingPreview?.baseVersion ?? currentVersion}</span>
              <span>next v{pendingPreview?.nextVersion ?? currentVersion}</span>
            </div>
          </div>

          <div className="pending-diff-grid">
            <div>
              <span className="subheading">作用域</span>
              <p className="muted-line">Conversation：{conversationId || "default conversation"}</p>
              <p className="muted-line">Workspace：{workspaceId || "default workspace"}</p>
              <p className="muted-line">Active Table：{previewSummary?.name || table?.meta?.name || tableId}</p>
            </div>
            <div>
              <span className="subheading">Diff 摘要</span>
              <p className="status-line">
                {pendingPlan?.summary || pendingPreviewEnvelope?.message || "还没有待确认变更。"}
              </p>
              {pendingPreview ? (
                <p className="muted-line">
                  {copy("单元格", "Cells")} {pendingImpact.cellCount} · {copy("涉及行", "Rows affected")} {pendingImpact.affectedRowCount} · {copy("行/列结构", "Row/column structure")} {pendingImpact.rowStructureCount}/{pendingImpact.columnStructureCount} · {copy("合并区域", "Merged regions")} {pendingImpact.mergeCount}
                </p>
              ) : null}
            </div>
            <div>
              <span className="subheading">样本明细</span>
              <div className="pending-diff-sample">
                {visiblePendingPreviewChanges.length ? (
                  visiblePendingPreviewChanges.slice(0, 4).map((change, index) => (
                    <span key={`${change.type}_${index}`}>{getPreviewChangeLabel(change, lang)}: {formatPreviewChange(change, lang)}</span>
                  ))
                ) : (
                  <span>暂无结构化 diff。</span>
                )}
              </div>
            </div>
            <div className="pending-diff-actions">
              {!pendingPlanHasError && pendingPreviewCanApply && pendingPlan ? (
                <button disabled={busy} onClick={handleExecutePlan}>应用变更</button>
              ) : null}
              {pendingPreviewWindowLarge?.hasMore ? (
                <button className="ghost-button" disabled={busy} onClick={handleLoadMorePreviewChanges}>
                  查看完整Diff
                </button>
              ) : null}
              <button
                className="ghost-button"
                disabled={busy || !pendingPlan}
                onClick={handleCancelPendingPlan}
              >
                取消
              </button>
              <button className="ghost-button" disabled={busy} onClick={() => setDebugTab("transaction")}>
                复制事务JSON
              </button>
            </div>
          </div>
        </section>
      ) : null}

      {!isEmbed && isTestMode && showDevTools ? (
        <section className="card test-mode-panel" data-testid="test-mode-panel">
          <div className="panel-heading">
            <div>
              <h2>Agent Test Mode</h2>
              <span>AI 可驱动、可回放、可断言</span>
            </div>
            <div className="panel-actions test-mode-actions">
              <button className="ghost-button" disabled={busy || !workspaceId} onClick={handleLoadDebugWorkspaceState}>
                Debug State
              </button>
              <button className="ghost-button" disabled={busy || !conversationId} onClick={handleLoadDebugConversationTrace}>
                Debug Trace
              </button>
              <button
                className="ghost-button"
                disabled={busy || !(pendingPreviewRef?.previewId || pendingPreviewEnvelope?.data?.previewId)}
                onClick={handleLoadDebugPreviewDiff}
              >
                Debug Diff
              </button>
              <button className="ghost-button" disabled={busy} onClick={handleRunDebugCreateTableCase}>
                Run Case
              </button>
              <button
                className="ghost-button"
                disabled={busy}
                onClick={() => copyTextToClipboard(prettyJson(testModeState))}
              >
                导出测试记录
              </button>
              <button
                className="ghost-button"
                disabled={busy}
                onClick={() => copyTextToClipboard(prettyJson(testModeState.toolTrace))}
              >
                复制 Trace
              </button>
              <button className="ghost-button" disabled={busy} onClick={handleBootstrapFromToolbar}>
                重置 Demo Workspace
              </button>
            </div>
          </div>
          <pre className="json-box test-mode-json" data-testid="test-mode-state-json">
            {prettyJson(testModeState)}
          </pre>
        </section>
      ) : null}

      {!isEmbed && excelImportDialogOpen && excelImportDraft ? (
        <div className="dialog-backdrop" onClick={() => setExcelImportDialogOpen(false)}>
          <section
            className="card agent-dialog excel-import-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="engine-excel-import-title"
            tabIndex={-1}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="panel-heading">
              <div>
                <h2 id="engine-excel-import-title">{lang === "zh" ? "导入 Excel" : "Import Excel"}</h2>
                <span>{excelImportDraft.file?.name || "workbook.xlsx"}</span>
              </div>
              <div className="dialog-heading-actions">
                <span>{excelImportStatus || (lang === "zh" ? "预览" : "Preview")}</span>
                <button
                  className="ghost-button dialog-close-button"
                  type="button"
                  aria-label={copy("关闭导入窗口", "Close import dialog")}
                  onClick={() => setExcelImportDialogOpen(false)}
                >
                  {ui.close}
                </button>
              </div>
            </div>

            <div className="excel-import-boundary-note">
              {lang === "zh"
                ? "静态导入：公式会尽量按当前值导入，不会完整重算；图表、图片、批注、数据透视表等以元数据/摘要保留，不是完整 Excel 克隆。"
                : "Static import: formulas are imported as current values where possible; charts, images, comments, and pivot tables are kept as metadata or summaries, not as a full Excel clone."}
            </div>

            <div className="excel-import-target-note">
              <strong>
                {copy("导入到", "Import into")}: {selectableWorkspaces.find((item) => item.workspaceId === workspaceId)?.name || workspaceId || copy("默认工作区", "Default workspace")}
              </strong>
              <span>
                {(excelImportDraft.selectedSheetNames || []).length > 1
                  ? copy(
                      `将为选中的 ${excelImportDraft.selectedSheetNames.length} 个 Sheet 创建 ${excelImportDraft.selectedSheetNames.length} 张新表，不会修改当前表。`,
                      `${excelImportDraft.selectedSheetNames.length} selected sheets will create ${excelImportDraft.selectedSheetNames.length} new tables. The current table will not be changed.`,
                    )
                  : copy("将创建 1 张新表，不会修改当前表。", "One new table will be created. The current table will not be changed.")}
              </span>
            </div>

            <div className="dialog-grid">
              <label className="dialog-field">
                <span className="subheading">{lang === "zh" ? "表名" : "Table name"}</span>
                <input
                  value={excelImportDraft.tableName || ""}
                  onChange={(event) =>
                    setExcelImportDraft((current) => ({
                      ...current,
                      tableName: event.target.value,
                    }))
                  }
                />
              </label>
              <label className="dialog-field">
                <span className="subheading">Sheet</span>
                <select
                  value={excelImportDraft.sheetName || ""}
                  onChange={(event) =>
                    setExcelImportDraft((current) => {
                      const nextSheetName = event.target.value;
                      const savedDraft = saveCurrentExcelImportSheetOption(current);
                      const currentSelected = savedDraft?.selectedSheetNames || [];
                      const nextSelected = currentSelected.includes(nextSheetName) ? currentSelected : [nextSheetName];
                      const nextDraft = applyExcelImportSheetOption(savedDraft, nextSheetName, nextSelected);
                      return {
                        ...nextDraft,
                        sheetSelectionConfirmed: currentSelected.includes(nextSheetName)
                          ? savedDraft.sheetSelectionConfirmed
                          : false,
                        warningsAcknowledged: false,
                      };
                    })
                  }
                >
                  {(excelImportDraft.preview?.sheets || []).map((name) => (
                    <option key={name} value={name}>{name}</option>
                  ))}
                </select>
              </label>
              {(excelImportDraft.preview?.sheets || []).length > 1 ? (
                <label className="dialog-field">
                  <span className="subheading">{lang === "zh" ? "当前 Sheet 表名" : "Current sheet table name"}</span>
                  <input
                    value={excelImportDraft.sheetTableName || ""}
                    placeholder={
                      excelImportDraft.tableName && excelImportDraft.sheetName
                        ? `${excelImportDraft.tableName} - ${excelImportDraft.sheetName}`
                        : ""
                    }
                    onChange={(event) =>
                      setExcelImportDraft((current) => ({
                        ...current,
                        sheetTableName: event.target.value,
                      }))
                    }
                  />
                </label>
              ) : null}
              <div className="dialog-field">
                <span className="subheading">{lang === "zh" ? "批量导入 Sheet" : "Batch sheets"}</span>
                <div className="excel-sheet-list">
                  {(excelImportDraft.preview?.sheets || []).map((name) => {
                    const checked = (excelImportDraft.selectedSheetNames || []).includes(name);
                    return (
                      <label className="excel-sheet-option" key={name}>
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(event) =>
                            setExcelImportDraft((current) => {
                              const currentSelected = current?.selectedSheetNames || [];
                              const nextSelected = event.target.checked
                                ? [...new Set([...currentSelected, name])]
                                : currentSelected.filter((sheetName) => sheetName !== name);
                              if (!nextSelected.length) {
                                return current;
                              }
                              const savedDraft = saveCurrentExcelImportSheetOption(current);
                              const nextSheetName = nextSelected.includes(savedDraft.sheetName)
                                ? savedDraft.sheetName
                                : nextSelected[0] || savedDraft.sheetName;
                              const nextDraft =
                                nextSheetName === savedDraft.sheetName
                                  ? savedDraft
                                  : applyExcelImportSheetOption(savedDraft, nextSheetName, nextSelected);
                              return {
                                ...nextDraft,
                                selectedSheetNames: nextSelected,
                                sheetName: nextSheetName,
                                sheetSelectionConfirmed: false,
                                warningsAcknowledged: false,
                              };
                            })
                          }
                        />
                        <span>{name}</span>
                      </label>
                    );
                  })}
                </div>
                <p className="muted-line">
                  {(excelImportDraft.selectedSheetNames || []).length > 1
                    ? `${excelImportDraft.selectedSheetNames.length} sheets selected`
                    : lang === "zh"
                      ? "单个 sheet 可使用下方导入范围"
                      : "Single sheet can use the import range below"}
                </p>
                {(excelImportDraft.preview?.sheetSummaries || []).length > 1 ? (
                  <div className="excel-sheet-summary-list">
                    {excelImportDraft.preview.sheetSummaries.map((summary) => {
                      const isActive = summary.sheetName === excelImportDraft.sheetName;
                      const warningCount = summary.warningSummary?.count || 0;
                      const warningTypes = Object.entries(summary.warningSummary?.types || {})
                        .filter(([, count]) => count)
                        .sort((a, b) => b[1] - a[1])
                        .slice(0, 3)
                        .map(([type, count]) => `${type}:${count}`);
                      const importRange = summary.importRange;
                      const importRangeLabel = importRange
                        ? `import R${importRange.startRow}-${importRange.endRow} C${importRange.startCol}-${importRange.endCol}`
                        : "";
                      const dataRange = summary.dataRange;
                      const dataRangeLabel = dataRange
                        ? `data R${dataRange.startRow}-${dataRange.endRow} C${dataRange.startCol}-${dataRange.endCol}`
                        : "";
                      const rangeSummary = [importRangeLabel, dataRangeLabel, warningTypes.length ? `types ${warningTypes.join(", ")}` : ""]
                        .filter(Boolean)
                        .join(" · ");
                      return (
                        <button
                          className={`excel-sheet-summary-item ${isActive ? "active" : ""}`}
                          key={summary.sheetName}
                          type="button"
                          onClick={() =>
                            setExcelImportDraft((current) => {
                              const savedDraft = saveCurrentExcelImportSheetOption(current);
                              const currentSelected = savedDraft?.selectedSheetNames || [];
                              const nextSelected = currentSelected.includes(summary.sheetName)
                                ? currentSelected
                                : [summary.sheetName];
                              const nextDraft = applyExcelImportSheetOption(
                                savedDraft,
                                summary.sheetName,
                                nextSelected,
                              );
                              return {
                                ...nextDraft,
                                sheetSelectionConfirmed: currentSelected.includes(summary.sheetName)
                                  ? savedDraft.sheetSelectionConfirmed
                                  : false,
                                warningsAcknowledged: false,
                              };
                            })
                          }
                        >
                          <strong>{summary.sheetName}</strong>
                          {summary.status === "ok" ? (
                            <div className="excel-sheet-summary-meta">
                              <span>
                                {summary.rows ?? 0} rows · {summary.columns ?? 0} cols · header {summary.headerRow || "-"}
                                {summary.skipRows ? ` · skip ${summary.skipRows}` : ""}
                                {warningCount ? ` · ${warningCount} warnings` : ""}
                              </span>
                              {rangeSummary ? <span>{rangeSummary}</span> : null}
                            </div>
                          ) : (
                            <span>{summary.reason || summary.message || "preview failed"}</span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                ) : null}
              </div>
              <label className="dialog-field">
                <span className="subheading">{lang === "zh" ? "表头行" : "Header row"}</span>
                <input
                  type="number"
                  min="1"
                  value={excelImportDraft.headerRow || 1}
                  onChange={(event) =>
                    setExcelImportDraft((current) => ({
                      ...current,
                      headerRow: Number(event.target.value || 1),
                    }))
                  }
                />
              </label>
              <label className="dialog-field">
                <span className="subheading">{lang === "zh" ? "合并单元格" : "Merged cells"}</span>
                <select
                  value={excelImportDraft.mergeCellStrategy || "preserveEmpty"}
                  onChange={(event) =>
                    setExcelImportDraft((current) => ({
                      ...current,
                      mergeCellStrategy: event.target.value,
                    }))
                  }
                >
                  <option value="preserveEmpty">{lang === "zh" ? "保留空值" : "Preserve empty cells"}</option>
                  <option value="fill">{lang === "zh" ? "拆分填充" : "Fill merged cells"}</option>
                  <option value="reject">{lang === "zh" ? "取消导入" : "Reject import"}</option>
                </select>
              </label>
              <div className="dialog-field">
                <span className="subheading">{lang === "zh" ? "导入范围" : "Import range"}</span>
                <div className="excel-range-grid">
                  <label>
                    <span>{lang === "zh" ? "起始行" : "Start row"}</span>
                    <input
                      type="number"
                      min="1"
                      value={excelImportDraft.startRow || ""}
                      onChange={(event) =>
                        setExcelImportDraft((current) => ({
                          ...current,
                          startRow: Number(event.target.value || 0) || undefined,
                        }))
                      }
                    />
                  </label>
                  <label>
                    <span>{lang === "zh" ? "结束行" : "End row"}</span>
                    <input
                      type="number"
                      min="1"
                      value={excelImportDraft.endRow || ""}
                      onChange={(event) =>
                        setExcelImportDraft((current) => ({
                          ...current,
                          endRow: Number(event.target.value || 0) || undefined,
                        }))
                      }
                    />
                  </label>
                  <label>
                    <span>{lang === "zh" ? "起始列" : "Start col"}</span>
                    <input
                      type="number"
                      min="1"
                      value={excelImportDraft.startCol || ""}
                      onChange={(event) =>
                        setExcelImportDraft((current) => ({
                          ...current,
                          startCol: Number(event.target.value || 0) || undefined,
                        }))
                      }
                    />
                  </label>
                  <label>
                    <span>{lang === "zh" ? "结束列" : "End col"}</span>
                    <input
                      type="number"
                      min="1"
                      value={excelImportDraft.endCol || ""}
                      onChange={(event) =>
                        setExcelImportDraft((current) => ({
                          ...current,
                          endCol: Number(event.target.value || 0) || undefined,
                        }))
                      }
                    />
                  </label>
                  <label>
                    <span>{lang === "zh" ? "跳过行数" : "Skip rows"}</span>
                    <input
                      type="number"
                      min="0"
                      value={excelImportDraft.skipRows || 0}
                      onChange={(event) =>
                        setExcelImportDraft((current) => ({
                          ...current,
                          skipRows: Number(event.target.value || 0) || 0,
                        }))
                      }
                    />
                  </label>
                </div>
                <p className="muted-line">
                  {excelImportDraft.preview
                    ? `${excelImportDraft.preview.rows} rows · ${excelImportDraft.preview.columns} columns`
                    : "-"}
                </p>
              </div>
            </div>

            <label className="excel-import-confirmation-field">
              <span className="subheading">{copy("导入范围确认", "Import scope confirmation")}</span>
              <span className="excel-import-confirmation-option">
                <input
                  type="checkbox"
                  checked={Boolean(excelImportDraft.sheetSelectionConfirmed)}
                  onChange={(event) =>
                    setExcelImportDraft((current) => ({
                      ...current,
                      sheetSelectionConfirmed: event.target.checked,
                      importPlan: null,
                      importPlanDecisionKey: "",
                      warningsAcknowledged: false,
                    }))
                  }
                />
                {copy(
                  `我确认只导入已选中的 ${(excelImportDraft.selectedSheetNames || []).length} 个 Sheet；未选中的 Sheet 不会写入工作区。`,
                  `I confirm that only the ${(excelImportDraft.selectedSheetNames || []).length} selected sheet(s) will be imported.`,
                )}
              </span>
            </label>

            <div className="excel-preview-section">
              <span className="subheading">{lang === "zh" ? "识别列" : "Detected columns"}</span>
              <div className="excel-column-type-grid">
                {(excelImportDraft.preview?.columnDefs || []).map((column, index) => (
                  <label className="excel-column-type-control" key={column.id}>
                    <span>{column.title}</span>
                    <select
                      value={excelImportDraft.columnTypes?.[index] || column.type || "text"}
                      onChange={(event) =>
                        setExcelImportDraft((current) => {
                          const sourceColumns = current?.preview?.columnDefs || [];
                          const nextTypes = sourceColumns.map(
                            (sourceColumn, sourceIndex) =>
                              current?.columnTypes?.[sourceIndex] || sourceColumn.type || "text",
                          );
                          nextTypes[index] = event.target.value;
                          return {
                            ...current,
                            columnTypes: nextTypes,
                          };
                        })
                      }
                    >
                      {EXCEL_IMPORT_COLUMN_TYPES.map((columnType) => (
                        <option key={columnType} value={columnType}>
                          {columnType}
                        </option>
                      ))}
                    </select>
                  </label>
                ))}
              </div>
            </div>

            <ExcelDiagnosticsSummary diagnostics={excelImportDraft.preview?.diagnostics} lang={lang} />

            <div className="excel-preview-section">
              <span className="subheading">{lang === "zh" ? "样本行" : "Sample rows"}</span>
              <div className="excel-preview-table-shell">
                {(() => {
                  const preview = excelImportDraft.preview;
                  const previewColumns = getPreviewColumns(preview);
                  const previewRows = getPreviewRows(preview);
                  return (
                    <table className="excel-preview-table">
                      <thead>
                        <tr>
                          {previewColumns.map((column, columnIndex) => (
                            <th
                              key={column.id}
                              style={mergeCellStyles(
                                getColumnWidthStyle(column),
                                getFrozenCellStyle({
                                  table: preview,
                                  columns: previewColumns,
                                  columnIndex,
                                  isHeader: true,
                                  hasRowHeader: false,
                                }),
                              )}
                            >
                              {column.title}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {previewRows.map((row, rowIndex) => (
                          <tr key={row.id} style={getRowHeightStyle(row)}>
                            {previewColumns.map((column, columnIndex) => {
                              const mergeInfo = getMergedCellRenderInfo({
                                table: preview,
                                rows: previewRows,
                                columns: previewColumns,
                                row,
                                column,
                                rowIndex,
                                columnIndex,
                              });
                              if (mergeInfo?.covered) {
                                return null;
                              }
                              const dataValidation = getCellDataValidation(preview, row, column, rowIndex, columnIndex);
                              const excelComment = getCellComment(preview, row, column);
                              const excelImages = getCellImages(preview, row, column);
                              const excelCharts = getCellCharts(preview, row, column);
                              const excelPivotTables = getCellPivotTables(preview, row, column);
                              return (
                                <td
                                  key={`${row.id}:${column.key}`}
                                  id={getExcelCellDomId(preview, row.id, column.key)}
                                  rowSpan={mergeInfo?.rowSpan || undefined}
                                  colSpan={mergeInfo?.colSpan || undefined}
                                  className={[
                                    mergeInfo ? "merged-cell" : "",
                                    dataValidation ? "excel-validation-cell" : "",
                                    excelComment ? "excel-comment-cell" : "",
                                    excelImages.length ? "excel-image-cell" : "",
                                    excelCharts.length ? "excel-chart-cell" : "",
                                    excelPivotTables.length ? "excel-pivot-cell" : "",
                                    isExcelWrapText(column) ? "excel-wrap-text-cell" : "excel-single-line-cell",
                                  ].join(" ").trim()}
                                  title={joinCellTitles(
                                    formatExcelCommentTitle(excelComment),
                                    formatExcelImagesTitle(excelImages),
                                    formatExcelChartsTitle(excelCharts),
                                    formatExcelPivotTablesTitle(excelPivotTables),
                                    formatDataValidationTitle(dataValidation),
                                  )}
                                  style={mergeCellStyles(
                                    getColumnWidthStyle(column),
                                    getFrozenCellStyle({
                                      table: preview,
                                      columns: previewColumns,
                                      rows: previewRows,
                                      columnIndex,
                                      rowIndex,
                                      hasRowHeader: false,
                                    }),
                                  )}
                                >
                                  {renderCellValue(preview, row, column, row.cells?.[column.key])}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  );
                })()}
              </div>
            </div>

            {(excelImportDraft.preview?.warnings || []).length ? (
              <div className="excel-preview-section">
                <span className="subheading">{lang === "zh" ? "提示" : "Warnings"}</span>
                <div className="history-list excel-warning-list">
                  {excelImportDraft.preview.warnings.map((warning, index) => {
                    const detailText = formatExcelWarningDetail(warning);
                    return (
                      <article className="history-item" key={`${warning.type}_${index}`}>
                        <strong>{warning.type}</strong>
                        <p>{warning.message}</p>
                        {detailText ? <small>{detailText}</small> : null}
                      </article>
                    );
                  })}
                </div>
              </div>
            ) : null}

            {excelImportPlan ? (
              <div className={`excel-import-governance-panel risk-${excelImportPlan.riskLevel || "low"}`}>
                <div className="excel-import-plan-heading">
                  <strong>{copy("受控导入方案", "Governed import plan")}</strong>
                  <span>{copy("风险", "Risk")}: {excelImportPlan.riskLevel || "low"}</span>
                  <span>{copy("状态", "Status")}: {excelImportPlan.status}</span>
                </div>
                {!excelImportPlanIsCurrent ? (
                  <p className="excel-import-warning blocking">
                    {copy("设置已经变化，此方案已失效，请重新检查。", "Settings changed. Check the plan again.")}
                  </p>
                ) : null}
                {(excelImportPlan.warnings || []).map((warning, index) => (
                  <p
                    className={`excel-import-warning ${warning.severity || "info"}`}
                    key={`${warning.type || "warning"}-${warning.sheetName || "workbook"}-${index}`}
                  >
                    <strong>{warning.sheetName ? `${warning.sheetName}: ` : ""}</strong>
                    {warning.message || warning.type}
                  </p>
                ))}
                {excelImportPlan.status === "pending_approval" ? (
                  <p className="excel-import-warning confirmation_required">
                    {copy("该方案必须由工作区所有者审批，审批完成后才能发布。", "Workspace owner approval is required before publishing.")}
                  </p>
                ) : null}
                {excelImportNeedsAcknowledgement ? (
                  <label className="excel-import-acknowledgement">
                    <input
                      type="checkbox"
                      checked={Boolean(excelImportDraft.warningsAcknowledged)}
                      onChange={(event) =>
                        setExcelImportDraft((current) => ({
                          ...current,
                          warningsAcknowledged: event.target.checked,
                        }))
                      }
                    />
                    {copy("我已核对以上风险，确认按当前方案发布。", "I reviewed the risks and approve this publish plan.")}
                  </label>
                ) : null}
              </div>
            ) : null}

            <div className="panel-actions dialog-actions">
              <button className="ghost-button" disabled={busy} onClick={() => refreshExcelImportPreview()}>
                {lang === "zh" ? "刷新预览" : "Refresh Preview"}
              </button>
              <button
                className="ghost-button"
                disabled={busy || !excelImportDraft.preview}
                onClick={() =>
                  copyTextToClipboard(JSON.stringify(buildExcelImportDiagnosticsPayload(excelImportDraft), null, 2))
                }
              >
                {lang === "zh" ? "复制诊断" : "Copy Diagnostics"}
              </button>
              <button
                className="ghost-button"
                disabled={busy || !excelImportDraft.sheetSelectionConfirmed}
                onClick={prepareExcelImportPlan}
              >
                {lang === "zh" ? "检查导入方案" : "Check Import Plan"}
              </button>
              <button disabled={busy || !excelImportPublishEnabled} onClick={confirmExcelImport}>
                {lang === "zh" ? "发布导入" : "Publish Import"}
              </button>
              <button className="ghost-button" disabled={busy} onClick={() => setExcelImportDialogOpen(false)}>
                {ui.close}
              </button>
            </div>
          </section>
        </div>
      ) : null}

      {!isEmbed && excelAuditDialogOpen ? (
        <div className="dialog-backdrop" onClick={() => setExcelAuditDialogOpen(false)}>
          <section
            className="card agent-dialog excel-audit-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="excel-audit-dialog-title"
            tabIndex={-1}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="panel-heading">
              <div>
                <h2 id="excel-audit-dialog-title">{lang === "zh" ? "最近 Excel 导入" : "Recent Excel Imports"}</h2>
                <span>{workspaceId || "default"}</span>
              </div>
              <span>{excelAuditStatus || (lang === "zh" ? "审计记录" : "Audit events")}</span>
            </div>
            <div className="excel-audit-filters">
              {[
                ["", lang === "zh" ? "全部" : "All"],
                ["preview", lang === "zh" ? "预览" : "Preview"],
                ["preflight", lang === "zh" ? "方案检查" : "Preflight"],
                ["approve", lang === "zh" ? "方案审批" : "Approve"],
                ["publish", lang === "zh" ? "方案发布" : "Publish"],
                ["import", lang === "zh" ? "单表导入" : "Import"],
                ["batch_import", lang === "zh" ? "批量导入" : "Batch"],
              ].map(([value, label]) => (
                <button
                  className={excelAuditAction === value ? "active" : ""}
                  disabled={busy}
                  key={value || "all"}
                  type="button"
                  aria-pressed={excelAuditAction === value}
                  onClick={() => changeExcelAuditAction(value)}
                >
                  {label}
                </button>
              ))}
            </div>
            <ExcelImportAuditSummary summary={excelAuditSummary} lang={lang} />
            <ExcelImportAuditList
              events={excelAuditEvents}
              lang={lang}
              onCopyEvent={(event) => copyTextToClipboard(JSON.stringify(event, null, 2))}
            />
            <div className="panel-actions dialog-actions">
              <button className="ghost-button" disabled={busy} onClick={() => refreshExcelImportAuditEvents()}>
                {ui.refresh}
              </button>
              <button className="ghost-button" disabled={busy} onClick={() => setExcelAuditDialogOpen(false)}>
                {ui.close}
              </button>
            </div>
          </section>
        </div>
      ) : null}

      {!isEmbed && accountDialogOpen ? (
        <AccountDialog
          lang={lang}
          user={accountUser}
          onClose={() => setAccountDialogOpen(false)}
          onSave={handleProfileSave}
        />
      ) : null}


      {!isEmbed && agentDialogOpen ? (
        <div className="dialog-backdrop" onClick={() => setAgentDialogOpen(false)}>
          <section
            className="card agent-dialog agent-settings-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="agent-settings-dialog-title"
            tabIndex={-1}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="panel-heading">
              <h2 id="agent-settings-dialog-title">{ui.connectAgentDialog}</h2>
              <span>{ui.agentDialogHint}</span>
            </div>

            <div className="dialog-grid">
              <label className="dialog-field">
                <span className="subheading">{ui.agentMode}</span>
                <div className="mode-switcher">
                  <button
                    className={agentConfigDraft.mode === "builtin" ? "mode-button active" : "mode-button"}
                    aria-pressed={agentConfigDraft.mode === "builtin"}
                    onClick={() =>
                      setAgentConfigDraft((prev) => ({ ...prev, mode: "builtin" }))
                    }
                  >
                    {ui.builtin}
                  </button>
                  <button
                    className={agentConfigDraft.mode === "hosted" ? "mode-button active" : "mode-button"}
                    aria-pressed={agentConfigDraft.mode === "hosted"}
                    onClick={() =>
                      setAgentConfigDraft((prev) => ({ ...prev, mode: "hosted" }))
                    }
                  >
                    Qwen
                  </button>
                  <button
                    className={agentConfigDraft.mode === "external" ? "mode-button active" : "mode-button"}
                    aria-pressed={agentConfigDraft.mode === "external"}
                    onClick={() =>
                      setAgentConfigDraft((prev) => ({ ...prev, mode: "external" }))
                    }
                  >
                    {ui.external}
                  </button>
                </div>
              </label>

              {agentConfigDraft.mode === "external" ? (
                <>
                  <label className="dialog-field">
                    <span className="subheading">{ui.endpoint}</span>
                    <input
                      value={agentConfigDraft.endpoint}
                      onChange={(event) =>
                        setAgentConfigDraft((prev) => ({ ...prev, endpoint: event.target.value }))
                      }
                      placeholder="https://example.com/agent/invoke"
                    />
                  </label>

                  <label className="dialog-field">
                    <span className="subheading">{ui.authMode}</span>
                    <select
                      value={agentConfigDraft.authMode}
                      onChange={(event) =>
                        setAgentConfigDraft((prev) => ({ ...prev, authMode: event.target.value }))
                      }
                    >
                      <option value="none">{ui.noAuth}</option>
                      <option value="bearer">{ui.bearerToken}</option>
                      <option value="api_key">{ui.apiKey}</option>
                    </select>
                  </label>

                  <label className="dialog-field">
                    <span className="subheading">{ui.authValue}</span>
                    <input
                      value={agentConfigDraft.authValue}
                      onChange={(event) =>
                        setAgentConfigDraft((prev) => ({ ...prev, authValue: event.target.value }))
                      }
                      placeholder="token or api key"
                    />
                  </label>

                  <label className="dialog-field">
                    <span className="subheading">{ui.requestStyle}</span>
                    <select
                      value={agentConfigDraft.requestStyle}
                      onChange={(event) =>
                        setAgentConfigDraft((prev) => ({ ...prev, requestStyle: event.target.value }))
                      }
                    >
                      <option value="custom_json">{ui.customJson}</option>
                      <option value="openai_tools">{ui.openaiToolsLike}</option>
                    </select>
                  </label>
                </>
              ) : (
                <div className="dialog-field">
                  <span className="subheading">Runtime</span>
                  <p className="muted-line">
                    {agentConfigDraft.mode === "hosted"
                      ? HOSTED_AGENT_STATUS
                      : "Built-in parser is active. No model endpoint is required."}
                  </p>
                </div>
              )}

              <div className="dialog-field">
                <span className="subheading">{ui.connectionResult}</span>
                <p className={agentConnectionStatus === "error" ? "error-line" : "muted-line"}>
                  {agentConnectionMessage || ui.noConnectionTest}
                </p>
              </div>
            </div>

            <div className="panel-actions dialog-actions">
              <button onClick={testAgentConnection} disabled={agentConnectionStatus === "testing"}>
                {agentConnectionStatus === "testing" ? `${ui.testing}...` : ui.testConnection}
              </button>
              <button className="ghost-button" onClick={saveAgentConfig}>
                {ui.save}
              </button>
              <button className="ghost-button" onClick={() => setAgentDialogOpen(false)}>
                {ui.close}
              </button>
            </div>
          </section>
        </div>
      ) : null}

      {!isEmbed ? (
        <footer className="run-statusbar">
          <strong>{ui.lastRun}</strong>
          <span>
            {latestRun
              ? `${latestRun.label} · ${latestRun.status} · ${latestRun.latencyMs}ms`
              : ui.noExecutionYet}
          </span>
          <span>{latestRun?.content || ui.generateThenExecute}</span>
        </footer>
      ) : null}
    </div>
  );
}
