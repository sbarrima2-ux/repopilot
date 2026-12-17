import type { TaskItem } from "../types/task";

/** Fetch tasks from the TaskFlow API. */
export async function fetchTasks(baseUrl: string): Promise<TaskItem[]> {
  const res = await fetch(`${baseUrl}/tasks`);
  if (!res.ok) {
    throw new Error("Failed to load tasks");
  }
  return res.json();
}

export async function createTaskRequest(baseUrl: string, item: Pick<TaskItem, "title" | "owner">): Promise<TaskItem> {
  const res = await fetch(`${baseUrl}/tasks`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(item),
  });
  return res.json();
}
