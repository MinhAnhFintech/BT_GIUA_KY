// Long operations are server jobs. Their state is always read from the server by job id,
// so progress survives a page reload; the ids being watched (and the follow-up "after the
// data refresh, refresh the VN30 basket") are kept in localStorage.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { api, ApiError, type Health, type JobAccepted, type JobInfo, type JobResult } from '../api/client';

type Watch = { id: string; kind: string; then?: 'vn30_refresh' };

type JobsState = {
  health?: Health;
  healthError?: ApiError;
  active: JobInfo[];
  /** Final state of watched jobs that finished (newest first). */
  finished: JobResult[];
  writerBusy: boolean;
  track: (accepted: JobAccepted, then?: Watch['then']) => void;
  dismiss: (id: string) => void;
  refreshNow: () => void;
  followUpError?: ApiError;
};

const KEY = 'vn30.watchedJobs';
const WRITERS = new Set(['refresh', 'vn30_refresh']);
const Ctx = createContext<JobsState | null>(null);

function loadWatch(): Watch[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(parsed) ? parsed.filter((w) => typeof w?.id === 'string') : [];
  } catch {
    return [];
  }
}

function saveWatch(list: Watch[]): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(list));
  } catch {
    /* storage unavailable: progress still shows while the page stays open */
  }
}

export function JobsProvider({ children }: { children: ReactNode }) {
  const [health, setHealth] = useState<Health>();
  const [healthError, setHealthError] = useState<ApiError>();
  const [finished, setFinished] = useState<JobResult[]>([]);
  const [followUpError, setFollowUpError] = useState<ApiError>();
  const watch = useRef<Watch[]>(loadWatch());
  const polling = useRef(false);
  const [tick, setTick] = useState(0);

  const poll = useCallback(async () => {
    if (polling.current) return;
    polling.current = true;
    try {
      const next = await api.get<Health>('/api/health');
      setHealth(next);
      setHealthError(undefined);
      const activeIds = new Set(next.active_jobs.map((j) => j.job_id));
      for (const w of [...watch.current]) {
        if (activeIds.has(w.id)) continue;
        // Health and the final-state read are separate snapshots. Keep the id until
        // a terminal state has actually been read, including through network failures.
        try {
          const result = await api.get<JobResult>(`/api/jobs/${w.id}`);
          if (result.status === 'pending' || result.status === 'running') continue;
          setFinished((list) => [result, ...list.filter((r) => r.job_id !== w.id)].slice(0, 8));
          if (w.then === 'vn30_refresh' && result.status === 'completed') {
            try {
              const accepted = await api.post<JobAccepted>('/api/vn30/refresh');
              watch.current = [...watch.current, { id: accepted.job_id, kind: accepted.kind }];
              setFollowUpError(undefined);
            } catch (error) {
              setFollowUpError(error as ApiError);
              continue; // preserve the persisted hand-off; retry after reload/recovery
            }
          }
          watch.current = watch.current.filter((x) => x.id !== w.id);
          saveWatch(watch.current);
        } catch (error) {
          if (error instanceof ApiError && error.status === 404) {
            watch.current = watch.current.filter((x) => x.id !== w.id);
            saveWatch(watch.current);
          }
        }
      }
    } catch (error) {
      setHealthError(error as ApiError);
    } finally {
      polling.current = false;
    }
  }, []);

  useEffect(() => {
    let timer: number | undefined;
    let alive = true;
    const loop = async () => {
      await poll();
      if (!alive) return;
      const busy = watch.current.length > 0;
      timer = window.setTimeout(loop, busy ? 1500 : 5000);
    };
    loop();
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [poll, tick]);

  const track = useCallback((accepted: JobAccepted, then?: Watch['then']) => {
    watch.current = [...watch.current.filter((w) => w.id !== accepted.job_id), { id: accepted.job_id, kind: accepted.kind, then }];
    saveWatch(watch.current);
    setTick((t) => t + 1);
  }, []);

  const dismiss = useCallback((id: string) => setFinished((list) => list.filter((r) => r.job_id !== id)), []);
  const refreshNow = useCallback(() => setTick((t) => t + 1), []);

  const value = useMemo<JobsState>(() => {
    const active = health?.active_jobs ?? [];
    return {
      health,
      healthError,
      active,
      finished,
      writerBusy: Boolean(health?.writer) || active.some((j) => WRITERS.has(j.kind)),
      track,
      dismiss,
      refreshNow,
      followUpError,
    };
  }, [health, healthError, finished, track, dismiss, refreshNow, followUpError]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useJobs(): JobsState {
  const value = useContext(Ctx);
  if (!value) throw new Error('JobsProvider missing');
  return value;
}

/** Remaining time from the observed rate; undefined until there is enough progress. */
export function eta(job: JobInfo, now: number): number | undefined {
  const progress = job.progress ?? 0;
  const elapsed = (now - new Date(job.created_at).getTime()) / 1000;
  if (progress < 0.03 || progress >= 1 || elapsed < 3) return undefined;
  return (elapsed * (1 - progress)) / progress;
}
