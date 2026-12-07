"use client";
import { useEffect, useState } from "react";

/** Keep the existing consent controls accessible without covering workflow actions. */
export function PrivacySettings({
  className = "text-button",
  onOpen,
}: {
  className?: string;
  onOpen?(): void;
}) {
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
      className={className}
      type="button"
      disabled={!ready}
      onClick={() => {
        onOpen?.();
        document.getElementById("privacy-preferences-link")?.click();
      }}
    >
      Privacidade
    </button>
  );
}
