/** Every read and write of the dashboard, as TanStack Query hooks. */
import {
  infiniteQueryOptions,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api, unwrap, type Schemas } from "./client";
import { fetchCollection, uniqueById } from "./pagination";

export type Candidate = Schemas["CandidateRead"];
export type Application = Schemas["ApplicationRead"];
export type Mission = Schemas["MissionRead"];
export type Client = Schemas["ClientRead"];
export type Approval = Schemas["ApprovalRead"];
export type AgentAction = Schemas["AgentActionRead"];
export type ApprovalStatus = Schemas["ApprovalStatus"];
export type AgentActionStatus = Schemas["AgentActionStatus"];
export type RobotCommand = Schemas["RobotCommandRead"];
export type Interview = Schemas["InterviewRead"];
export type Slot = Schemas["SlotRead"];
export type RobotCommandInput =
  | Schemas["GreetCommand"]
  | Schemas["GuideCommand"]
  | Schemas["AnnounceCommand"]
  | Schemas["IdleCommand"];

/** First element of every query key: what the event stream invalidates. */
export type Resource =
  | "candidates"
  | "applications"
  | "missions"
  | "clients"
  | "interviews"
  | "slots"
  | "approvals"
  | "agent-actions"
  | "robot-commands";

const key = (resource: Resource, ...rest: unknown[]) => [resource, ...rest] as const;

const FEED_PAGE_SIZE = 50;

// --- candidates, missions, clients, applications ------------------------------------------

export function useCandidates() {
  return useQuery({
    queryKey: key("candidates", "list"),
    queryFn: ({ signal }) =>
      fetchCollection((page) =>
        unwrap(api.GET("/candidates", { params: { query: page }, signal })),
      ),
  });
}

export function useCandidate(id: number) {
  return useQuery({
    queryKey: key("candidates", "detail", id),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/candidates/{candidate_id}", { params: { path: { candidate_id: id } }, signal }),
      ),
  });
}

export function useMissions(status?: Schemas["MissionStatus"]) {
  return useQuery({
    queryKey: key("missions", "list", status ?? "all"),
    queryFn: ({ signal }) =>
      fetchCollection((page) =>
        unwrap(api.GET("/missions", { params: { query: { ...page, status } }, signal })),
      ),
  });
}

export function useMission(id: number) {
  return useQuery({
    queryKey: key("missions", "detail", id),
    queryFn: ({ signal }) =>
      unwrap(api.GET("/missions/{mission_id}", { params: { path: { mission_id: id } }, signal })),
  });
}

export function useClients() {
  return useQuery({
    queryKey: key("clients", "list"),
    queryFn: ({ signal }) =>
      fetchCollection((page) => unwrap(api.GET("/clients", { params: { query: page }, signal }))),
  });
}

/** Sorted by the API: best score first, unscored last. */
export function useApplications(filter: { mission_id?: number; candidate_id?: number } = {}) {
  return useQuery({
    queryKey: key("applications", "list", filter),
    queryFn: ({ signal }) =>
      fetchCollection((page) =>
        unwrap(api.GET("/applications", { params: { query: { ...page, ...filter } }, signal })),
      ),
  });
}

export function useApplication(id: number) {
  return useQuery({
    queryKey: key("applications", "detail", id),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/applications/{application_id}", {
          params: { path: { application_id: id } },
          signal,
        }),
      ),
  });
}

export type InvitationAction = "invite" | "withdraw";

/** Opens (or closes) interview booking on the candidate portal. Humans only, checked by the API. */
export function useBookingInvitation(applicationId: number, onSettled: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (action: InvitationAction) => {
      const request = { params: { path: { application_id: applicationId } } };
      const path = "/applications/{application_id}/booking-invitation";
      // The withdrawal answers 204, without a body: the client throws on failure.
      await (action === "invite" ? api.POST(path, request) : api.DELETE(path, request));
    },
    onSettled: async () => {
      // Also after a failure: the status may have changed, or the answer may have been lost.
      await queryClient.invalidateQueries({ queryKey: ["applications"] });
      onSettled();
    },
  });
}

// --- interviews, slots --------------------------------------------------------------------

export function useScheduledInterviews() {
  return useQuery({
    queryKey: key("interviews", "list", "scheduled"),
    queryFn: ({ signal }) =>
      fetchCollection((page) =>
        unwrap(
          api.GET("/interviews", { params: { query: { ...page, status: "scheduled" } }, signal }),
        ),
      ),
  });
}

/** Slots from 24 h before to 24 h after `around`: enough to cover "today" in any time zone. */
export function useSlotsAround(around: number) {
  const day = 24 * 60 * 60 * 1000;
  const from = new Date(around - day).toISOString();
  const to = new Date(around + day).toISOString();
  return useQuery({
    queryKey: key("slots", "window", from),
    queryFn: ({ signal }) =>
      fetchCollection((page) =>
        unwrap(api.GET("/slots", { params: { query: { ...page, from, to } }, signal })),
      ),
  });
}

