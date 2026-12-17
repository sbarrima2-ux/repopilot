export type Priority = "low" | "medium" | "high" | "urgent";

export interface TaskItem {
  id: string;
  title: string;
  owner: string;
  priority: Priority;
  completed: boolean;
}
