/** Dynamic plugin loader demonstrating heuristic import detection. */
export async function loadOptionalWidget(name: string) {
  // TODO: Replace dynamic path string with a static plugin registry.
  if (name === "board") {
    return import("../components/TaskBoard");
  }
  return null;
}
