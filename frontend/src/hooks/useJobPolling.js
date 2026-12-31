import { useEffect, useRef, useState } from 'react';
import { syllabusApi } from '../api/syllabusApi.js';

const TERMINAL_STATES = new Set(['succeeded', 'failed', 'cancelled']);

export function useJobPolling(jobId, onComplete, onProgress) {
  const [job, setJob] = useState(null);
  const lastProgressRef = useRef({ status: null, pct: null });

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      lastProgressRef.current = { status: null, pct: null };
      return undefined;
    }

    let cancelled = false;
    let timer = null;
    let pollCount = 0;

    async function poll() {
      try {
        const data = await syllabusApi.getJob(jobId);
        if (cancelled) return;
        setJob(data);

        const prev = lastProgressRef.current;
        if (prev.status !== data.status || prev.pct !== data.progress_percent) {
          lastProgressRef.current = { status: data.status, pct: data.progress_percent };
          if (onProgress && !TERMINAL_STATES.has(data.status)) {
            onProgress(data);
          }
        }

        if (TERMINAL_STATES.has(data.status)) {
          if (onComplete) onComplete(data);
          return;
        }
      } catch {
        if (cancelled) return;
      }
      pollCount += 1;
      // Poll promptly (1s) while job starts/runs; gently back off to 2s after 30s.
      const delayMs = pollCount <= 30 ? 1000 : 2000;
      timer = window.setTimeout(poll, delayMs);
    }

    poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [jobId, onComplete, onProgress]);

  return job;
}
