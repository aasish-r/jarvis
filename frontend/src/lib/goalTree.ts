/** A goal list as a tree: direct children by parent id; a goal whose parent is absent is a root. */
export function goalTree<
  G extends { id: string; parent_goal_id?: string | null },
>(goals: G[]): { roots: G[]; childrenByParentId: Map<string, G[]> } {
  const ids = new Set(goals.map((goal) => goal.id));
  const childrenByParentId = new Map<string, G[]>();
  const roots: G[] = [];
  for (const goal of goals) {
    const parentId = goal.parent_goal_id;
    if (parentId && ids.has(parentId)) {
      const children = childrenByParentId.get(parentId) ?? [];
      children.push(goal);
      childrenByParentId.set(parentId, children);
    } else {
      roots.push(goal);
    }
  }
  return { roots, childrenByParentId };
}
