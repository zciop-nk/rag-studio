export interface ChunkProgress { job_id: string; status: string; done?: number; total?: number }

// Explicit tab-owned fallback. Never retry a failed request automatically or start a second job.
export async function advanceUntilStopped(
  advance: () => Promise<ChunkProgress>, stopped: () => boolean, onProgress: (p: ChunkProgress) => void,
): Promise<ChunkProgress | null> {
  let last: ChunkProgress | null = null;
  while (!stopped()) {
    last = await advance();
    if (stopped()) return last;
    onProgress(last);
    if (last.status !== "running" && last.status !== "queued") return last;
  }
  return last;
}
