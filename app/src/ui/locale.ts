import { useSyncExternalStore } from "react";
import { ru } from "./ru";

type Language = "ru" | "en";
const key = "dazedtl.ui.language";
const listeners = new Set<() => void>();
function readLanguage(): Language {
  try {
    return localStorage.getItem(key) === "en" ? "en" : "ru";
  } catch {
    return "ru";
  }
}
let language = readLanguage();
if (typeof document !== "undefined") document.documentElement.lang = language;

export function setLanguage(next: Language) {
  language = next;
  document.documentElement.lang = next;
  try {
    localStorage.setItem(key, next);
  } catch {
    // The selection still applies for this session.
  }
  listeners.forEach((notify) => notify());
}

function subscribe(notify: () => void) {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
}
export const locale = () => language;
export function useLanguage() {
  return useSyncExternalStore(subscribe, locale);
}

// Only UI strings. Keep game text, paths, provider names and API values intact.
export function t(message: string): string {
  if (language !== "ru") return message;
  if (Object.hasOwn(ru, message)) return ru[message];
  const http = /^HTTP (\d{3})\. Check URL, key and model\.$/.exec(message);
  if (http) return "HTTP " + http[1] + ". " + ru["Check URL, key and model."];
  const vndb = /^VNDB returned HTTP (\d{3})\.$/.exec(message);
  if (vndb) return ru["VNDB returned HTTP"] + " " + vndb[1] + ".";
  return message;
}
