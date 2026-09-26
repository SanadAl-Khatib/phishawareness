import { useCallback, useEffect, useRef } from "react";

// Stale-response guard (audit M9). Call it when a request starts; the
// function it returns tells whether that request is still the latest one
// made through this guard and the component is still mounted. A slow answer
// for the previous tenant - or for Entra after switching to LDAP - must not
// overwrite a newer one. Use one guard per kind of request.
export function useLatest() {
  const seq = useRef(0);
  const alive = useRef(false);
  useEffect(() => {
    alive.current = true;          // set in setup, not at creation: StrictMode remounts
    return () => { alive.current = false; seq.current += 1; };
  }, []);
  return useCallback(() => {
    const mine = ++seq.current;
    return () => alive.current && mine === seq.current;
  }, []);
}
