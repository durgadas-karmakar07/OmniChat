import { useSyncExternalStore } from "react";

/**
 * Keep a value outside React, so that it outlasts the component that shows it.
 *
 * Components read it with useValue() and update by themselves when set() changes it.
 * `load` runs once, when the browser first needs the value.
 */
export function createStore<T>(load: () => T) {
  let value: T | undefined;
  const listeners = new Set<() => void>();

  function get(): T {
    value ??= load();
    return value;
  }

  function set(next: T) {
    value = next;
    listeners.forEach((listener) => listener());
  }

  function subscribe(listener: () => void) {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  }

  /**
   * It is undefined while the page loads, because the server that prepares the
   * first HTML cannot see what is stored in the browser.
   */
  function useValue(): T | undefined {
    return useSyncExternalStore<T | undefined>(subscribe, get, () => undefined);
  }

  return { get, set, useValue };
}
