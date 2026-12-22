import { useCallback, useEffect, useRef, useState } from 'react';

// Loads data for one page straight from the server: { data, error, loading, reload }.
// `deps` are plain values; the data is loaded again when one of them changes. An older, slower answer never replaces a newer one.
const useRemote = (load, deps = []) => {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const loader = useRef(load);
  const turn = useRef(0);
  useEffect(() => { loader.current = load; });
  const reload = useCallback(async () => {
    turn.current += 1;
    const mine = turn.current;
    try {
      const data = await loader.current();
      if (mine === turn.current) setState({ data, error: null, loading: false });
    } catch (error) {
      if (mine === turn.current) setState((s) => ({ ...s, error, loading: false }));
    }
  }, []);
  const key = JSON.stringify(deps);
  useEffect(() => {
    const t = setTimeout(reload, 0);
    return () => { clearTimeout(t); turn.current += 1; };
  }, [key, reload]);
  return { ...state, reload };
};
export default useRemote;
