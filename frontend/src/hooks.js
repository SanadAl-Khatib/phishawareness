import { useCallback, useEffect, useRef } from "react";

// Stale-response guard (audit M9). Call it when a request starts; the
// function it returns tells whether that request is still the latest one
// made through this guard and the component is still mounted. A slow answer
// for the previous tenant - or for Entra after switching to LDAP - must not
// overwrite a newer one. Use one guard per kind of request.
export function useLatest() {
  const seq = useRef(0);
  useEffect(() => () => { seq.current += 1; }, []);
  return useCallback(() => {
    const mine = ++seq.current;
    return () => mine === seq.current;
  }, []);
}
