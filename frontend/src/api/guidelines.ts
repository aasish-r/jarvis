import type {
  Guideline,
  GuidelineCreate,
  GuidelinePatch,
} from "../types/guidelines";
import { defineResource } from "./resource";

const guidelines = defineResource<Guideline, GuidelineCreate, GuidelinePatch>(
  "/guidelines",
);

export const listGuidelines = (
  status: "active" | "archived" = "active",
): Promise<Guideline[]> => guidelines.list({ params: { status } });

export const createGuideline = guidelines.create;
export const updateGuideline = guidelines.update;

// backend translates DELETE → archive (D-09)
export const archiveGuideline = (id: string): Promise<void> =>
  guidelines.remove(id);