export function useSlot(id: number) {
  return useQuery({
    queryKey: key("slots", "detail", id),
    queryFn: ({ signal }) =>
      unwrap(api.GET("/slots/{slot_id}", { params: { path: { slot_id: id } }, signal })),
  });
}

// --- approvals ----------------------------------------------------------------------------

/** Oldest first: the most urgent on top, and a new request never moves the buttons below. */
export function usePendingApprovals() {
  return useQuery({
    queryKey: key("approvals", "pending"),
    queryFn: ({ signal }) =>
      fetchCollection((page) =>
        unwrap(
          api.GET("/approvals", { params: { query: { ...page, status: "pending" } }, signal }),
        ),
      ),
    select: (collection) => ({
      ...collection,
      items: [...collection.items].sort((a, b) => a.id - b.id),
    }),
  });
}

export function useApproval(id: number) {
  return useQuery({
    queryKey: key("approvals", "detail", id),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/approvals/{approval_id}", { params: { path: { approval_id: id } }, signal }),
      ),
  });
}

/** Shared settings of the "load more" lists (most recent first). */
function feedOptions<T extends { id: number }>(
  queryKey: readonly unknown[],
  fetchPage: (page: { limit: number; offset: number }, signal: AbortSignal) => Promise<T[]>,
) {
  return infiniteQueryOptions({
    queryKey,
    queryFn: ({ pageParam, signal }) =>
      fetchPage({ limit: FEED_PAGE_SIZE, offset: pageParam }, signal),
    initialPageParam: 0,
    getNextPageParam: (lastPage: T[], pages: T[][]) =>
      lastPage.length < FEED_PAGE_SIZE ? undefined : pages.length * FEED_PAGE_SIZE,
    select: (data) => uniqueById(data.pages.flat()),
  });
}

/** Decided approvals. The API filters on one status only: "all" drops the pending ones here. */
export function useApprovalHistory(status: Exclude<ApprovalStatus, "pending"> | undefined) {
  return useInfiniteQuery({
    ...feedOptions<Approval>(key("approvals", "history", status ?? "all"), (page, signal) =>
      unwrap(api.GET("/approvals", { params: { query: { ...page, status } }, signal })),
    ),
    select: (data) =>
      uniqueById(data.pages.flat()).filter((approval) => approval.status !== "pending"),
  });
}

export type Decision = "approve" | "reject";

export function useDecideApproval(
  approval: Approval,
  callbacks: {
    onDecided: (decision: Decision, result: Approval) => void;
    onFailed: (decision: Decision, error: Error) => void;
  },
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ decision, note }: { decision: Decision; note: string }) => {
      const request = {
        params: { path: { approval_id: approval.id } },
        body: { note: note.trim() === "" ? null : note.trim() },
      };
      return unwrap(
        decision === "approve"
          ? api.POST("/approvals/{approval_id}/approve", request)
          : api.POST("/approvals/{approval_id}/reject", request),
      );
    },
    // Declared here and not in mutate(): the card may already be gone (the event stream can be
    // faster than the HTTP answer), and only these callbacks survive an unmount.
    onSuccess: (result, { decision }) => callbacks.onDecided(decision, result),
    onError: (error, { decision }) => callbacks.onFailed(decision, error),
    // Also after a 409: the request was decided elsewhere, or is now `failed`.
    onSettled: () => queryClient.invalidateQueries(),
  });
}

// --- agent journal ------------------------------------------------------------------------

export function useAgentActions(filter: { agent?: string; status?: AgentActionStatus } = {}) {
  return useInfiniteQuery(
    feedOptions<AgentAction>(key("agent-actions", "feed", filter), (page, signal) =>
      unwrap(api.GET("/agent-actions", { params: { query: { ...page, ...filter } }, signal })),
    ),
  );
}

// --- reception kiosk ----------------------------------------------------------------------

export const ROBOT_COMMANDS_SHOWN = 30;

/** Most recent first (sorted by the API). Refreshed by `robot_commands.*` events. */
export function useRobotCommands() {
  return useQuery({
    queryKey: key("robot-commands", "recent"),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/robot/commands", { params: { query: { limit: ROBOT_COMMANDS_SHOWN } }, signal }),
      ),
  });
}

/** Humans only: the command is created at once (an agent's announcement waits for approval). */
export function useSendRobotCommand() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: RobotCommandInput) => unwrap(api.POST("/robot/commands", { body })),
    // Also after a failure: the answer may have been lost after the command was created.
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["robot-commands"] }),
  });
}
