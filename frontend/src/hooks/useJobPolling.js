import { useEffect, useState } from 'react';
import { syllabusApi } from '../api/syllabusApi.js';

const TERMINAL_STATES = new Set(['succeeded', 'failed', 'cancelled']);

export function useJobPolling(jobId, onComplete) {
  const [job, setJob] = useState(null);

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      return undefined;
    }

    let cancelled = false;
    let timer = null;

    async function poll() {
      try {
        const data = await syllabusApi.getJob(jobId);
        if (cancelled) return;
        setJob(data);
        if (TERMINAL_STATES.has(data.status)) {
          if (onComplete) onComplete(data);
          return;
        }
      } catch {
        if (cancelled) return;
      }
      timer = window.setTimeout(poll, 2500);
    }

    poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [jobId, onComplete]);

  return job;
}
