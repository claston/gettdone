"use client";
import { useEffect, useState } from "react";

/** Keep the existing consent controls accessible without covering workflow actions. */
export function PrivacySettings() {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const update = () =>
      setReady(!!document.getElementById("privacy-preferences-link"));
    update();
    const observer = new MutationObserver(update);
    observer.observe(document.body, { childList: true });
    return () => observer.disconnect();
  }, []);
  return (
    <button
      className="text-button e3-privacy"
      disabled={!ready}
      onClick={() =>
        document.getElementById("privacy-preferences-link")?.click()
      }
    >
      Privacidade
    </button>
  );
}
