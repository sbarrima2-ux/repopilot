import React from "react";
import type { TaskItem } from "@/types/task";

export interface TaskBoardProps {
  tasks: TaskItem[];
  onSelect: (id: string) => void;
}

/** Interactive board displaying prioritized tasks. */
export function TaskBoard({ tasks, onSelect }: TaskBoardProps) {
  return (
    <section>
      {tasks.map((task) => (
        <button key={task.id} onClick={() => onSelect(task.id)}>
          {task.title} ({task.priority})
        </button>
      ))}
    </section>
  );
}
