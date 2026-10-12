import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';

export type Loadable<T> =
  | { status: 'loading'; data?: undefined; error?: undefined }
  | { status: 'error'; data?: undefined; error: ApiError }
  | { status: 'ok'; data: T; error?: undefined };

/** Fetch on mount and whenever ``key`` changes; stale responses are ignored. */
export function useApi<T>(load: () => Promise<T>, key: string): Loadable<T> & { reload: () => void } {
  const [state, setState] = useState<Loadable<T>>({ status: 'loading' });
  const [version, setVersion] = useState(0);
  const loader = useRef(load);
  loader.current = load;
  useEffect(() => {
    let alive = true;
    setState({ status: 'loading' });
    loader
      .current()
      .then((data) => alive && setState({ status: 'ok', data }))
      .catch((error: unknown) => {
        if (!alive) return;
        setState({
          status: 'error',
          error: error instanceof ApiError ? error : new ApiError(0, 'CLIENT_ERROR', String(error)),
        });
      });
    return () => {
      alive = false;
    };
  }, [key, version]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { ...state, reload };
}
