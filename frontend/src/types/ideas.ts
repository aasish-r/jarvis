export interface IdeaListLinkedTask {
  id: string;
  title: string;
}

export interface IdeaList {
  id: string;
  name: string;
  description: string;
  idea_count: number;
  linked_tasks: IdeaListLinkedTask[];
  created_at: string;
  updated_at: string;
}

export interface Idea {
  id: string;
  list_id: string;
  list_name: string;
  title: string;
  note: string;
  url: string | null;
  is_favourite: boolean;
  created_at: string;
  updated_at: string;
}

export interface IdeaListCreate {
  name: string;
  description?: string;
}

export interface IdeaListUpdate {
  name?: string;
  description?: string;
}

export interface IdeaCreate {
  list_id: string;
  title: string;
  note?: string;
  url?: string;
  is_favourite?: boolean;
}

export interface IdeaUpdate {
  list_id?: string;
  title?: string;
  note?: string;
  url?: string;
  is_favourite?: boolean;
}

export interface IdeaFilters {
  list_id?: string;
  favourites_only?: boolean;
  q?: string;
}
