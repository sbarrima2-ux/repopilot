import React, { useEffect, useState } from "react";
import { fetchTasks } from "./api/client";
import { TaskBoard } from "./components/TaskBoard";
import type { TaskItem } from "./types/task";

/** Root application view. */
export function App() {
  const [tasks, setTasks] = useState<TaskItem[]>([]);

  useEffect(() => {
    fetchTasks("/api").then(setTasks).catch(() => setTasks([]));
  }, []);

  return <TaskBoard tasks={tasks} onSelect={(id) => console.log(id)} />;
}
