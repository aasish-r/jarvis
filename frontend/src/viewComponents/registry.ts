import type { ComponentType } from "react";

/**
 * The frontend View Component registry. The Assistant's structured output
 * carries a component id and params; this registry maps that id to a React
 * component taking a typed payload (ADR-0001).
 */
export type ViewPayload = Record<string, unknown>;

export interface ViewComponentProps<P extends ViewPayload = ViewPayload> {
  payload: P;
  /** The registered component id, injected by the host for action invocation. */
  componentId?: string;
  /** The component's action allowlist, injected by the host from its registry entry. */
  actions?: Record<string, ViewComponentAction>;
}

/**
 * One action a View Component may invoke. The capability name mirrors the
 * backend allowlist; the label is presentation only.
 */
export interface ViewComponentAction {
  capability: string;
  label: string;
}

/**
 * Where a View Component is allowed to render. `pane` is the narrow Side Panel
 * form, `workspace` is the expanded form, and `both` may surface in either.
 */
export const VIEW_COMPONENT_FORMS = ["pane", "workspace", "both"] as const;
export type ViewComponentForm = (typeof VIEW_COMPONENT_FORMS)[number];

/** The forms that can host a component (`both` matches either). */
export type RenderableForm = Exclude<ViewComponentForm, "both">;

export interface ViewComponentDef<P extends ViewPayload = ViewPayload> {
  id: string;
  title: string;
  form: ViewComponentForm;
  component: ComponentType<ViewComponentProps<P>>;
  actions?: Record<string, ViewComponentAction>;
}

const registry = new Map<string, ViewComponentDef>();

export function registerViewComponent<P extends ViewPayload>(
  def: ViewComponentDef<P>,
): void {
  registry.set(def.id, def as unknown as ViewComponentDef);
}

export function getViewComponent(id: string): ViewComponentDef | undefined {
  return registry.get(id);
}

export function getViewComponentForm(
  id: string,
): ViewComponentForm | undefined {
  return registry.get(id)?.form;
}

/** Every component that may render in the given form; `both` always matches. */
export function viewsByForm(form: RenderableForm): ViewComponentDef[] {
  return [...registry.values()].filter(
    (def) => def.form === form || def.form === "both",
  );
}

export function canRenderInForm(id: string, form: RenderableForm): boolean {
  const def = registry.get(id);
  return def !== undefined && (def.form === form || def.form === "both");
}

export function registeredViewComponentIds(): string[] {
  return [...registry.keys()];
}
