import type { ComponentType } from "react";
import {
  getViewComponent,
  type RenderableForm,
  type ViewComponentProps,
  type ViewPayload,
} from "./registry";

/**
 * The props the host re-types each registered component to. The registry erases
 * a component's item type down to `unknown`; the host reinstates it so a
 * Workspace supplies typed affordances while the Pane keeps the read-only shape.
 */
type HostRenderProps<Item> = Omit<
  ViewComponentProps,
  "onOpenDetail" | "onEdit" | "onAddCommitment"
> & {
  onOpenDetail?(item: Item): void;
  onEdit?(item: Item): void;
  onAddCommitment?(item: Item): void;
  /** Workspace-only habit affordances; the commitment's shape is the domain's. */
  onEditCommitment?(item: Item, commitment: never): void;
  onStopCommitment?(item: Item, commitment: never): void;
};

export interface ViewComponentHostProps<Item = unknown> {
  componentId: string;
  payload: ViewPayload;
  /**
   * The Side Panel form the host is rendering. `pane` (the default) renders the
   * read-only shape and omits the Workspace affordances; `workspace` injects
   * the affordances passed below.
   */
  form?: RenderableForm;
  /** Workspace-only affordance to open the heavy detail editor. */
  onOpenDetail?(item: Item): void;
  /** Workspace-only affordance to open the heavy edit form. */
  onEdit?(item: Item): void;
  /** Workspace-only affordance to open a create flow pre-filled from an item. */
  onAddCommitment?(item: Item): void;
  /**
   * Workspace-only habit affordances. They address the item's series anchor, so
   * they work on a day with no occurrence row; the Pane never receives them.
   */
  onEditCommitment?(item: Item, commitment: never): void;
  onStopCommitment?(item: Item, commitment: never): void;
  /** Called after a view action resolves so a Workspace can refresh. */
  onActionComplete?(): void;
  /** Workspace-only hierarchy flag (for example, nested goals). */
  nested?: boolean;
}

/**
 * Resolves a View Component id against the registry and renders it from the
 * typed payload the Assistant passed. Falls back to text when the id is unknown
 * so a stale reference never blanks the side panel.
 *
 * The host is the one seam over the registry: it injects the component id, its
 * action allowlist, and — in the `workspace` form — the Workspace affordances,
 * so Pane and Workspace callers share a single interface.
 */
export function ViewComponentHost<Item = unknown>({
  componentId,
  payload,
  form = "pane",
  onOpenDetail,
  onEdit,
  onAddCommitment,
  onEditCommitment,
  onStopCommitment,
  onActionComplete,
  nested,
}: ViewComponentHostProps<Item>) {
  const def = getViewComponent(componentId);
  if (!def) {
    return (
      <p className="text-sm italic text-text-dim">
        This view isn&apos;t available yet.
      </p>
    );
  }
  const Component = def.component as unknown as ComponentType<
    HostRenderProps<Item>
  >;
  const isWorkspace = form === "workspace";
  return (
    <Component
      payload={payload}
      componentId={def.id}
      actions={def.actions}
      onOpenDetail={isWorkspace ? onOpenDetail : undefined}
      onEdit={isWorkspace ? onEdit : undefined}
      onAddCommitment={isWorkspace ? onAddCommitment : undefined}
      onEditCommitment={isWorkspace ? onEditCommitment : undefined}
      onStopCommitment={isWorkspace ? onStopCommitment : undefined}
      onActionComplete={isWorkspace ? onActionComplete : undefined}
      nested={isWorkspace ? nested : undefined}
    />
  );
}
