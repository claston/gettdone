"use client";
import { useMemo, useSyncExternalStore } from "react";
import { readWorkSession } from "@/domain/work-session";

const subscribe = () => () => {};
const serverSnapshot = () => false;
const clientSnapshot = () => true;
export function useWorkSession(owner: string) {
  const ready = useSyncExternalStore(subscribe, clientSnapshot, serverSnapshot);
  return useMemo(() => (ready ? readWorkSession(owner) : null), [ready, owner]);
}
