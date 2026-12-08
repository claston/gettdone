"use client";
import { useEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";

/** The native modal keeps keyboard focus and the queue behind the overlay. */
export function Modal({
  title,
  children,
  close,
  busy = false,
  className = "",
  returnFocusTo,
}: {
  title: string;
  children: ReactNode;
  close(): void;
  busy?: boolean;
  className?: string;
  returnFocusTo?: HTMLElement | null;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    const previous = returnFocusTo ?? document.activeElement;
    const overflow = document.body.style.overflow;
    dialog.showModal();
    document.body.style.overflow = "hidden";
    return () => {
      dialog.close();
      document.body.style.overflow = overflow;
      if (previous instanceof HTMLElement && previous.isConnected)
        previous.focus();
    };
  }, [returnFocusTo]);
  return (
    <dialog
      ref={ref}
      className={`modal ${className}`}
      aria-label={title}
      aria-busy={busy}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) close();
      }}
      onClick={(event) => {
        if (event.target !== ref.current || busy) return;
        const box = event.currentTarget.getBoundingClientRect();
        if (
          event.clientX < box.left ||
          event.clientX > box.right ||
          event.clientY < box.top ||
          event.clientY > box.bottom
        )
          close();
      }}
    >
      <div className="modal-heading">
        <h2>{title}</h2>
        <button
          className="icon-button"
          aria-label="Fechar janela"
          disabled={busy}
          onClick={close}
        >
          <X size={20} />
        </button>
      </div>
      <div className="w-dialog-body">{children}</div>
    </dialog>
  );
}
