// A window over the page (the browser's own <dialog>: it keeps the focus inside, Esc closes it). On
// a phone it fills the screen; wide: for a chart, most of a large screen. Closed by its × button, Esc, or the back button when it was opened
// with useRemembered(…, push).
import { useEffect, useRef, type ReactNode } from "react";

import { T } from "../strings";

interface Props {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}

export function Dialog({ open, title, onClose, children, wide = false }: Props) {
  const box = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = box.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog ref={box} className={wide ? "dialog dialog-wide" : "dialog"} aria-label={title}
            onCancel={(e) => { e.preventDefault(); onClose(); }}>
      {open && (
        <>
          <header className="dialog-head">
            <h2>{title}</h2>
            <button type="button" className="dialog-close" aria-label={T.close} onClick={onClose}>×</button>
          </header>
          <div className="dialog-body">{children}</div>
        </>
      )}
    </dialog>
  );
}
