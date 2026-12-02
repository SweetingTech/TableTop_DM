import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../core/api/client";

export function useCampaignRead<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<{ data: T | null; error: string; loading: boolean }>({ data: null, error: "", loading: true });
  const refresh = useRef<(() => void) | null>(null);
  const reload = useCallback(() => refresh.current?.(), []);

  useEffect(() => {
    let active = true;
    let controller: AbortController | null = null;
    let timer: ReturnType<typeof setTimeout>;
    let denied = false;
    async function read() {
      clearTimeout(timer);
      controller?.abort();
      const request = new AbortController();
      controller = request;
      try {
        const data = await load(request.signal);
        if (!active || request.signal.aborted) return;
        denied = false;
        setState({ data, error: "", loading: false });
      } catch (reason) {
        if (!active || request.signal.aborted) return;
        denied = reason instanceof ApiError && [401, 403].includes(reason.status);
        const error = reason instanceof Error ? reason.message : "Unable to load campaign data";
        setState(previous => ({ data: denied ? null : previous.data, error, loading: false }));
      } finally {
        if (active && !request.signal.aborted && !denied) {
          timer = setTimeout(() => void read(), 3000);
        }
      }
    }
    refresh.current = () => void read();
    void read();
    return () => {
      active = false;
      refresh.current = null;
      controller?.abort();
      clearTimeout(timer);
    };
  }, [load]);

  return { ...state, reload };
}
