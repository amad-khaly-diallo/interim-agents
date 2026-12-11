import type { Schemas } from "../api/http";
import {
  ACTION_STATUSES,
  APPLICATION_STATUSES,
  APPROVAL_STATUSES,
  MISSION_STATUSES,
  ROBOT_COMMAND_STATUSES,
} from "../lib/labels";

/** A status is always a shape plus a word; colour only reinforces it. */
type Shape = "waiting" | "idle" | "progress" | "done" | "refused" | "failed";

const PATHS: Record<Shape, string> = {
  waiting: "M8 4.5V8l2.5 1.5M14 8A6 6 0 1 1 2 8a6 6 0 0 1 12 0Z",
  idle: "M14 8A6 6 0 1 1 2 8a6 6 0 0 1 12 0Z",
  progress: "M2.5 8h10M8.5 4l4 4-4 4",
  done: "m3 8.5 3.5 3.5L13 4.5",
  refused: "m4 4 8 8M12 4l-8 8",
  failed: "M8 2.5 14.5 13.5h-13ZM8 6.5v3M8 11.4v.2",
};

const TONES: Record<Shape, string> = {
  waiting: "text-accent font-semibold",
  idle: "text-muted",
  progress: "text-ink",
  done: "text-ink",
  refused: "text-muted",
  failed: "text-alert font-semibold",
};

export function Glyph({ shape }: { shape: Shape }) {
  return (
    <svg
      viewBox="0 0 16 16"
      className="size-3.5 shrink-0"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={PATHS[shape]} />
    </svg>
  );
}

function Tag({ shape, label }: { shape: Shape; label: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 text-sm ${TONES[shape]}`}>
      <Glyph shape={shape} />
      {label}
    </span>
  );
}

const APPROVAL_SHAPES: Record<Schemas["ApprovalStatus"], Shape> = {
  pending: "waiting",
  approved: "done",
  rejected: "refused",
  failed: "failed",
};
const ACTION_SHAPES: Record<Schemas["AgentActionStatus"], Shape> = {
  ok: "done",
  error: "failed",
  pending_approval: "waiting",
};
const APPLICATION_SHAPES: Record<Schemas["ApplicationStatus"], Shape> = {
  pending: "idle",
  shortlisted: "progress",
  interview: "progress",
  accepted: "done",
  rejected: "refused",
};
const MISSION_SHAPES: Record<Schemas["MissionStatus"], Shape> = {
  open: "progress",
  draft: "idle",
  filled: "done",
  closed: "refused",
};

const ROBOT_COMMAND_SHAPES: Record<Schemas["RobotCommandStatus"], Shape> = {
  pending: "waiting",
  done: "done",
  failed: "failed",
  expired: "refused",
};

export const ApprovalStatusTag = ({ status }: { status: Schemas["ApprovalStatus"] }) => (
  <Tag shape={APPROVAL_SHAPES[status]} label={APPROVAL_STATUSES[status]} />
);
export const ActionStatusTag = ({ status }: { status: Schemas["AgentActionStatus"] }) => (
  <Tag shape={ACTION_SHAPES[status]} label={ACTION_STATUSES[status]} />
);
export const ApplicationStatusTag = ({ status }: { status: Schemas["ApplicationStatus"] }) => (
  <Tag shape={APPLICATION_SHAPES[status]} label={APPLICATION_STATUSES[status]} />
);
export const MissionStatusTag = ({ status }: { status: Schemas["MissionStatus"] }) => (
  <Tag shape={MISSION_SHAPES[status]} label={MISSION_STATUSES[status]} />
);
export const RobotCommandStatusTag = ({ status }: { status: Schemas["RobotCommandStatus"] }) => (
  <Tag shape={ROBOT_COMMAND_SHAPES[status]} label={ROBOT_COMMAND_STATUSES[status]} />
);
