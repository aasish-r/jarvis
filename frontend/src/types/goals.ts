import type { LifeArea } from "./api";

export interface GoalResponse {
  id: string;
  name: string;
  description: string | null;
  why: string;
  category: string | null;
  life_area?: LifeArea;
  parent_goal_id?: string | null;
  target_value: number | null;
  current_value: number | null;
  unit: string | null;
  deadline: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface GoalProgressResponse {
  id: string;
  goal_id: string;
  note: string;
  sentiment: number;
  status: string;
  date: string;
  created_at: string;
}

export interface GoalSummary {
  id: string;
  name: string;
  life_area: LifeArea;
  status: string;
}

export interface GoalCreate {
  name: string;
  description?: string;
  why?: string;
  category?: string;
  life_area?: LifeArea;
  parent_goal_id?: string | null;
  target_value?: number;
  unit?: string;
  deadline?: string;
}

export type GoalUpdate = Partial<GoalResponse>;
