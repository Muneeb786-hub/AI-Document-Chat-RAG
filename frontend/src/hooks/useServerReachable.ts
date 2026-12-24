import { useEffect, useState } from 'react';
import { checkBackendHealth } from '@/lib/api';

export function useServerReachable(): boolean {
  const [reachable, setReachable] = useState(true);
  useEffect(() => {
    let active = true;
    const check = async () => { const { status } = await checkBackendHealth(); if (active) setReachable(status !== 'offline'); };
    void check();
    const timer = setInterval(() => void check(), 15000);
    return () => { active = false; clearInterval(timer); };
  }, []);
  return reachable;
}
